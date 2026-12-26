// A fresh browser context must recover the entire batch from one JSON file.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const {readFile} = require('node:fs/promises')
const {mkdirSync} = require('node:fs')
const {join} = require('node:path')
const {pathToFileURL} = require('node:url')
const {parseOutputs} = require('../public/csv.js')

const site = new URL(process.env.BASE_URL || 'http://127.0.0.1:8789/')
assert.ok(site.protocol === 'http:' && site.hostname === '127.0.0.1')
const standalone = process.env.CHECKER_HTML
const url = standalone ? pathToFileURL(standalone).href : site.origin+'/check/'
const errors = []

async function open(browser) {
  const context = await browser.newContext({serviceWorkers:'block', offline:!!standalone})
  const p = await context.newPage()
  p.setDefaultTimeout(5000)
  p.on('pageerror', e=>errors.push(e.message))
  p.on('console', message=>{
    if (message.type()==='error') errors.push(message.text())
  })
  let loaded = false
  await context.route('**/*', route=>{
    const request = route.request(), u = new URL(request.url())
    if (u.protocol==='blob:') return route.continue()
    if (!loaded && request.method()==='GET' && (standalone ? u.href===url :
      u.origin===site.origin && !u.pathname.startsWith('/api/'))) return route.continue()
    errors.push('Unexpected request '+u.pathname)
    return route.abort()
  })
  await p.goto(url, {waitUntil:'networkidle'})
  loaded = true
  await context.setOffline(true)
  return p
}

async function download(p, selector) {
  const [file] = await Promise.all([p.waitForEvent('download'), p.click(selector)])
  return {name:file.suggestedFilename(), buffer:await readFile(await file.path())}
}

async function test(browser) {
  const csv = text=>({name:'batch.csv', mimeType:'text/csv', buffer:Buffer.from(text)})
  const ids = Array.from({length:30}, (_,i)=>'S'+String(i+1).padStart(2,'0'))
  const initial = ['filename,version,review,selected', ...ids.flatMap(id=>
    [1,2,3,4].map(n=>id+'_T'+n+'.mp4,final,approved,'+(n===2?'yes':'no')))].join('\n')
  const prior = parseOutputs(initial)
  const first = await open(browser)
  await first.setInputFiles('[data-source=plan] input[type=file]', csv(ids.join('\n')))
  await first.setInputFiles('[data-source=outputs] input[type=file]', csv(initial))
  await first.click('#check')
  const project = await download(first, '#save-project')
  assert.match(project.name, /\.json$/i)
  await first.context().close()

  const p = await open(browser)
  const restore = buffer=>p.setInputFiles('#project-file', {...project, mimeType:'application/json', buffer})
  await restore(Buffer.from('{broken'))
  await p.waitForSelector('#project-error:visible')
  assert.ok(await p.isVisible('#import'))
  await restore(project.buffer)
  await p.waitForSelector('#report:visible')
  const ready = ()=>p.locator('button.row[data-decision=ready] .id').allTextContents()
  assert.deepEqual(await ready(), ids)
  await p.click('#back')
  await restore(Buffer.from('{"version":0}'))
  await p.waitForSelector('#project-error:visible')
  p.once('dialog',async d=>{
    assert.match(d.message(),/picks/)
    await d.dismiss()
  })
  await p.setInputFiles('[data-source=outputs] input[type=file]',csv('S01_new.mp4'))
  await p.click('#check')
  assert.deepEqual(await ready(), ids)

  // Simulate picking the whole render folder again, including yesterday's files.
  const changed = ids.slice(0,20)
  const added = changed.map(id=>id+'_T5.mp4')
  const reruns = csv([...prior.map(f=>f.filename), ...added].join('\n'))
  async function merge() {
    await p.click('#add-renders')
    await p.setInputFiles('#render-files', reruns)
    await p.click('#merge-renders')
    await p.waitForSelector('#merge-renders', {state:'hidden'})
  }
  async function outputs() {
    await p.click('#export')
    const file = await download(p, '#save-outputs')
    await p.keyboard.press('Escape')
    return parseOutputs(file.buffer.toString('utf8'))
  }
  await merge()
  await p.click('#changes')
  assert.deepEqual(await ready(), changed)
  await p.locator('button.row').first().click()
  assert.match(await p.innerText('#take option:checked'),/New.*S01_T5/)
  await p.keyboard.press('Escape')
  await p.click('#reset-filter')
  assert.deepEqual(await ready(), ids)
  const merged = await outputs()
  assert.equal(merged.length, 140)
  const byName = files=>new Map(files.map(file=>[file.filename,file]))
  assert.deepEqual(byName(merged), byName([...prior, ...parseOutputs(added.join('\n'))]))
  await merge()
  assert.match(await p.innerText('#feedback'), /No new filenames/)
  assert.deepEqual(await outputs(), merged)
  assert.deepEqual(errors, [])
  console.log('Reruns PASS · 30 picks restored, 20 new takes pending, duplicates ignored')
}

async function clips(browser) {
  const p = await open(browser)
  await p.setViewportSize({width:390,height:844})
  const plan = 'shot_id,min_continuous_seconds\nS01,3\nS02,5\nS03,4'
  const buffer = await readFile(join(__dirname,'../public/umbra/moon-a.mp4'))
  const clip = (name,bytes=buffer)=>({name, mimeType:'video/mp4', buffer:bytes})
  await p.setInputFiles('[data-source=plan] input', {name:'shots.csv',mimeType:'text/csv',buffer:Buffer.from(plan)})
  await p.setInputFiles('[data-source=outputs] input', [
    clip('S01.mov.mp4'),clip('S02.mp4'),clip('S03.mp4',Buffer.from('not a video'))
  ])
  await p.check('#measure')
  await p.click('#check')
  const row = id=>p.locator('.row').filter({has:p.locator('.id',{hasText:id})})
  assert.match(await row('S01').innerText(),/4 s total/)
  assert.equal(await row('S02').getAttribute('data-decision'),'too_short')
  assert.match(await row('S03').innerText(),/Duration unavailable/)
  await p.click('#flags')
  assert.equal(await p.locator('button.row').count(),2)
  await p.click('#reset-filter')
  await row('S01').click()
  assert.equal(await p.inputValue('#seconds'),'')
  await p.selectOption('#version','final')
  await p.selectOption('#review','approved')
  await p.fill('#seconds','4.001')
  await p.click('#save')
  assert.match(await p.innerText('#inspect .error'),/exceed/)
  await p.fill('#seconds','3')
  await p.check('#preferred')
  await p.click('#save')
  await p.click('#add-renders')
  const again = [clip('S01_t2.mp4'),clip('S01.mov.mp4',Buffer.alloc(0))]
  await p.setInputFiles('#render-files',again)
  await p.waitForSelector('#merge-renders:enabled')
  assert.match(await p.innerText('#merge-summary'),/1 new file.*1 existing/)
  assert.ok(await p.locator('#append').evaluate(d=>d.scrollWidth<=d.clientWidth+1))
  await p.keyboard.press('Escape')
  assert.match(await p.innerText('#description'),/3 output/)
  await p.click('#add-renders')
  await p.setInputFiles('#render-files',again)
  await p.click('#merge-renders')
  assert.equal(await row('S01').getAttribute('data-decision'),'ready')
  await p.click('#export')
  const rows = parseOutputs((await download(p,'#save-outputs')).buffer.toString())
  assert.deepEqual(rows.map(f=>f.duration),[4,4,null,4])
  assert.deepEqual(rows.map(f=>f.seconds),[3,null,null,null])
  assert.equal(rows[0].selected,true)
  await p.keyboard.press('Escape')
  await p.click('#changes')
  await row('S01').click()
  assert.match(await p.innerText('#clip-length'),/4 s total/)
  await p.keyboard.press('Escape')
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  assert.deepEqual(errors, [])
  await p.context().close()
  console.log('Duration PASS · real MP4, unreadable fallback, cancel, add, manual approval and export')
}

async function sample(browser) {
  const p = await open(browser)
  const prefix = 'test-results/'+(standalone?'offline-':'')+'reruns'
  mkdirSync('test-results',{recursive:true})
  await p.setViewportSize({width:standalone?320:1280,height:862})
  await p.click('#sample')
  const shot = p.locator('button.row').filter({has:p.locator('.id',{hasText:'S20'})})
  await shot.click()
  await p.selectOption('#take',{index:1})
  const pick = await p.innerText('#take option:checked')
  await p.check('#preferred')
  await p.click('#save')
  await p.click('#add-renders')
  await p.click('#sample-rerun')
  await p.waitForSelector('#merge-renders:enabled')
  assert.match(await p.innerText('#merge-summary'),/3 new files/)
  assert.ok(await p.locator('#append').evaluate(d=>d.scrollWidth<=d.clientWidth+1))
  await p.screenshot({path:prefix+'-preview.png'})
  await p.click('#merge-renders')
  await p.click('#changes')
  assert.deepEqual(await p.locator('button.row .id').allTextContents(),['S01','S16','S20'])
  assert.ok((await shot.innerText()).includes(pick))
  assert.equal(await shot.getAttribute('data-decision'),'ready')
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await p.screenshot({path:prefix+'-added.png'})
  assert.deepEqual(errors, [])
  await p.context().close()
  console.log('Sample PASS · S20 pick kept, new take highlighted')
}

;(async()=>{
  const browser = await chromium.launch({args:['--disable-background-networking']})
  try { await test(browser); await clips(browser); await sample(browser) } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1})
