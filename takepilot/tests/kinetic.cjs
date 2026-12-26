// KINETIC regression. The fixture, oracle and previous release are read-only.
// Only load the checker from a trusted origin. Cut networking before importing files.
// Verify actual downloads with the fixture answers, independent of app code.
const {chromium} = require('playwright')
const {createHash} = require('node:crypto')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const {join,resolve,basename} = require('node:path')
const {pathToFileURL} = require('node:url')
const {version} = require('../package.json')
const publicOrigin = 'https://reelpreflight.reelpreflight.workers.dev'
const kit = resolve(process.env.KINETIC_ROOT || join(__dirname,'../../output/ReelPreflight-KINETIC-20261226'))
const offline = resolve(process.env.CHECKER_HTML || join(__dirname,'../../output/ReelPreflight.html'))
const read = name=>fs.readFileSync(join(kit,name))
const legacy = name=>read(fs.existsSync(join(kit,'reference/legacy-'+name)) ? 'reference/legacy-'+name : name)
const sha = data=>createHash('sha256').update(data).digest('hex')
const answers = JSON.parse(read('reference/expected.json'))
const audit = JSON.parse(read('proof/media-audit.json'))
const output = join(__dirname,'../test-results')
fs.mkdirSync(output,{recursive:true})
const dir = fs.mkdtempSync(join(output,'kinetic-'))
console.log('KINETIC results',dir)
const keep = (name,bytes)=>fs.writeFileSync(join(dir,name),bytes,{flag:'wx'})
const files = folder=>audit.filter(a=>a.folder===folder).map(a=>{
  assert.equal(basename(a.name),a.name)
  assert.equal(a.path,folder+'/'+a.name)
  assert.equal(sha(read(a.path)),a.sha256)
  return join(kit,a.path)
})
const initial = files('01-first'), added = files('02-reruns'), limits = files('03-limits')
assert.deepEqual([initial.length,added.length,limits.length],[24,12,12])
const all = [...initial,...added]
const changed = limits.filter(path=>all.some(file=>basename(file)===basename(path)))
assert.deepEqual(changed.map(f=>basename(f)),['S01_arc_A.mp4','S03_tide_B.mp4'])
const expectedHash = new Map(audit.filter(a=>a.folder!=='03-limits').map(a=>[a.name,'sha256-'+a.sha256]))
const errors = []
function table(data) {
  const records = data.toString().replace(/^\uFEFF/,'').trimEnd().split(/\r?\n/).map(line=>{
    assert.match(line,/^"(?:[^"]|"")*"(?:,"(?:[^"]|"")*")*$/)
    return Array.from(line.matchAll(/(?:^|,)"((?:[^"]|"")*)"/g),m=>m[1].replaceAll('""','"'))
  })
  const fields = records.shift()
  assert.equal(fields.length,new Set(fields).size)
  return records.map(values=>{
    assert.equal(values.length,fields.length)
    return Object.fromEntries(fields.map((key,i)=>[key,values[i]]))
  })
}
const byName = records=>new Map(records.map(row=>[row.filename,row]))
const shot = (p,id)=>p.locator('button.row').filter({has:p.locator('.id',{hasText:new RegExp('^'+id+'$')})})
const stats = p=>p.locator('.stats b').allTextContents().then(a=>a.map(Number))
const summary = async (p,expected,flags,decisions)=>{
  assert.deepEqual(await stats(p),expected)
  if (decisions) assert.deepEqual(await p.locator('button.row').evaluateAll(rows=>Object.fromEntries(
    rows.map(row=>[row.querySelector('.id').textContent,row.dataset.decision]))),decisions)
  if (flags) {
    await p.click('#flags')
    assert.deepEqual(await p.locator('#rows button.row .id').allTextContents(),flags)
    await p.click('#reset-filter')
  }
  return expected
}
async function open(browser,{url,width}) {
  const local = url.protocol==='file:'
  const ctx = await browser.newContext({offline:local,serviceWorkers:'block',viewport:{width,height:880},
    reducedMotion:'reduce',hasTouch:width<=390})
  const p = await ctx.newPage()
  p.setDefaultTimeout(12000)
  p.on('pageerror',e=>errors.push(e.message))
  let boot = true
  await ctx.route('**/*',r=>{
    const req = r.request(), u = new URL(req.url())
    if (u.protocol==='blob:' || (boot && req.method()==='GET' && (u.href===url.href ||
        (!local && u.origin===url.origin && !u.pathname.startsWith('/api/'))))) return r.continue()
    errors.push('Unexpected request '+u.pathname)
    return r.abort()
  })
  const page = await p.goto(url.href,{waitUntil:'networkidle',timeout:url.origin===publicOrigin?45000:12000})
  boot = false
  await ctx.setOffline(true)
  if (!local) assert.equal(page.status(),200)
  assert.equal(p.url(),url.href)
  assert.equal(await p.textContent('.breadcrumb'),'Batch checker · v'+version)
  assert.equal(await p.isChecked('#measure'),false)
  return p
}
async function download(p,id) {
  if (id!=='save-project') await p.click('#export')
  const [file] = await Promise.all([p.waitForEvent('download'),p.click('#'+id)])
  assert.equal(await file.failure(),null)
  const data = fs.readFileSync(await file.path())
  if (id!=='save-project') await p.keyboard.press('Escape')
  return data
}
async function load(p,paths) {
  await p.setInputFiles('[data-source=plan] input',join(kit,'shot-list.csv'))
  await p.check('#measure')
  await p.setInputFiles('[data-source=outputs] input',paths)
  await p.click('#check')
  await p.waitForSelector('#report:visible')
}
async function restore(p,buffer) {
  await p.setInputFiles('#project-file',{name:'project.json',buffer,mimeType:'application/json'})
  await p.waitForSelector('#report:visible')
}
async function preview(p,paths) {
  await p.click('#add-renders')
  await p.check('#measure-new')
  await p.setInputFiles('#render-files',paths)
  await p.waitForSelector('#merge-renders:enabled')
  assert.ok(await p.locator('#append').evaluate(d=>d.scrollWidth<=d.clientWidth+1))
  return p.innerText('#merge-summary')
}
function checkNotes(data,name) {
  const actual = table(data), expected = table(read('reference/'+name+'.csv'))
  assert.deepEqual(actual.map(({file_fingerprint,media_issue,review_hold,...old})=>old),expected)
  for (const row of actual) {
    assert.equal(row.file_fingerprint,expectedHash.get(row.filename),row.filename)
    assert.equal(row.review_hold,'')
    assert.equal(row.media_issue,/^S12_(empty|header_only)\.mp4$/.test(row.filename)?'truncated':'')
  }
}
async function approve(p,seconds='4',sound='yes') {
  await p.selectOption('#version','final')
  await p.selectOption('#review','approved')
  await p.fill('#seconds',seconds)
  await p.selectOption('#sound',sound)
}

async function workflow(browser,mode,record) {
  let p = await open(browser,mode)
  await load(p,initial)
  record.raw = await summary(p,[17,0,16,1],answers.flags.raw)
  checkNotes(await download(p,'save-outputs'),'raw')
  await p.click('#back')
  await p.setInputFiles('[data-source=outputs] input',join(kit,'reference/day-1-reviews.csv'))
  await p.click('#check')
  record.reviewed = await summary(p,[17,6,10,1],answers.flags.initial,answers.initial_decisions)
  assert.equal(sha(await download(p,'full')),sha(read('reference/day-1-report.csv')))
  checkNotes(await download(p,'save-outputs'),'day-1-reviews')
  await shot(p,'S02').click()
  assert.equal(await p.innerText('#take option:checked'),'S02_loop_B.mp4')
  await p.keyboard.press('Escape')
  await p.getByRole('button',{name:/1 other take is short.*S02/}).click()
  assert.match(await p.innerText('#take option:checked'),/S02_loop_A_short/)
  assert.match(await p.innerText('#action'),/S02_loop_B/)
  await p.keyboard.press('Escape')
  const day1 = await download(p,'save-project')
  keep(mode.name+'-day-1.json',day1)
  assert.match(await preview(p,added),/12 new files.*0 existing skipped/)
  await p.keyboard.press('Escape')
  assert.equal(sha(await download(p,'save-project')),sha(day1))
  await p.context().close()

  p = await open(browser,mode)
  await restore(p,day1)
  assert.match(await preview(p,all),/12 new files.*24 existing skipped.*36 total/)
  assert.ok(await p.isHidden('#merge-conflicts'))
  await p.click('#merge-renders')
  record.appended = await summary(p,[17,6,10,1],answers.flags.appended,answers.appended_decisions)
  const merged = table(await download(p,'save-outputs'))
  assert.equal(merged.length,36)
  for (const f of merged.slice(24)) {
    assert.equal(f.review,'pending')
    assert.equal(f.selected,'no')
    assert.equal(f.clip_seconds,answers.lengths[f.filename])
  }
  await p.click('#changes')
  assert.equal(await p.locator('button.row').count(),12)
  await shot(p,'S03').click()
  assert.match(await p.innerText('#take option:checked'),/S03_tide_C/)
  assert.match(await p.innerText('#action'),/S03_tide_B/)
  await p.keyboard.press('Escape')
  for (const id of ['S04','S05','S08','S09','S10','S16']) {
    await shot(p,id).click()
    assert.ok((await p.innerText('#take option:checked')).includes(answers.delivery[id]))
    await approve(p,'4',id==='S05'?'no':'yes')
    await p.click('#save')
  }
  await p.click('#reset-filter')
  await shot(p,'S07').click()
  await p.selectOption('#take',{index:1})
  await p.check('#preferred')
  await p.click('#save')
  await shot(p,'S11').click()
  await p.click('#save')
  assert.match(await p.innerText('#inspect .error'),/cannot exceed/)
  await p.fill('#seconds','3')
  await p.click('#save')
  await shot(p,'S14').click()
  assert.match(await p.innerText('#take option:checked'),/S14-grid_A/)
  await p.uncheck('#preferred')
  await p.click('#save')
  await shot(p,'S150').click()
  await p.fill('#assignment','S15')
  await p.click('#save')
  record.final = await summary(p,[16,16,0,0],answers.flags.delivery)
  const notes = await download(p,'save-outputs')
  checkNotes(notes,'day-2-reviews')
  keep(mode.name+'-reviews.csv',notes)
  const delivery = await download(p,'full')
  assert.deepEqual(Object.fromEntries(table(delivery).map(r=>[r.shot_id,r.selected_or_candidate])),answers.delivery)
  const key = table(read('reference/answer-key.csv')).filter(r=>r.expected_delivery)
  const selected = byName(table(notes))
  assert.equal(key.length,16)
  for (const r of key) {
    assert.equal(answers.delivery[r.shot_id],r.expected_delivery)
    assert.equal(selected.get(r.expected_delivery).file_fingerprint,'sha256-'+r.selected_sha256)
  }
  record.deliverySHA256 = sha(delivery)
  assert.equal(record.deliverySHA256,sha(read('reference/delivery-report.csv')))
  keep(mode.name+'-delivery.csv',delivery)
  const project = await download(p,'save-project')
  record.projectSHA256 = sha(project)
  keep(mode.name+'-day-2.json',project)
  await p.context().close()
  console.log(mode.name,'24 supplied → 6 reviewed → +12 pending → 16 delivery rows match')
  return project
}

async function replacements(browser,mode,record,project) {
  let p = await open(browser,mode)
  await restore(p,project)
  assert.equal(sha(await download(p,'full')),record.deliverySHA256)
  assert.match(await preview(p,[...all].reverse()),/36 existing skipped/)
  await p.click('#merge-renders')
  assert.equal(sha(await download(p,'save-project')),sha(project))
  assert.match(await preview(p,changed),/2 to review again/)
  const conflicts = await p.locator('#replacement-list li').allTextContents()
  assert.match(conflicts[0],/S01_arc_A.*Content changed.*4 s → 3 s/)
  assert.match(conflicts[1],/S03_tide_B.*Content changed.*4 s → 4 s/)
  await p.screenshot({path:join(dir,mode.name+'-compare.png')})
  await p.keyboard.press('Escape')
  assert.equal(sha(await download(p,'save-project')),sha(project))
  await preview(p,changed)
  await p.click('#merge-renders')
  record.replaced = await summary(p,[16,14,2,0])
  const blocked = await download(p,'issues')
  keep(mode.name+'-exceptions.csv',blocked)
  assert.deepEqual(table(blocked).map(r=>[r.shot_id,r.decision,r.selected_or_candidate]),
    [['S01','pending_review',''],['S03','pending_review','']])
  const old = byName(table(JSON.parse(project).outputsCSV))
  const after = byName(table(await download(p,'save-outputs')))
  assert.equal(after.size,36)
  for (const [name,row] of after) {
    const match = changed.find(f=>basename(f)===name)
    if (!match) { assert.deepEqual(row,old.get(name)); continue }
    assert.equal(row.file_fingerprint,'sha256-'+sha(fs.readFileSync(match)))
    assert.equal(row.clip_seconds,name.startsWith('S01')?'3':'4')
    assert.deepEqual([row.version,row.review,row.selected,row.sound,row.usable_continuous_seconds,row.review_hold],
      ['unknown','pending','no','','','changed'])
  }
  const held = await download(p,'save-project')
  keep(mode.name+'-blocked.json',held)
  await p.context().close()
  p = await open(browser,mode)
  await restore(p,held)
  assert.equal(sha(await download(p,'issues')),sha(blocked))
  await preview(p,changed)
  await p.click('#merge-renders')
  assert.equal(sha(await download(p,'save-project')),sha(held))
  await shot(p,'S01').click()
  assert.match(await p.innerText('#clip-length'),/3 s.*4 s/)
  assert.ok(await p.isDisabled('#preferred'))
  await p.selectOption('#take',{index:1})
  await p.check('#preferred')
  await p.click('#save')
  await shot(p,'S03').click()
  assert.match(await p.innerText('#take option:checked'),/S03_tide_B/)
  await approve(p)
  await p.check('#preferred')
  await p.click('#save')
  record.reviewedAgain = await summary(p,[16,16,0,0])
  const recovered = table(await download(p,'full'))
  assert.equal(recovered.find(r=>r.shot_id==='S01').selected_or_candidate,'S01_arc_B.mp4')
  assert.equal(recovered.find(r=>r.shot_id==='S03').selected_or_candidate,'S03_tide_B.mp4')
  await p.context().close()
  console.log(mode.name,'36 unchanged, cancel unchanged, 2 replaced → 14 ready → explicit review → 16 ready')
}

async function boundaries(browser,mode,record) {
  let p = await open(browser,mode)
  await load(p,limits)
  const result = await download(p,'save-outputs')
  keep(mode.name+'-limits.csv',result)
  const rows = table(result)
  assert.equal(rows.length,12)
  for (const row of rows) {
    const media = audit.find(a=>a.folder==='03-limits' && a.name===row.filename)
    assert.equal(row.file_fingerprint,'sha256-'+media.sha256)
    assert.equal(row.review,'pending')
    assert.equal(row.selected,'no')
    assert.equal(row.media_issue,media.mode==='tail'?'truncated':'')
    if (media.mode==='tail' || media.mode==='audio_only') assert.equal(row.clip_seconds,'unavailable')
    else if (media.video==='h264') assert.equal(row.clip_seconds,String(+media.container.toFixed(3)))
  }
  const tail = rows.find(r=>r.filename==='S12_tail_cut.mp4')
  assert.equal(tail.media_issue,'truncated')
  record.tail = {issue:tail.media_issue,seconds:tail.clip_seconds}
  await shot(p,'S12').click()
  assert.match(await p.innerText('#clip-length'),/Incomplete/)
  assert.ok(await p.locator('#review option[value=approved]').evaluate(o=>o.disabled && o.matches(':disabled')))
  await p.screenshot({path:join(dir,mode.name+'-truncated.png')})
  // Both the control and the save path must block a stale manual approval.
  await p.selectOption('#version','final')
  await p.locator('#review').evaluate(el=>{el.value='approved';el.dispatchEvent(new Event('input'))})
  await p.fill('#seconds','4')
  await p.selectOption('#sound','yes')
  assert.ok(await p.isDisabled('#preferred'))
  await p.click('#save')
  assert.match(await p.innerText('#inspect .error'),/cannot be approved/)
  await p.keyboard.press('Escape')
  const project = await download(p,'save-project')
  await p.context().close()
  p = await open(browser,mode)
  await restore(p,project)
  assert.equal(sha(await download(p,'save-outputs')),sha(result))
  const decision = table(await download(p,'full')).find(r=>r.shot_id==='S12')
  assert.equal(decision.decision,'pending_review')
  assert.equal(decision.selected_or_candidate,'')
  assert.match(decision.reason,/Incomplete/)
  await p.context().close()
  p = await open(browser,mode)
  await restore(p,legacy('Day-1.json'))
  await summary(p,[17,6,10,1],answers.flags.initial,answers.initial_decisions)
  assert.match(await preview(p,added),/12 new files.*0 existing skipped/)
  await p.click('#merge-renders')
  await summary(p,[17,6,10,1],answers.flags.appended,answers.appended_decisions)
  await p.context().close()
  p = await open(browser,mode)
  await restore(p,legacy('Day-2.json'))
  assert.equal(sha(await download(p,'full')),record.deliverySHA256)
  await preview(p,changed)
  const unverified = await p.locator('#replacement-list li').allTextContents()
  assert.equal(unverified.length,2)
  for (const line of unverified) assert.match(line,/No previous fingerprint/)
  await p.click('#merge-renders')
  record.legacy = await summary(p,[16,14,2,0])
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await p.context().close()
  console.log(mode.name,'12 boundaries, manual approval blocked, legacy replacements held')
}

async function repair(browser,mode,record,project) {
  const p = await open(browser,mode)
  await restore(p,project)
  // Give the damaged fixture the name of an automatic winner in memory.
  // Change a non-winning alternative at the same time.
  const as = (name,path)=>({name,buffer:read(path),mimeType:'video/mp4'})
  await preview(p,[as('S12_rescue.mp4','03-limits/S12_tail_cut.mp4'),
    as('S03_tide_A.mp4','03-limits/S03_tide_B.mp4')])
  await p.click('#merge-renders')
  record.damagedWinner = await summary(p,[16,15,1,0])
  const damaged = await download(p,'save-outputs')
  const rows = byName(table(damaged))
  assert.equal(rows.get('S12_rescue.mp4').media_issue,'truncated')
  assert.equal(rows.get('S12_rescue.mp4').review_hold,'changed')
  assert.equal(rows.get('S03_tide_A.mp4').review_hold,'candidate')
  assert.equal(rows.get('S03_tide_B.mp4').selected,'yes')
  const exceptions = table(await download(p,'issues'))
  assert.deepEqual(exceptions.map(r=>r.shot_id),['S12'])
  assert.match(exceptions[0].reason,/Incomplete/)
  // An exported review sheet can carry valid *old* fingerprints. Adding it
  // with checks enabled is still a list import, never a repair of a video.
  const oldTable = {name:'before-damage.csv',mimeType:'text/csv',buffer:Buffer.from(JSON.parse(project).outputsCSV)}
  assert.match(await preview(p,oldTable),/36 existing skipped.*List only.*contents not compared/)
  assert.equal(await p.locator('#replacement-list li').count(),0)
  await p.click('#merge-renders')
  assert.equal(sha(await download(p,'save-outputs')),sha(damaged))
  await summary(p,[16,15,1,0])
  await p.click('#back')
  await p.uncheck('#measure')
  await p.setInputFiles('[data-source=outputs] input',join(kit,'01-first/S12_rescue.mp4'))
  await p.waitForSelector('[data-source=outputs] .error:visible')
  assert.match(await p.innerText('[data-source=outputs] .error'),/local checks/)
  assert.ok(await p.isDisabled('#check'))
  await p.setInputFiles('[data-source=outputs] input',join(kit,'reference/day-2-reviews.csv'))
  await p.waitForSelector('[data-source=outputs] .error:visible')
  assert.match(await p.innerText('[data-source=outputs] .error'),/blocked/)
  assert.ok(await p.isDisabled('#check'))
  await p.setInputFiles('[data-source=outputs] input',{name:'checked.csv',mimeType:'text/csv',buffer:damaged})
  await p.click('#check')
  assert.equal(sha(await download(p,'save-outputs')),sha(damaged))
  await preview(p,join(kit,'01-first/S12_rescue.mp4'))
  await p.click('#merge-renders')
  await summary(p,[16,15,1,0])
  await shot(p,'S12').click()
  assert.match(await p.innerText('#take option:checked'),/S12_rescue/)
  assert.ok(await p.locator('#review option[value=approved]').evaluate(o=>!o.disabled && o.matches(':enabled')))
  assert.equal(await p.inputValue('#review'),'pending')
  await approve(p)
  await p.click('#save')
  record.repaired = await summary(p,[16,16,0,0])
  assert.equal(sha(await download(p,'full')),record.deliverySHA256)
  await p.context().close()
  console.log(mode.name,'damaged winner held, other pick kept, stale list skipped, unchecked video and stale approval refused, repair requires new approval')
}

;(async()=>{
  const modes = [1440,390].map(width=>({name:'offline-'+width,width,url:pathToFileURL(offline)}))
  if (process.env.BASE_URL) {
    const base = new URL(process.env.BASE_URL)
    const live = base.origin===publicOrigin
    assert.ok(!base.username && !base.password && base.pathname==='/' && !base.search && !base.hash)
    assert.ok(live || (base.protocol==='http:' && base.hostname==='127.0.0.1'))
    const url = new URL('/check/',base.origin)
    for (const width of (live ? [1280,390] : [1280])) {
      modes.push({name:(live?'live-':'web-')+width,width,url})
    }
  }
  const browser = await chromium.launch({args:['--disable-background-networking']})
  const results = {version,chromium:browser.version(),offlineSHA256:sha(fs.readFileSync(offline)),runs:[]}
  try {
    for (const mode of modes) {
      const record = {mode:mode.name}
      const project = await workflow(browser,mode,record)
      await replacements(browser,mode,record,project)
      await boundaries(browser,mode,record)
      await repair(browser,mode,record,project)
      assert.deepEqual(errors,[])
      if (results.runs.length) {
        assert.equal(record.projectSHA256,results.runs[0].projectSHA256,'Day-2 snapshot differs between modes')
        assert.equal(record.deliverySHA256,results.runs[0].deliverySHA256,'Delivery report differs between modes')
      }
      results.runs.push(record)
    }
    keep('results.json',JSON.stringify(results,null,2)+'\n')
    console.log('PASS',results.runs.length,'KINETIC workflows')
  } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1})
