// Real release, local preview or Cloudflare simulator. No POSTs, even on the public URL.
const {chromium}=require('playwright')
const {pathToFileURL}=require('node:url')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const {parseCsv}=require('../public/csv.js')
const {version}=require('../package.json')
const origin=new URL(process.env.BASE_URL||'http://127.0.0.1:8793').origin
const live=origin==='https://reelpreflight.reelpreflight.workers.dev'
assert.ok(live||/^http:\/\/127\.0\.0\.1:\d+$/.test(origin))
const prefix='test-results/launch-'+(live?'public':new URL(origin).port)
fs.mkdirSync('test-results',{recursive:true})
async function download(page,selector,name){
  const [file]=await Promise.all([page.waitForEvent('download'),page.locator(selector).first().click()])
  assert.equal(await file.failure(),null)
  assert.equal(file.suggestedFilename(),name)
  return fs.readFileSync(await file.path())
}
async function exercise(browser,width){
  const context=await browser.newContext({viewport:{width,height:width>900?960:845},hasTouch:width<600,
      reducedMotion:'reduce',serviceWorkers:'block'})
  const p=await context.newPage()
  p.setDefaultTimeout(live?24000:8500)
  const errors=[],media=[]
  await p.addInitScript(()=>Object.defineProperty(navigator,'doNotTrack',{get:()=> '1'}))
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',msg=>{if(msg.type()==='error'&&!msg.text().includes('ERR_ABORTED'))errors.push(msg.text())})
  await p.route('**/*',route=>{
    const r=route.request(),u=new URL(r.url())
    if(u.protocol==='blob:')return route.continue()
    if(u.origin!==origin||r.method()!=='GET'||(u.pathname.startsWith('/api/')&&u.pathname!=='/api/config')){
      errors.push(r.method()+' '+u.pathname)
      return route.abort()
    }
    if(u.pathname.endsWith('.mp4'))media.push(u.pathname)
    return route.continue()
  })
  const fit=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  const home=await p.goto(origin+'/?utm_source=github',{waitUntil:'load'})
  assert.equal(home.status(),200)
  assert.equal(await p.textContent('.intro .tag'),'ComfyUI video workflows · v'+version)
  assert.equal(await p.textContent('#release summary'),'What’s new in v'+version+'?')
  const demo=p.getByRole('link',{name:'Try the demo',exact:true})
  await demo.waitFor()
  assert.equal(await demo.getAttribute('href'),'/check/#sample')
  const cfg=await p.evaluate(async()=>{const {mode}=await (await fetch('/api/config')).json();return mode})
  if(live)assert.equal(cfg,'live')
  else assert.ok(['local','live'].includes(cfg))
  await fit()
  await p.screenshot({path:prefix+'-home-'+width+'.png'})
  await demo.click()
  await p.waitForURL(origin+'/check/#sample')
  assert.equal(await p.textContent('.breadcrumb'),'Batch checker · v'+version)
  await p.locator('#tour-picks button').last().click()
  await p.click('#tour-next')
  await p.click('#merge-renders')
  await p.waitForSelector('#tour[data-step="3"]')
  assert.match(await p.innerText('#tour-new'),/Pending review/)
  await fit()
  p.once('dialog', d=>d.accept())
  await p.click('#tour-own')
  await p.goto(origin+'/')
  const html=await download(p,'.quick-links [download]','ReelPreflight.html')
  assert.ok(html.equals(fs.readFileSync('public/downloads/ReelPreflight.html')),'Downloaded checker differs from build')
  await p.locator('.quick-links a[href="/umbra/"]').click()
  await p.waitForURL(origin+'/umbra/')
  await p.locator('#watch').waitFor()
  assert.deepEqual(media,[])
  await fit()
  await p.screenshot({path:prefix+'-film-'+width+'.png'})
  await p.evaluate(()=>{document.querySelector('video').muted=true})
  const press=locator=>width<600?locator.tap():locator.click()
  await press(p.locator('#watch'))
  await p.waitForFunction(()=>{const v=document.querySelector('video');return v.currentTime>.1&&v.duration===20&&v.videoWidth===1920})
  for(const variant of ['moon-a.mp4','moon-b.mp4']){
    await press(p.locator('[data-src="'+variant+'"]'))
    await p.waitForFunction(file=>{const v=document.querySelector('video')
      return v.currentSrc.endsWith(file)&&v.duration===4&&v.currentTime>.08&&!v.paused},variant)
    await fit()
  }
  for(const time of [16,8,12,4,0]){
    await press(p.locator('[data-time="'+time+'"]'))
    await p.waitForFunction(t=>{const v=document.querySelector('video')
      return v.duration===20&&v.currentTime>t+.08&&v.currentTime<t+2&&!v.paused},time)
    assert.equal(await p.getAttribute('.jump[aria-current=true]','data-time'),String(time))
  }
  await p.evaluate(()=>document.querySelector('video').pause())
  for(const stage of ['initial','final']){
    await press(p.locator('[data-review="'+stage+'"]'))
    const filename=stage==='initial'?'exceptions.csv':'delivery-report.csv'
    await p.locator('#evidence').scrollIntoViewIfNeeded()
    await p.waitForFunction(s=>{const i=document.querySelector('#evidence');return i.src.endsWith(s+'.png')&&i.complete&&i.naturalWidth>0},stage)
    const data=await download(p,'#report-download',filename)
    assert.ok(data.equals(fs.readFileSync('public/umbra/'+filename)))
    const records=parseCsv(data.toString()).slice(1)
    assert.equal(records.length,5)
    assert.ok(records.every(r=>(r[1]==='ready')===(stage==='final')))
    await fit()
  }
  const plan=await download(p,'a[href="./shot-list.csv"]','shot-list.csv')
  const outputs=await download(p,'a[href="./reviewed-outputs.csv"]','reviewed-outputs.csv')
  const offline=await download(p,'footer a[download]','ReelPreflight.html')
  assert.ok(offline.equals(html))
  await p.locator('header a[href="/check/"]').click()
  await p.waitForURL(origin+'/check/')
  await p.locator('#sample').waitFor()
  await p.evaluate(()=>document.fonts.ready)
  const restore=async page=>{
    for(const [key,buffer] of Object.entries({plan,outputs})){
      await page.locator('[data-source="'+key+'"] input').setInputFiles({name:key+'.csv',mimeType:'text/csv',buffer})
    }
    await page.click('#check')
    assert.deepEqual(await page.locator('.stats b').allTextContents(),['5','5','0','0'])
    await page.click('#export')
    const result=await download(page,'#full','delivery-report.csv')
    assert.ok(result.equals(fs.readFileSync('public/umbra/delivery-report.csv')))
  }
  await context.setOffline(true)
  await restore(p)
  assert.deepEqual(errors,[])
  await context.close()
  if(width>1000){
    const file=path.resolve(prefix+'-download.html')
    fs.writeFileSync(file,html)
    const isolated=await browser.newContext({offline:true,serviceWorkers:'block'})
    const check=await isolated.newPage()
    check.on('pageerror',e=>errors.push(e.message))
    check.on('request',req=>{if(/^https?:/.test(req.url()))errors.push(req.url())})
    await check.goto(pathToFileURL(file).href)
    assert.equal(await check.textContent('.breadcrumb'),'Batch checker · v'+version)
    await restore(check)
    assert.deepEqual(errors,[])
    await isolated.close()
  }
  console.log('PASS',width,cfg,'guided sample, download, playback, A/B, five chapters, CSV, restore, offline')
}
;(async()=>{
  const b=await chromium.launch()
  try{for(const width of (live?[1440,390]:[1440,390,320]))await exercise(b,width)}
  finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
