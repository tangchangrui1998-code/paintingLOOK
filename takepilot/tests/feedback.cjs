// Exercise real forms only on loopback. No project names should reach a request.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const {readFileSync}=require('node:fs')
const base=new URL(process.env.BASE_URL||'http://127.0.0.1:8793/')
assert.equal(base.protocol,'http:')
assert.equal(base.hostname,'127.0.0.1')
const {origin}=base

async function check(browser) {
  const context=await browser.newContext({viewport:{width:390,height:850},serviceWorkers:'block'})
  context.setDefaultTimeout(6500)
  const sent=[],errors=[]
  let failOnce=true
  context.on('page',p=>p.on('pageerror',e=>errors.push(e.message)))
  await context.route('**/*',async route=>{
    const request=route.request()
    const url=new URL(request.url())
    if (url.protocol==='blob:') return route.continue()
    if (url.origin!==origin || request.url().includes('confidential') ||
        (request.postData()||'').includes('confidential')) {
      errors.push('Unexpected request')
      return route.abort()
    }
    if(request.method()==='POST'){
      const data=request.postDataJSON()
      sent.push({path:url.pathname,data})
      if(data.events?.includes('checker_open')&&failOnce){
        failOnce=false
        return route.fulfill({status:503,json:{ok:false}})
      }
    }
    return route.continue()
  })
  const page=await context.newPage()
  const home=()=>page.goto(origin+'/?utm_source=friend',{waitUntil:'networkidle'})
  await home()
  const privacy=()=>page.click('footer [data-privacy]')
  await privacy()
  assert.equal(await page.isChecked('#metrics'),false)
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('rpSession')),null)
  assert.deepEqual(sent,[])
  const enable=page.waitForResponse(r=>r.url().endsWith('/api/event'))
  await page.check('#metrics')
  assert.equal((await enable).status(),200)
  await page.click('#privacy .exit')
  const offline=page.waitForResponse(r=>r.url().endsWith('/api/usage'))
  await Promise.all([page.waitForEvent('download'),page.click('.quick-links [download]')])
  assert.equal((await offline).status(),200)
  assert.deepEqual(sent[1].data.events,['offline_download'])
  assert.equal(sent[1].data.channel,'friend')
  await privacy()
  await page.uncheck('#metrics')
  await page.click('#privacy .exit')
  await home()
  assert.equal(await page.evaluate(()=>sessionStorage.rpSession),undefined)
  assert.equal(sent.length,2)
  sent.length=0

  await page.click('.actions a[href="/check/#sample"]')
  await page.locator('#tour-picks button').first().click()
  await page.click('#tour-next')
  await page.click('#merge-renders')
  await Promise.all([page.waitForEvent('download'),page.click('#tour-save')])
  const review=async()=>{
    const [tab]=await Promise.all([context.waitForEvent('page'),page.click('#usage-review')])
    await tab.waitForSelector('#send:visible')
    assert.equal(tab.url(),origin+'/feedback/')
    assert.equal(await tab.evaluate(()=>window.opener),null)
    assert.ok(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    return tab
  }
  const sample=await review()
  assert.equal(await sample.locator('#actions li').count(),3)
  assert.ok(!(await sample.innerText('body')).includes('S20'))
  await sample.close()
  assert.deepEqual(sent,[])
  page.once('dialog',d=>d.accept())
  await page.click('#tour-own')
  const list=text=>({name:'confidential.csv',mimeType:'text/csv',buffer:Buffer.from(text)})
  await page.setInputFiles('[data-source=plan] input',list('confidential'))
  await page.setInputFiles('[data-source=outputs] input',list('confidential_1.mp4'))
  await page.click('#check')
  const [saved]=await Promise.all([page.waitForEvent('download'),page.click('#save-project')])
  await page.click('#back')
  page.once('dialog',d=>d.accept())
  await page.setInputFiles('#project-file',{name:'confidential.json',mimeType:'application/json',buffer:readFileSync(await saved.path())})
  await page.click('#add-renders')
  await page.setInputFiles('#render-files',list('confidential_2.mp4'))
  await page.click('#merge-renders')
  await page.click('#export')
  await Promise.all([page.waitForEvent('download'),page.click('#full')])
  await page.keyboard.press('Escape')
  const feedback=await review()
  assert.deepEqual(sent,[])
  assert.equal(await feedback.locator('#actions li').count(),8)
  await feedback.screenshot({path:'test-results/usage-review.png'})
  await feedback.click('#send')
  await feedback.getByText('Could not confirm',{exact:false}).waitFor()
  await feedback.click('#send')
  await feedback.getByText('Summary sent',{exact:false}).waitFor()
  assert.equal(sent.length,2)
  assert.deepEqual(sent[0],sent[1])
  const {session}=sent[0].data
  assert.match(session,/^[0-9a-f-]{36}$/)
  assert.deepEqual(sent[0],{path:'/api/usage',data:{consent:true,channel:'unknown',session,events:[
    'checker_open','sample_open','sample_kept','batch_checked','project_saved','project_opened','renders_added','report_exported'
  ]}})
  await feedback.goto(origin+'/feedback/#'+session+',checker_open,invalid')
  assert.ok(await feedback.isHidden('#send'))
  await page.addInitScript(()=>Object.defineProperty(navigator,'globalPrivacyControl',{get:()=>true}))
  await page.goto(origin+'/check/',{waitUntil:'networkidle'})
  assert.ok(await page.isHidden('#usage-review'))
  assert.equal(sent.length,2)
  assert.deepEqual(errors,[])
  await context.close()
  console.log('Feedback PASS · opt-in, withdrawal, skipped sample, filenames excluded, retry, GPC')
}

;(async()=>{
  const browser=await chromium.launch({args:['--disable-background-networking']})
  try {await check(browser)} finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
