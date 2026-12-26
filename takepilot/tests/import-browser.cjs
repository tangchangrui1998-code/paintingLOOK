// Load the local checker once, then exercise actual drag/drop handlers offline.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const site = new URL(process.env.BASE_URL || 'http://127.0.0.1:8789/')
assert.ok(site.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(site.hostname),
  'Only run the import checks against a local preview')

function audit() {
  const violations = window.violations = []
  window.reads = []
  window.addEventListener('securitypolicyviolation', e => violations.push(e.violatedDirective))
  function watch(obj, method, inspect) {
    const original = obj[method]
    if (original) obj[method] = function (...args) {
      inspect.call(this, ...args)
      return original.apply(this, args)
    }
  }
  const checkBlob = file => {
    if (file instanceof File) {
      window.reads.push(file.name)
      if (!file.name.endsWith('.csv') || file.size > 2*1024*1024) violations.push('read '+file.name)
    }
  }
  for (const method of ['text', 'arrayBuffer', 'bytes', 'stream', 'slice']) {
    watch(Blob.prototype, method, function () { checkBlob(this) })
  }
  for (const method of ['readAsText', 'readAsDataURL', 'readAsArrayBuffer', 'readAsBinaryString']) {
    watch(FileReader.prototype, method, checkBlob)
  }
  watch(URL, 'createObjectURL', checkBlob)
  watch(Storage.prototype, 'setItem', () => violations.push('Storage write'))
  watch(IDBFactory.prototype, 'open', () => violations.push('IndexedDB open'))
  // Hold a read after its bytes arrive so replacing it or clearing it is deterministic.
  const read = File.prototype.arrayBuffer
  File.prototype.arrayBuffer = async function () {
    const bytes = await read.call(this)
    if (this.name === 'slow.csv') await new Promise(resolve => { window.release = resolve })
    return bytes
  }
}

async function test(browser) {
  const context = await browser.newContext({serviceWorkers:'block', reducedMotion:'reduce'})
  const page = await context.newPage()
  page.setDefaultTimeout(5000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  let loaded = false
  await context.route('**/*', route => {
    const req = route.request()
    const u = new URL(req.url())
    if (!loaded && u.origin === site.origin && req.method() === 'GET' && !u.pathname.startsWith('/api/')) {
      return route.continue()
    }
    errors.push('Unexpected request '+u.pathname)
    return route.abort()
  })
  await page.addInitScript(audit)
  await page.goto(site.origin+'/check/', {waitUntil:'networkidle'})
  await page.evaluate(() => document.fonts.ready)
  loaded = true
  await context.setOffline(true)
  const ids = await page.locator('[id]').evaluateAll(elements => elements.map(el=>el.id))
  assert.deepEqual(ids, [...new Set(ids)], 'SVG symbols and form controls must have distinct IDs')
  const card = key => page.locator('[data-source="'+key+'"]')
  const check = page.locator('#check')
  const plan = {name:'shots.csv', text:'\uFEFFshot_id,min_continuous_seconds\r\nR01,4\r\nR02,6'}
  const outputs = {name:'cuts.csv', text:'filename,version,review,usable_continuous_seconds\nR01.mp4,final,approved,6'}
  const clip = name => ({name, type:'video/mp4', text:'PRIVATE_MEDIA_CONTENT'})
  async function drop(key, ...files) {
    const target = key ? card(key).locator('.drop') : page.locator('footer')
    await target.evaluate((el, files) => {
      const dataTransfer = new DataTransfer()
      for (const file of files) {
        const content = file.size ? new Uint8Array(file.size) : file.bytes ? Uint8Array.from(file.bytes) : file.text
        dataTransfer.items.add(new File([content], file.name, {type:file.type || 'text/csv'}))
      }
      for (const type of ['dragover','drop']) {
        const event = new DragEvent(type, {bubbles:true, cancelable:true, dataTransfer})
        el.dispatchEvent(event)
        if (files.length && !event.defaultPrevented) throw Error('Unhandled '+type)
      }
    }, files)
  }
  async function clear(selector, accept) {
    const dialog = page.waitForEvent('dialog')
    const click = page.locator(selector+' [data-clear]').click()
    const modal = await dialog
    assert.equal(modal.type(),'confirm')
    if (accept) await modal.accept()
    else await modal.dismiss()
    await click
  }
  async function release() {
    await page.evaluate(() => {
      window.release()
      delete window.release
      return new Promise(resolve => requestAnimationFrame(() => resolve()))
    })
  }
  await drop('plan')
  await card('plan').locator('.error').waitFor()
  assert.match(await card('plan').locator('.error').innerText(),/choose a file/i)
  assert.ok(await check.isDisabled())
  await drop('plan',plan)
  await drop('outputs',outputs)
  await page.locator('#check:enabled').waitFor()
  await clear('#import',false)
  assert.ok(await check.isEnabled())
  await check.click()
  assert.equal(await page.locator('[data-group="ready"] b').innerText(),'1')
  await page.locator('#back').click()

  // Invalid replacements must keep the last valid data available for an explicit edit.
  const retained = {}
  for (const key of ['plan','outputs']) {
    await card(key).locator('.paste').click()
    retained[key] = await page.locator('#text').inputValue()
    assert.match(retained[key],key==='plan' ? /R02/ : /R01\.mp4/)
    await page.keyboard.press('Escape')
  }
  for (const [key, files, error] of [
    ['plan', [{name:'empty.csv',text:''}], /Enter a list/i],
    ['plan', [{name:'bad.csv',bytes:[0xc3,0x28]}], /UTF-8/],
    ['plan', [{name:'large.csv',size:2*1024*1024+1}], /2 MiB/],
    ['plan', [{name:'rows.csv',text:Array.from({length:5001},(_,i)=>'R'+i).join('\n')}], /5,000/],
    ['plan', [{name:'dupe.csv',text:'shot_id\nR01\nr01'}], /duplicate/i],
    ['plan', [plan,outputs], /one CSV/i],
    ['plan', [clip('R01.mp4')], /shot plan/i],
    ['outputs', [clip('movie.csv')], /one list/i],
    ['outputs', [clip('R02.mp4'),outputs], /one list/i],
    ['outputs', [clip('R01.mp4'),clip('r01.MP4')], /duplicate/i],
    ['outputs', [{name:'paths.csv',text:'filename\nprivate/R01.mp4'}], /paths/i],
    ['outputs', [{name:'bad.csv',text:'filename,review\nR01.mp4,maybe'}], /review/i],
  ]) {
    await drop(key,...files)
    const panel = card(key)
    await panel.locator('.error').waitFor()
    assert.match(await panel.locator('.error').innerText(), error)
    assert.match(await panel.locator('.drop strong').innerText(),/retained/)
    assert.ok(await check.isDisabled())
    await panel.locator('.paste').click()
    assert.equal(await page.locator('#text').inputValue(),retained[key])
    await page.locator('#apply').click()
    await page.locator('#check:enabled').waitFor()
  }
  await card('plan').locator('.paste').click()
  await page.locator('#text').fill('R01\nR01')
  await page.locator('#apply').click()
  await page.locator('#paste .error').waitFor()
  assert.equal(await page.locator('#text').inputValue(),'R01\nR01')
  await drop('plan',{name:'ignored.csv',text:'R03'})
  await page.getByRole('button',{name:'Cancel',exact:true}).click()
  await card('plan').locator('.paste').click()
  assert.equal(await page.locator('#text').inputValue(),retained.plan)
  await page.keyboard.press('Escape')

  // A late success must not replace a newer selection. A late failure must not poison it.
  for (const text of ['OLD01','OLD01\nOLD01']) {
    await drop('plan',{name:'slow.csv',text})
    await page.waitForFunction(() => !!window.release)
    assert.ok(await check.isDisabled())
    await drop('plan',plan)
    await page.locator('#check:enabled').waitFor()
    await release()
    assert.ok(await check.isEnabled())
    assert.match(await card('plan').locator('.drop strong').innerText(),/2 shots loaded/)
  }
  await drop('outputs',{name:'slow.csv',text:'OLD01.mp4'})
  await page.waitForFunction(() => !!window.release)
  await drop('outputs',{name:'empty.csv',text:''})
  await card('outputs').locator('.error').waitFor()
  await release()
  assert.ok(await check.isDisabled())
  await card('outputs').locator('.paste').click()
  assert.equal(await page.locator('#text').inputValue(),retained.outputs)
  await page.keyboard.press('Escape')
  const special = 'R01_<img src=x>.mp4'
  await drop('outputs',clip(special),clip('R02_a,b.mov'))
  await check.click()
  await page.locator('#report').waitFor()
  assert.equal(await page.locator('[data-group="ready"] b').innerText(),'0')
  const rows = page.locator('#rows button.row')
  assert.equal(await rows.count(),2)
  assert.ok((await rows.first().innerText()).includes(special))
  assert.ok((await rows.last().innerText()).includes('R02_a,b.mov'))
  await rows.first().click()
  assert.equal(await page.locator('#take option').first().textContent(),special)
  assert.equal(await page.locator('#rows img, #inspect img').count(),0)
  await page.keyboard.press('Escape')
  await drop(null,clip('R03.mp4'))
  await clear('#report',false)
  assert.ok(await page.locator('#report').isVisible())
  await clear('#report',true)
  assert.ok(await check.isDisabled())
  assert.equal(await page.locator('.input.filled').count(),0)

  // Clearing in flight must also invalidate the reader ticket.
  await drop('plan',{name:'slow.csv',text:'STALE'})
  await page.waitForFunction(() => !!window.release)
  await clear('#import',true)
  await release()
  assert.equal(await page.locator('.input.filled,.input.invalid').count(),0)
  assert.ok(await check.isDisabled())
  const result = await page.evaluate(async () => ({
    violations:window.violations, reads:window.reads, local:localStorage.length,
    session:sessionStorage.length, db:(await indexedDB.databases()).length
  }))
  assert.ok(result.reads.includes('shots.csv') && result.reads.includes('cuts.csv'))
  assert.ok(!result.reads.includes('ignored.csv') && !result.reads.includes('movie.csv'))
  assert.deepEqual(result.violations,[])
  assert.deepEqual([result.local,result.session,result.db],[0,0,0])
  assert.deepEqual(errors,[])
  await context.close()
  console.log('Offline import, privacy, malformed replacements, stale reads and reset passed')
}

;(async () => {
  const browser = await chromium.launch({args:['--disable-background-networking']})
  try { await test(browser) } finally { await browser.close() }
})().catch(e => {console.error(e);process.exitCode = 1})
