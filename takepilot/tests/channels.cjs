// BASE_URL selects the frontend only. The browser stays offline. Only an
// independent GET client can read assets, never analytics or signup payloads.
const {chromium,request}=require('playwright')
const assert=require('node:assert/strict')
const path=require('node:path')
const fs=require('node:fs')
const {connect}=require('../app/sqlite.js')
const worker=require('../app/worker.js').default
process.chdir(path.resolve(__dirname,'..'))
const report=fs.readFileSync('report.sql','utf8')
const site=new URL(process.env.BASE_URL||'http://127.0.0.1:8793')
const publicSite=site.origin==='https://reelpreflight.reelpreflight.workers.dev'
assert.ok(publicSite||(site.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(site.hostname)))
assert.ok(!site.username&&!site.password)
const eventNames=['view','demo_start','demo_complete','pricing']
const assets=new Map()
async function readAsset(client,key){
  // Strip all simulated GET queries and referrers. No route.continue or route.fetch.
  assert.match(key,/^\/(?:api\/config|[a-zA-Z0-9_.\/-]+\.(?:js|css|svg|jpg|webp|png|woff2))?$/)
  if(!assets.has(key)){
    assets.set(key,client.get(site.origin+key,{maxRedirects:0}).then(async response=>{
      assert.equal(response.status(),200,'GET '+key)
      if(key==='/api/config'){
        const {mode}=await response.json()
        assert.ok(publicSite?mode==='live':['local','live'].includes(mode),'Check the signup configuration')
      }
      return response
    }))
  }
  return assets.get(key)
}

async function exercise(browser,client,{tag,referrer,channel,privacy,funnel=false}){
  const context=await browser.newContext({offline:true,serviceWorkers:'block',reducedMotion:'reduce'})
  const DB=connect(':memory:')
  const errors=[],events=[],signups=[]
  try{
    await context.addInitScript(setting=>{
      Object.defineProperty(navigator,'doNotTrack',{get:()=>setting==='dnt'?'1':'0'})
      Object.defineProperty(navigator,'globalPrivacyControl',{get:()=>setting==='gpc'})
    },privacy)
    await context.route('**/*',async route=>{
      try{
        const req=route.request(),url=new URL(req.url())
        assert.equal(url.origin,site.origin)
        if(req.method()==='GET'){
          const response=await readAsset(client,url.pathname)
          await route.fulfill({response})
          return
        }
        assert.equal(req.method(),'POST')
        assert.equal(url.search,'')
        assert.match(url.pathname,/^\/api\/(event|signup)$/)
        const data=req.postDataJSON()
        if(url.pathname==='/api/event'){
          assert.deepEqual(Object.keys(data).sort(),['channel','consent','event','session'])
          assert.equal(data.consent,true)
          assert.ok(eventNames.includes(data.event))
          assert.equal(privacy,undefined,'Unexpected tracking under privacy signal')
          events.push(data)
        }else{
          assert.deepEqual(Object.keys(data).sort(),
            ['channel','consent','email','intent','problem','size','token','trial','website'])
          assert.equal(data.email,'qa-channel@example.invalid')
          signups.push(data)
        }
        // Exercise the local Worker and SQL on a database unique to this scenario.
        const response=await worker.fetch(new Request(req.url(),{
          method:'POST',headers:req.headers(),body:req.postDataBuffer()
        }),{DB,LOCAL:true})
        assert.equal(response.status,200,'Local Worker rejected '+url.pathname)
        await route.fulfill({status:response.status,json:await response.json()})
      }catch(e){
        errors.push(e)
        await route.abort().catch(()=>{})
      }
    })
    const p=await context.newPage()
    p.setDefaultTimeout(7000)
    p.on('pageerror',e=>errors.push(e))
    const checkErrors=()=>{if(errors.length)throw errors[0]}
    const home=async(page,source,referer)=>{
      const query=source?'?utm_source='+encodeURIComponent(source)+'&utm_campaign=fixture-only':''
      await page.goto(site.origin+'/'+query,{referer,waitUntil:'load'})
      await page.waitForFunction(()=>document.querySelectorAll('.tile').length===5)
      if (!privacy && !(await page.isChecked('#metrics'))) {
        await page.click('footer [data-privacy]')
        await page.check('#metrics')
        await page.click('#privacy .exit')
      }
      checkErrors()
      return page.evaluate(()=>({source:sessionStorage.rpSource,id:sessionStorage.rpSession}))
    }
    const first=await home(p,tag,referrer)
    if(privacy){
      assert.equal(first.source,undefined)
      assert.equal(first.id,undefined)
    }else{
      assert.equal(first.source,channel,referrer||tag||'direct')
      assert.match(first.id,/^[0-9a-f-]{36}$/)
    }
    if(funnel){
      const next=tag==='reddit'?'github':'reddit'
      // Revisiting with a different tag in this tab retains the first channel.
      assert.deepEqual(await home(p,next),first)
      await p.click('#legacy summary')
      for(let i=0;i<4;i++)await p.click('#advance')
      await p.locator('#invite:visible').waitFor()
      await p.click('#reset')
      await p.click('#advance')
      await p.locator('#pricing').scrollIntoViewIfNeeded()
      await p.waitForFunction(()=>document.getElementById('pricing').getBoundingClientRect().top<innerHeight)
      for(let i=0;i<2;i++){
        await p.click('.navbtn')
        await p.fill('[name=email]','qa-channel@example.invalid')
        await p.check('[name=consent]')
        await p.click('#questions summary')
        await p.selectOption('[name=intent]','Yes')
        await p.check('[name=trial]')
        await p.click('#signup [type=submit]')
        await p.waitForSelector('#joined:visible')
        await p.click('#done')
        if(i===0)await home(p,next)
      }
      assert.deepEqual(signups.map(d=>d.channel),[channel,channel])
    }
    await p.waitForLoadState('networkidle')
    checkErrors()
    assert.ok(events.every(e=>e.channel===channel&&e.session===first.id))
    const distinct=[...new Set(events.map(e=>e.event))].sort()
    assert.deepEqual(distinct,privacy?[]:funnel?[...eventNames].sort():['view'])
    const rows=()=>DB.sqlite.prepare(report).all().map(r=>({...r}))
    const n=Number(!privacy&&funnel),s=Number(funnel)
    assert.deepEqual(rows(),[{channel,visits:Number(!privacy),started:n,finished:n,pricing:n,
      signups:s,testers:s,yes_19:s,orphan_sessions:0}])
    if(funnel&&!privacy){
      assert.ok(events.filter(e=>e.event==='view').length>1)
      assert.ok(events.filter(e=>e.event==='demo_start').length>1)
      const tab=await context.newPage()
      const fresh=await home(tab,tag)
      assert.equal(fresh.source,tag)
      assert.notEqual(fresh.id,first.id)
      await tab.waitForLoadState('networkidle')
      checkErrors()
      assert.deepEqual(rows(),[{channel,visits:2,started:1,finished:1,pricing:1,
        signups:1,testers:1,yes_19:1,orphan_sessions:0}])
    }
  }catch(e){
    throw errors[0]||e
  }finally{
    await context.close()
    DB.sqlite.close()
  }
}

;(async()=>{
  const browser=await chromium.launch({args:['--disable-background-networking']})
  const client=await request.newContext()
  try{
    for(const [key,referrer] of [['github','https://www.reddit.com/'],['reddit','https://github.com/']]){
      await exercise(browser,client,{tag:key,channel:key,referrer,funnel:true})
      console.log('PASS',key,'UTM priority, first touch, demo, unique events, repeat signup, fresh tab')
    }
    for(const privacy of ['dnt','gpc']){
      await exercise(browser,client,{tag:'github',channel:'unknown',privacy,funnel:true})
      console.log('PASS',privacy,'zero events and unknown signup')
    }
    await exercise(browser,client,{channel:'direct'})
    await exercise(browser,client,{channel:'other',tag:'unsupported',referrer:'https://github.com/'})
    await exercise(browser,client,{channel:'other',tag:'GITHUB'})
    await exercise(browser,client,{channel:'friend',tag:'friend'})
    const sources={
      github:['github.com','www.github.com','GITHUB.COM.'],reddit:['reddit.com','old.reddit.com','redd.it'],
      discord:['discord.gg','discord.com'],youtube:['youtube.com','youtu.be'],
      x:['x.com','twitter.com','t.co'],forum:['forum.comfy.org'],
      other:['github.example','notgithub.com','reddit.com.example','forum.comfy.org.example']
    }
    for(const [channel,hosts] of Object.entries(sources)){
      for(const host of hosts)await exercise(browser,client,{channel,referrer:'https://'+host+'/'})
    }
    console.log('PASS direct, unsupported UTM, host mapping and lookalikes')
    console.log('GET-only frontend',site.origin,'· writes simulated with local Worker and in-memory SQLite')
  }finally{
    await client.dispose()
    await browser.close()
  }
})().catch(error=>{console.error(error);process.exitCode=1})
