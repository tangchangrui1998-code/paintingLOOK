// Exercise both entries and verify that the guided pick lands in a real project.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const {readFileSync, mkdirSync} = require('node:fs')
const {pathToFileURL} = require('node:url')
const {parseProject} = require('../public/check/project.js')

const site = new URL(process.env.BASE_URL || 'http://127.0.0.1:8793')
assert.ok(site.protocol==='http:' && site.hostname==='127.0.0.1')
const standalone = process.env.CHECKER_HTML
const url = standalone ? pathToFileURL(standalone).href : site.origin+'/check/'
mkdirSync('test-results',{recursive:true})

async function exercise(browser, width, direct, pick) {
  const context = await browser.newContext({viewport:{width,height:width===320?640:850},
    serviceWorkers:'block',offline:!!standalone,reducedMotion:'reduce'})
  try {
    const p = await context.newPage(), errors = []
    p.setDefaultTimeout(5000)
    p.on('pageerror',e=>errors.push(e.message))
    p.on('console',m=>{if (m.type()==='error') errors.push(m.text())})
    let loaded = false
    await context.route('**/*',route=>{
      const request = route.request(), target = new URL(request.url())
      target.hash = ''
      if (target.protocol==='blob:') return route.continue()
      if (!loaded && request.method()==='GET' && (standalone ? target.href===url :
        target.origin===site.origin && !target.pathname.startsWith('/api/'))) return route.continue()
      errors.push('Unexpected request '+target.pathname)
      return route.abort()
    })
    await p.goto(url+(direct?'#sample':''),{waitUntil:'networkidle'})
    loaded = true
    await context.setOffline(true)
    if (!direct) await p.click('#sample')
    const step = async n=>{
      await p.waitForSelector('#tour[data-step="'+n+'"]:visible')
      assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
        [...document.querySelectorAll('#tour button:not([hidden])')].every(b=>b.scrollWidth<=b.clientWidth+1)),
        'Overflow at '+width+' px, step '+n)
      await p.screenshot({path:'test-results/'+(standalone?'offline-':'')+'tour-'+width+'-'+n+'.png'})
    }
    await step(1)
    if (standalone) assert.equal(await p.locator('#usage-review').count(),0)
    assert.equal(await p.locator('#tour-picks button').count(),2)
    assert.ok(await p.locator('#tour-picks').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight))
    const picked = 'S20_T01_0000'+(pick+1)+'_.mp4'
    await p.locator('#tour-picks button').nth(pick).click()
    await step(2)
    assert.ok((await p.innerText('#tour-detail')).includes(picked))
    const shot = p.locator('button.row').filter({has:p.locator('.id',{hasText:'S20'})})
    assert.equal(await shot.getAttribute('data-decision'),'ready')
    assert.ok((await shot.innerText()).includes(picked))

    await p.click('#tour-next')
    await p.waitForSelector('#merge-renders:enabled')
    assert.match(await p.innerText('#merge-summary'),/3 new files/)
    assert.ok(await p.isHidden('#render-drop'))
    await p.keyboard.press('Escape')
    assert.match(await p.innerText('#description'),/23 output files/)
    assert.equal(await p.getAttribute('#tour','data-step'),'2')
    await p.click('#tour-next')
    await p.click('#merge-renders')
    await step(3)
    assert.ok((await p.innerText('#tour-detail')).includes(picked))
    assert.match(await p.innerText('#tour-new'),/Pending review.*S20_T03\.mp4/)
    assert.match(await p.innerText('#description'),/26 output files/)
    assert.ok((await shot.innerText()).includes(picked))
    const [file] = await Promise.all([p.waitForEvent('download'),p.click('#tour-save')])
    const buffer = readFileSync(await file.path())
    const project = parseProject(buffer.toString('utf8'))
    assert.equal(project.sample,true)
    assert.equal(project.outputs.length,26)
    assert.deepEqual(project.outputs.filter(f=>f.selected).map(f=>f.filename),[picked])
    assert.equal(project.outputs.find(f=>f.filename==='S20_T03.mp4').review,'pending')

    p.once('dialog',d=>d.dismiss())
    await p.click('#tour-own')
    assert.ok(await p.isVisible('#tour'))
    p.once('dialog',d=>d.accept())
    await p.click('#tour-own')
    assert.ok(await p.isDisabled('#check'))
    assert.ok(await p.isHidden('#tour'))
    await p.setInputFiles('#project-file',{name:'demo.json',mimeType:'application/json',buffer})
    await p.waitForSelector('#report:visible')
    assert.ok(await p.isHidden('#tour'))
    assert.equal(await p.innerText('#back'),'Exit sample')
    await p.click('#add-renders')
    assert.ok(await p.isDisabled('#render-files'))
    await p.keyboard.press('Escape')
    assert.ok((await shot.innerText()).includes(picked))
    p.once('dialog',d=>d.accept())
    await p.click('#back')
    await p.click('#sample')
    await p.click('#tour-close')
    assert.ok(await p.isHidden('#tour'))
    assert.equal(await shot.getAttribute('data-decision'),'choose_version')
    p.once('dialog',d=>d.accept())
    await p.click('#back')
    const list = text=>({name:'list.txt',mimeType:'text/plain',buffer:Buffer.from(text)})
    await p.setInputFiles('[data-source=plan] input',list('S20'))
    await p.setInputFiles('[data-source=outputs] input',list('S20_test.mp4'))
    await p.click('#check')
    await p.evaluate(async()=>{
      const navigate = hash=>new Promise(resolve=>{
        addEventListener('hashchange',()=>resolve(),{once:true})
        location.hash=hash
      })
      if (location.hash==='#sample') await navigate('report')
      await navigate('sample')
    })
    assert.ok(await p.isHidden('#tour'))
    assert.ok((await shot.innerText()).includes('S20_test.mp4'))
    assert.deepEqual(errors,[])
    console.log('Tour PASS',width,direct?'#sample':'Open sample',picked,'append, cancel, restore, exit, isolation')
  } finally {
    await context.close()
  }
}

;(async()=>{
  const browser = await chromium.launch({args:['--disable-background-networking']})
  try {
    await exercise(browser,1280,true,0)
    await exercise(browser,390,true,1)
    await exercise(browser,320,false,1)
  } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1})
