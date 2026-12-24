const box=$('market')
const hub=typeof setupRadar==='function' && !data.mirror ? setupRadar() : null
const tabs=Array.from(document.querySelectorAll('.tabs button'))
function panel(title,note){
 let p=add(box,'div','','panel');add(p,'h2',title);if(note)add(p,'p',note);return p
}
function select(el,label,options,callback){
 const s=add(el,'select','');s.setAttribute('aria-label',label)
 for(let v of options)add(s,'option',v)
 s.onchange=callback;return s
}
function search(el,hint,callback){
 const q=add(el,'input','');q.placeholder=hint;q.setAttribute('aria-label',hint);q.oninput=callback;return q
}
function group(all,field){return [...new Set(all.map(x=>x[field]))].sort()}
function within(n,days){return Date.parse(data.today)-Date.parse(n.date)<days*86400000}
function evidence(section,n){
 let e=add(section,'details',''),s=add(e,'summary','')
 add(s,'span',[n.date,n.source,n.topic,n.pay].join('  ·  '));s.append(n.note)
 const original=byUrl.get(n.url)
 if(original?.state)add(e,'small','采集时状态 · '+(original.state==='closed'?'已关闭，需复查是否解决':'开放'))
 if(original)add(e,'p',original.title+' — '+original.excerpt)
 link(e,'查看原文',n.url)
 hub?.save(e,n.topic,n.url,n.note)
}
const byUrl=new Map(data.leads.map(l=>[l.url,l]))
function needs(topic='',pay=''){
 const bar=add(box,'div','','filters')
 const term=search(bar,'查找需求或原文标题',apply)
 const t=select(bar,'问题分类',['全部问题',...group(data.needs,'topic')],apply)
 const p=select(bar,'费用信号',['全部费用信号','愿考虑付费','已有支出','未核实付费'],apply)
 const ch=select(bar,'社区',['全部来源',...group(data.needs,'source')],apply)
 const days=select(bar,'回看天数',['全部历史','90 天','30 天','7 天'],apply)
 const result=add(bar,'small',''),rows=add(box,'div','')
 if(topic)t.value=topic;if(pay)p.value=pay
 function apply(){
  rows.replaceChildren()
  const hits=data.needs.filter(n=>(!t.selectedIndex||t.value===n.topic)&&(!p.selectedIndex||p.value===n.pay)&&
   (!ch.selectedIndex||ch.value===n.source)&&(!days.selectedIndex||within(n,parseInt(days.value)))&&
   (n.note+n.topic+(byUrl.get(n.url)?.title||'')).toLowerCase().includes(term.value.trim().toLowerCase()))
  result.textContent=hits.length+' 条';hits.forEach(n=>evidence(rows,n))
  if(!hits.length)add(rows,'div','没有匹配的需求。','panel')
 }
 apply()
}
function bars(el,all,key){
 const chart=add(el,'div','','chart'),map=new Map()
 for(let n of all)map.set(n[key],(map.get(n[key])||0)+1)
 const max=Math.max(...map.values(),1)
 for(let [v,count] of [...map].sort((a,b)=>b[1]-a[1])){
  const b=add(chart,'button','','bar');add(b,'span',v);add(add(b,'i',''),'em','').style.width=count/max*100+'%'
  add(b,'strong',count);b.onclick=()=>show('needs',key==='topic'?v:'',key==='pay'?v:'')
 }
 if(!all.length)add(chart,'small','暂无记录')
}
function rank(){
 const a=panel('高频问题','近 90 天收录的原帖或评论，每条归一个主要问题。按记录计数，不能推断用户规模。点击条形查看该类历史。')
 const rows=data.needs.filter(n=>within(n,90))
 bars(a,rows,'topic')
 const b=panel('付费意愿','愿考虑付费含对平台订阅的条件性意愿，不代表已下单。为模型、算力或竞品付过费只计已有支出。')
 bars(b,rows,'pay')
 for(let n of rows.filter(n=>n.pay!=='未核实付费'))evidence(b,n)
}
function products(){
 let header=panel('竞品追踪','记录价格、功能及可追溯的用户反馈。首轮为基线，后续按核查日期对比。空白反馈表示尚未收集。')
 let history=add(header,'details','');add(history,'summary','快照变化 · '+data.changes.length)
 for(let c of data.changes){let line=add(history,'p',c.date+' · '+c.name+' · '+c.field+'　'+c.old+' → '+c.new+'　');link(line,'核查',c.url)}
 let bar=add(box,'div','','filters'),q=search(bar,'搜索产品或功能',draw)
 let g=select(bar,'竞品类别',['全部类别',...group(data.products,'group')],draw)
 let feedback=select(bar,'反馈筛选',['全部产品','有用户反馈'],draw)
 let count=add(bar,'small',''),grid=add(box,'div','','grid')
 function draw(){
  grid.replaceChildren()
  for(let p of data.products){
   if(g.selectedIndex&&p.group!==g.value||feedback.selectedIndex&&!p.review||!(p.name+p.feature+p.alternative).toLowerCase().includes(q.value.trim().toLowerCase()))continue
   const card=add(grid,'article',''),h=add(card,'div','','heading')
   add(h,'h2',p.name);add(h,'span',p.group,'badge');add(card,'p',p.feature)
   fields(card,[['报价',p.price],['替代方案',p.alternative],['用户反馈',p.complaint||'尚未收集']])
   const links=add(card,'div','','links');link(links,p.recorded+' · 产品来源',p.url);if(p.review)link(links,'反馈原文',p.review)
  }
  count.textContent=grid.childElementCount+' 款'
 }
 draw()
}
function fields(el,pairs){let dl=add(el,'dl','');for(let [k,v] of pairs){add(dl,'dt',k);add(dl,'dd',v)}}
function ideas(){
 const head=panel('产品机会库',data.mirror?'此处展示日报记录的阶段。本机浏览器里的笔记和手动标记未上传。':'阶段与笔记保存在当前浏览器。更换设备或路径前请导出。验证实验中的数字是预设门槛。')
 const stages=['待调查','值得验证','准备开发','已放弃'],key='radar.v1.ideas'
 const copy=data.mirror?null:legacyBook(key,{},v=>v&&typeof v==='object'&&!Array.isArray(v)&&
  Object.values(v).every(x=>x&&typeof x.note==='string'&&typeof x.stage==='string'))
 let state=copy?.value||{}
 const toolbar=add(head,'div','','filters'),stage=select(toolbar,'阶段',['全部阶段',...stages],draw)
 const save=add(toolbar,'button','导出进度','action'),load=add(toolbar,'button','导入进度','action'),msg=add(toolbar,'small','')
 const file=add(toolbar,'input','');file.type='file';file.accept='.json';file.hidden=true
 if(data.mirror){save.remove();load.remove();file.remove()}
 function persist(){
  try{copy.save(state);msg.textContent='已保存至旧版浏览器副本'}catch{msg.textContent='未保存。请先导出改动，再刷新核对其他窗口。'}
 }
 save.onclick=()=>{let a=document.createElement('a');a.download='radar-notes.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(state,null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
 load.onclick=()=>file.click()
 file.onchange=async()=>{try{
  let saved=JSON.parse(await file.files[0].text()),valid={}
  for(let i of data.ideas){let s=saved[i.name];if(s&&stages.includes(s.stage)&&typeof s.note==='string')valid[i.name]=s}
  if(!Object.keys(valid).length)throw Error()
  if(confirm('导入将覆盖同名机会的本地进度，继续吗？')){Object.assign(state,valid);persist();draw()}
 }catch{msg.textContent='未找到有效进度'}finally{file.value=''}}
 const grid=add(box,'div','','grid')
 function draw(){
  grid.replaceChildren()
  for(let i of data.ideas){
   let entry=state[i.name]??={stage:i.stage,note:''}
   if(stage.selectedIndex&&stage.value!==entry.stage)continue
   let card=add(grid,'article',''),h=add(card,'div','','heading')
   add(h,'h2',i.name)
   let s=select(h,i.name+' 阶段',stages,()=>{entry.stage=s.value;persist();if(stage.selectedIndex)draw()});s.value=entry.stage
   if(data.mirror){s.remove();add(h,'span',entry.stage,'badge')}
   add(card,'p',i.target)
   fields(card,[['验证方法',i.test],['反证',i.risk],['停止条件',i.stop]])
   const note=add(card,'textarea','');note.placeholder='记录访谈、报价与实验结果…';note.value=entry.note;note.oninput=()=>{entry.note=note.value;persist()}
   if(data.mirror)note.remove()
   let links=add(card,'div','','links');(i.links||[]).forEach((url,j)=>link(links,'依据 '+(j+1),url))
   if(data.needs.some(n=>n.topic===i.topic))add(links,'button','查看相关需求','action').onclick=()=>show('needs',i.topic)
   hub?.save(links,i.name,i.links?.[0],i.test)
  }
  if(!grid.childElementCount)add(grid,'div','此阶段暂无产品。','panel')
 }
 draw()
}
function weekly(){
 const items=data.needs.filter(n=>within(n,7)),before=data.needs.filter(n=>within(n,14)&&!within(n,7))
 let top=panel('近 7 天 · '+items.length+' 条','此前 7 天收录 '+before.length+' 条。按原帖日期计算，采样量变化也会影响结果。')
 bars(top,items,'topic')
 for(let [d,body] of data.weekly)add(panel(d+' 周分析'),'div',body,'weekly')
 for(let n of items)evidence(box,n)
}
function show(tab,topic='',pay=''){
 document.body.classList.toggle("validation-active",tab==="validation")
 if(!tabs.some(b=>b.id===tab))tab='brief'
 document.body.classList.toggle('outreach-active',tab==='outreach')
 $('findings').hidden=tab!=='brief';$('dates').hidden=tab!=='brief';$('library').hidden=tab!=='raw'
 for(let b of tabs)b.setAttribute('aria-selected',b.id===tab)
 hub?.navigate(tab)
 box.hidden=['brief','raw'].includes(tab);box.replaceChildren()
 if(tab==='raw')filter()
 else if(hub?.views[tab])hub.views[tab]()
 else if(tab==='outreach')outreach()
 else if(!box.hidden)({needs,rank,products,ideas,weekly,validation})[tab](topic,pay)
 if(location.hash!=='#'+tab)history.replaceState(null,'','#'+tab)
}
tabs.forEach(b=>b.onclick=()=>show(b.id))
window.onhashchange=()=>show(location.hash.slice(1))
report();show(location.hash.slice(1))

function statusMessage(s){
 const el=$('banner');el.textContent=s;el.hidden=false
}
try{
 const note=sessionStorage.getItem('radar.lastPull')
 if(note){statusMessage(note);sessionStorage.removeItem('radar.lastPull')}
}catch{}
if(data.mirror){
 $('pull').textContent='↻ 刷新页面'
 $('pull').onclick=()=>location.reload()
 statusMessage('只读快照 · 北京时间 '+data.generated+' 生成。数据由 Mac 更新，刷新页面可查看已上传的最新版本。')
}else $('pull').onclick=async()=>{
 if(location.protocol==='file:'){
  statusMessage('当前是离线快照。请双击项目中的「打开雷达.command」启动本机服务，然后在在线版拉取。')
  const a=add($('banner'),'a',' 打开本机看板');a.href='http://127.0.0.1:8769/';return
 }
 const b=$('pull');b.disabled=true;b.textContent='采集中…'
 statusMessage('正在查询 GitHub、Hacker News 和 Product Hunt。通常需要几秒至一分钟，研判由定时任务更新。')
 try{
  const r=await fetch('/refresh',{method:'POST',headers:{'X-Radar':'collect'}}),res=await r.json()
  if(!r.ok)throw Error(res.error||'刷新被拒绝')
  const d=res.discovery
  const s='本次新增 '+res.added+' 条原始记录。'+(res.failed.length?'未成功的来源为 '+res.failed.join('、')+'，已保留旧数据。':'原始记录已更新。')+
   (d?'开源观察更新 '+d.sampled+' 个仓库，抽样 '+d.checked+' 个。'+(d.problems.length?'部分失败，请查看开源发现。':''):'')+' 需求研判仍由每日任务核实。'
  try{sessionStorage.setItem('radar.lastPull',s)}catch{}
  statusMessage(s)
  if(!['#outreach','#repos','#signals','#trends'].includes(location.hash)&&!hub?.researchTabs.includes(location.hash.slice(1)))history.replaceState(null,'','#raw')
  location.reload()
 }catch(e){statusMessage(e instanceof TypeError?'连接中断，请重新启动「打开雷达.command」。':e.message);b.disabled=false;b.textContent='↻ 重新拉取'}
}
