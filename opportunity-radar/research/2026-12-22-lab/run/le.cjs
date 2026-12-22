const {snap,full,out,data,fs,sleep}=require('./helper.cjs')
const {createServer}=require('./letz/server/index.js')
const {chromium}=require('playwright')
const token=require('crypto').randomBytes(24).toString('hex'),port=37583
const {server,app}=createServer({port,token})
;(async()=>{
await new Promise(resolve=>server.listen(port,'127.0.0.1',resolve))
const b=await chromium.launch({channel:'chrome',args:['--disable-background-networking']})
try{
 const p=await b.newPage({viewport:{width:1440,height:960}});p.setDefaultTimeout(5000)
 const url='http://127.0.0.1:'+port
 await p.route('**/*',r=>r.request().url().startsWith(url+'/')?r.continue():r.abort())
 await p.context().addCookies([{name:'kit',value:token,url}])
 const o={}
 for(const k of ['raw','mapped']){
   const root=fs.mkdtempSync(full('tmp/dawn-'))
   const proj=await app.createProject({root,name:'Dawn',prefix:'Dawn',folders:[full(k)]})
   await proj.setShotListText('Scene 1 - Dawn\n1.1-20')
   let x=proj.snapshot()
   console.log(k,x.clips.length,x.coverage.totals)
   o[k]={total:x.clips.length,tagged:x.clips.filter(c=>c.kind==='shot').length,coverage:x.coverage.totals}
   if(k==='mapped'){
    for(const c of x.clips){const m=data.find(f=>f.mapped===c.name)
     if(m&&m.decision!=='unseen')await proj.setMeta(c.key,{rating:m.decision==='approved'?'good':'void',print:m.decision==='approved'&&m.stage==='final'})
    }
    const now=proj.snapshot().coverage;console.log('adjusted',now.totals);o.adjusted={totals:now.totals,shots:now.scenes.flatMap(s=>s.shots.map(t=>({id:t.id,status:t.status,printed:t.printed,rated:t.rated,extra:t.extra,takes:t.takes.length})))}
    for(let t of ['missing','prints','continuity'])fs.writeFileSync(full('../results/letz-'+t+'.csv'),proj.report(t))
   }
   out('letz',o);await p.goto(url);await snap(p,'le-'+k,1800)
   console.log((await p.locator('button:visible').evaluateAll(b=>b.map(x=>(x.title||x.innerText).slice(0,32)))).slice(0,30))
   if(k==='mapped'){
    const picks={}
    for(const which of ['missing','toReview','reviewed','selected','all']){
      await p.locator('[data-filter="'+which+'"]').click()
      await sleep(130)
      picks[which]=await p.locator('article.shot-card').evaluateAll(ns=>ns.map(t=>t.dataset.shot))
      if(which==='reviewed')await snap(p,'le-reviewed')
    }
    const loaded=proj.snapshot()
    console.log('loaded',loaded.coverage.totals,picks)
    o.adjusted.totals=loaded.coverage.totals
    out('letz',o);out('letz-filters',picks)
    for(let t of ['missing','prints','continuity']){
      const res=await p.request.get(url+'/api/report/'+t+'.csv')
      if(res.ok())fs.writeFileSync(full('../results/letz-'+t+'.csv'),await res.body())
    }
    await p.locator('article[data-shot="7"]').click()
    await sleep(1250)
    await p.keyboard.press('c')
    await snap(p,'le-compare',1050)
    console.log('videos',await p.locator('video:visible').evaluateAll(v=>v.map(t=>[t.readyState,t.videoWidth,t.currentTime])))
    const sample=loaded.clips.find(c=>c.shot=='9')
    if(sample){
     await proj.setMeta(sample.key,{print:true})
     console.log('if print preview',proj.snapshot().coverage.scenes[0].shots.find(t=>t.id==='9').status)
     await proj.setMeta(sample.key,{print:false})
    }
   }
 }
}finally{await b.close();await app.closeProject();server.close()}
})().then(()=>process.exit(0)).catch(e=>{console.error(e.message.replaceAll(token,'-'),e.stack?.split('\n').slice(1,4));process.exit(1)})
