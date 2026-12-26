// PICK=B node takepilot/production/umbra/audit.cjs [optional separate fixture directory]
// Add CHECKER_HTML=output/ReelPreflight.html VIEWPORT=390 (or 320) to verify
// the standalone file on touch screens against the existing desktop report.
// The checker receives the real clip paths via its file input. Only the separate
// production review has access to durations, sound and editorial approval.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const {pathToFileURL} = require('node:url')
const {chromium} = require('playwright')
const {parseCsv, parsePlan, parseOutputs, outputsCSV} = require('../../public/csv.js')

const base = process.argv[2] ? path.resolve(process.argv[2]) : path.resolve(__dirname, '../../../output/umbra')
const input = (...parts) => path.join(base, ...parts)
const read = file => fs.readFileSync(file, 'utf8')
const site = 'http://127.0.0.1:8793'
const standalone = process.env.CHECKER_HTML
const entry = standalone ? pathToFileURL(path.resolve(standalone)).href : site+'/check/'
const width = Number(process.env.VIEWPORT || 1320)
assert.ok(Number.isInteger(width) && width >= 320 && width <= 3840, 'Invalid viewport')
const mobile = width <= 700
const mode = standalone ? 'offline-'+width : process.env.VIEWPORT ? 'local-'+width : ''
const report = name => input('reports', mode, name)
const ids = ['S01', 'S02', 'S03', 'S04', 'S05']
const clips = ['S01_orbit.mp4', 'S02_rings_short.mp4', 'S03_moon_A.mp4',
  'S03_moon_B.mp4', 'S04_sun_muted.mp4', 'S050_home.mp4']
const repairs = ['S02_rings.mp4', 'S04_sun.mp4']
assert.match(process.env.PICK || '', /^[AB]$/, 'Set PICK=A or PICK=B after comparing the two moon shots.')
const moon = 'S03_moon_' + process.env.PICK + '.mp4'
const delivery = [clips[0], repairs[0], moon, repairs[1], clips[5]]
const plan = parsePlan(read(input('shot-list.csv')))
const review = parseOutputs(read(input('review.csv')))
const additions = parseOutputs(read(input('repairs.csv')))
assert.deepEqual(plan, ids.map(id => ({id, seconds:4, sound:true})))
assert.deepEqual(review.map(f => f.filename).sort(), clips)
assert.deepEqual(additions.map(f => f.filename).sort(), repairs)
assert.deepEqual(fs.readdirSync(input('initial')).filter(n => /\.mp4$/i.test(n)).sort(), clips)
const paths = clips.map(name => input('initial', name))
for (const file of paths) assert.ok(fs.statSync(file).size > 0, file)
fs.mkdirSync(report(''), {recursive:true})

// Observe the actual browser APIs, including paths that bypass FileReader.
function watchFiles() {
  window.observed = {reads:[], violations:[], touches:0}
  window.addEventListener('touchstart', () => window.observed.touches++, {passive:true})
  const check = file => {
    if (!(file instanceof File)) return
    window.observed.reads.push(file.name)
    if (!file.name.endsWith('.csv')) window.observed.violations.push('media read: ' + file.name)
  }
  function wrap(proto, methods, self=false) {
    for (const method of methods) {
      const original = proto[method]
      if (!original) continue
      proto[method] = function (...args) {
        check(self ? this : args[0])
        return original.apply(this, args)
      }
    }
  }
  wrap(Blob.prototype, ['arrayBuffer','bytes','slice','stream','text'], true)
  wrap(FileReader.prototype, ['readAsArrayBuffer','readAsBinaryString','readAsDataURL','readAsText'])
  wrap(URL, ['createObjectURL'])
  window.addEventListener('securitypolicyviolation', e => window.observed.violations.push(e.violatedDirective))
}

async function checker(browser) {
  const context = await browser.newContext({
    viewport:{width,height:mobile ? (width===320 ? 568 : 844) : 980},
    hasTouch:mobile, isMobile:mobile, offline:!!standalone,
    serviceWorkers:'block', reducedMotion:'reduce'
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  const errors = []
  let offline = false
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => {if (m.type()==='error') errors.push(m.text())})
  await page.addInitScript(watchFiles)
  await context.route('**/*', route => {
    const req = route.request(), url = new URL(req.url())
    if (!offline && req.method()==='GET' && (standalone
      ? req.url()===entry : url.origin===site && !url.pathname.startsWith('/api/'))) {
      return route.continue()
    }
    errors.push('Unexpected request: ' + url.pathname)
    return route.abort()
  })
  // BrowserContext is offline before navigation. The route above additionally
  // blocks everything except the single local HTML document from the outset.
  if (standalone) assert.equal(await page.evaluate(() => navigator.onLine), false)
  const response = await page.goto(entry, {waitUntil:'networkidle'})
  if (!standalone) assert.equal(response.status(), 200)
  assert.equal(page.url(), entry)
  await page.evaluate(() => document.fonts.ready)
  offline = true
  await context.setOffline(true)
  if (standalone && await page.evaluate(() => navigator.onLine)) {
    // Chromium resets its renderer network indicator on file: process swaps.
    // Reapply the offline network conditions to the new renderer as well.
    const cdp = await context.newCDPSession(page)
    await cdp.send('Network.enable')
    await cdp.send('Network.emulateNetworkConditions', {
      offline:true, latency:0, downloadThroughput:0, uploadThroughput:0
    })
  }
  assert.equal(await page.evaluate(() => navigator.onLine), false)

  async function fit() {
    const layout = await page.evaluate(() => ({
      width:document.documentElement.clientWidth,
      overflow:[document.documentElement, ...document.querySelectorAll('dialog[open]')]
        .filter(el => el.scrollWidth > el.clientWidth+1).map(el => el.id || el.tagName)
    }))
    assert.equal(layout.width, width)
    assert.deepEqual(layout.overflow, [], 'Horizontal overflow at '+width+'px')
  }
  await fit()
  const choose = (key, files) => page.locator('[data-source='+key+'] input').setInputFiles(files)
  const activate = locator => mobile ? locator.tap() : locator.click()
  const click = async id => {
    await activate(page.locator('#'+id))
    if (id==='export' || id==='back' || id==='save') await fit()
  }
  const close = () => mobile ? page.locator('#downloads [data-cancel]').tap() : page.keyboard.press('Escape')
  const shot = id => page.locator('button.row').filter({
    has:page.locator('.id', {hasText:new RegExp('^'+id+'$')})
  })
  async function inspect(files, counts, screenshot) {
    await choose('outputs', files)
    await click('check')
    await page.locator('#report').waitFor()
    await fit()
    assert.deepEqual((await page.locator('.stats b').allTextContents()).map(Number), counts)
    if (screenshot) {
      if (!mobile) await page.mouse.move(1, 1)
      await page.screenshot({path:report(screenshot), fullPage:true, animations:'disabled'})
    }
  }
  async function download(button, name) {
    const [file] = await Promise.all([page.waitForEvent('download'), click(button)])
    assert.equal(await file.failure(), null)
    if (name) await file.saveAs(report(name))
    return read(await file.path())
  }
  async function verify() {
    const audit = await page.evaluate(() => window.observed)
    if (mobile) assert.ok(audit.touches > 0, 'Expected touch events')
    assert.ok(audit.reads.includes('shot-list.csv'), 'The read monitor must observe the shot plan')
    assert.deepEqual(audit.violations, [])
    assert.deepEqual(errors, [])
    assert.deepEqual(await page.evaluate(() => [localStorage.length,sessionStorage.length]), [0,0])
  }
  return {page, choose, click, shot, inspect, download, verify, activate, close, fit}
}

function rows(text) {
  const [header, ...data] = parseCsv(text)
  assert.deepEqual(header.slice(0,3), ['shot_id','decision','selected_or_candidate'])
  assert.equal(header.at(-1), 'filenames')
  return data
}
const decisions = data => data.map(row => row.slice(0,3))
const filenames = data => data.flatMap(row => JSON.parse(row.at(-1))).sort()

async function run(browser) {
  // Preload two isolated contexts before either sees a project. The second
  // receives only the exported CSV pair and has no access to the first tab.
  const [main, restore] = await Promise.all([checker(browser), checker(browser)])
  const {page, choose, click, shot, inspect, download, activate, close, fit} = main
  await choose('plan', input('shot-list.csv'))
  const shuffled = [5,3,1,4,0,2].map(i => paths[i])
  await inspect(shuffled, [6,0,5,1])
  await click('export')
  const names = rows(await download('full','names-only.csv'))
  assert.deepEqual(filenames(names), clips)
  assert.deepEqual(names.map(row => row.slice(0,2)), [
    ...ids.slice(0,4).map(id => [id,'pending_review']), ['S05','unmatched'], ['S050','outside_plan']
  ])
  await close()
  await click('back')

  // A duplicate must be flagged and not counted twice. Replacing it with
  // the same six paths in another order must yield exactly the same decisions.
  await choose('outputs', [...shuffled, paths[0]])
  const duplicate = page.locator('[data-source=outputs] .error:visible')
  await duplicate.waitFor()
  await fit()
  assert.match(await duplicate.innerText(), /duplicate/i)
  assert.ok(await page.isDisabled('#check'))
  await inspect(paths, [6,0,5,1])
  await click('export')
  const sorted = rows(await download('full'))
  assert.deepEqual(decisions(sorted), decisions(names))
  assert.deepEqual(filenames(sorted), clips)
  await close()
  await click('back')
  console.log('PASS: duplicate rejected, order independent, six names and zero approvals')

  await inspect(input('review.csv'), [6,1,4,1], 'initial.png')
  await click('export')
  const initial = rows(await download('full','initial-report.csv'))
  assert.deepEqual(decisions(initial), [
    ['S01','ready',clips[0]], ['S02','too_short',clips[1]], ['S03','choose_version',''],
    ['S04','missing_sound',clips[4]], ['S05','unmatched',''], ['S050','outside_plan','']
  ])
  assert.deepEqual(filenames(initial), clips)
  assert.deepEqual(rows(await download('issues','exceptions.csv')), initial.slice(1))
  await close()
  console.log('PASS: one ready, four shots to review and one extra file, exact five-row exceptions export')

  await activate(shot('S03'))
  await page.selectOption('#take', {label:moon})
  if (mobile) await page.locator('#preferred').tap()
  else await page.check('#preferred')
  await fit()
  await click('save')
  await activate(shot('S050'))
  assert.equal(await page.locator('#take option:checked').textContent(), clips[5])
  await page.fill('#assignment','S05')
  await fit()
  await click('save')
  assert.deepEqual(await page.locator('.stats b').allTextContents(), ['5','3','2','0'])
  await click('export')
  const partial = parseOutputs(await download('save-outputs','partial-reviewed.csv'))
  assert.deepEqual(partial, review.map(f => ({...f,
    shot:f.filename===clips[5] ? 'S05' : f.shot, selected:f.filename===moon
  })))
  await close()
  await click('back')

  const merged = [...partial, ...additions]
  await inspect({name:'merged.csv', mimeType:'text/csv', buffer:Buffer.from(outputsCSV(merged))},
    [5,5,0,0], 'final.png')
  await click('export')
  assert.ok(await page.isDisabled('#issues'))
  const complete = await download('full','delivery-report.csv')
  const final = rows(complete)
  assert.deepEqual(decisions(final), ids.map((id,i) => [id,'ready',delivery[i]]))
  assert.deepEqual(filenames(final), [...clips,...repairs].sort())
  assert.deepEqual(parseOutputs(await download('save-outputs','reviewed-outputs.csv')), merged)
  assert.deepEqual(parsePlan(await download('save-plan','shot-list.csv')), plan)
  await main.verify()
  console.log('PASS: five ready in shot order: ' + delivery.join(', '))

  await restore.choose('plan',report('shot-list.csv'))
  await restore.inspect(report('reviewed-outputs.csv'), [5,5,0,0])
  await restore.click('export')
  assert.equal(await restore.download('full'), complete)
  await restore.verify()
  console.log('PASS: identical report in clean offline session, no browser media reads or post-load requests')
  if (standalone && mobile) {
    const fromDesktop = fs.readFileSync(input('reports','delivery-report.csv'))
    assert.deepEqual(fs.readFileSync(report('delivery-report.csv')), fromDesktop)
    console.log('PASS: offline from initial load, touch and no horizontal overflow at '+width+
      'px, delivery report identical to desktop ('+fromDesktop.length+' bytes)')
  }
}

;(async () => {
  const browser = await chromium.launch({args:['--disable-background-networking']})
  try { await run(browser) } finally { await browser.close() }
})().catch(error => {console.error(error); process.exitCode=1})
