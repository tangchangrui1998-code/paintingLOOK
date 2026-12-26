const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const root=path.resolve(__dirname,'../../../output/umbra')
const base='http://127.0.0.1:8795/'
;(async()=>{
 const browser=await chromium.launch()
 try {
 const results={widths:[],muted:true}
 const api=await browser.newContext()
 for(const [range,status,bytes] of [['bytes=0-127',206,128],['bytes=-384',206,384],['bytes=100000000-100000001',416,0]]){
   const result=await api.request.get(base+'UMBRA.mp4',{headers:{Range:range}})
   assert.equal(result.status(),status)
   assert.equal((await result.body()).length,bytes)
 }
 assert.equal((await api.request.get(base+'work/sha256.json')).status(),404)
 await api.close()
 for (const width of [1440,390,320]){
   const context=await browser.newContext({viewport:{width,height:width>800?960:845},hasTouch:width<800})
   const p=await context.newPage(),errors=[]
   p.setDefaultTimeout(7500)
   p.on('pageerror',e=>errors.push(String(e)))
   p.on('request',req=>{if(!req.url().startsWith(base))errors.push(req.url())})
   await p.goto(base)
   await p.evaluate(()=>{document.querySelector('video').muted=true})
   const info=await p.locator('video').evaluate(v=>[v.readyState,v.error?.message])
   if(info[1])throw Error(info[1])
   await p.waitForFunction(()=>document.querySelector('video').readyState>=1)
   const display=await p.evaluate(()=>{const v=document.querySelector('video');return [v.duration,v.videoWidth,v.videoHeight]})
   assert.deepEqual(display,[20,1920,1080])
   const fit=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
   await fit()
   await p.screenshot({path:path.join(root,'reports','playback-'+width+'.png'),fullPage:true})
   const activate=locator=>width<800?locator.tap():locator.click()
   for(const i of [1,2]){
     await activate(p.locator('.switches button').nth(i))
     await p.waitForFunction(i=>{const v=document.getElementById('screen')
       return v.currentSrc.endsWith(i===1?'_A.mp4':'_B.mp4')&&v.duration===4&&v.currentTime>.09&&!v.paused},i)
     await fit()
   }
   for(const t of [16,4,12,0,8]){
     await activate(p.locator('[data-time="'+t+'"]'))
     await p.waitForFunction(t=>{const v=document.getElementById('screen')
       return v.duration===20&&v.currentTime>t+.08&&v.currentTime<t+2&&v.readyState>=2&&!v.paused},t)
     assert.equal(await p.locator('.jump.on').getAttribute('data-time'),String(t))
   }
   await p.evaluate(()=>document.querySelector('video').pause())
   await activate(p.locator('summary'))
   await p.waitForFunction(()=>document.querySelector('details img').naturalWidth>0)
   await fit()
   for(const url of await p.locator('a').evaluateAll(nodes=>nodes.map(a=>a.href))){
     assert.equal((await context.request.head(url)).status(),200,url)
   }
   if(width===1440) {
     // A fresh element keeps earlier seek statistics out of the linear pass.
     await p.reload()
     await p.evaluate(()=>{const v=document.getElementById('screen');v.muted=true;return v.play()})
     await p.waitForFunction(()=>document.getElementById('screen').ended,null,{timeout:35000})
     const played=await p.evaluate(()=>{
       const v=document.querySelector('video')
       const {totalVideoFrames,droppedVideoFrames}=v.getVideoPlaybackQuality()
       return {totalVideoFrames,droppedVideoFrames,seconds:v.currentTime,rate:v.playbackRate}
     })
     assert.equal(played.seconds,20)
     assert.equal(played.totalVideoFrames,480)
     console.log('Full browser playback',played)
     results.played=played
   }
   assert.deepEqual(errors,[])
   console.log('PASS',width,'MP4 + A/B + seek + all linked files')
   results.widths.push(width)
   await context.close()
 }
 fs.writeFileSync(path.join(root,'reports','playback.json'),JSON.stringify(results,null,2))
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})

