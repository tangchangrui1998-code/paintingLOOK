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
