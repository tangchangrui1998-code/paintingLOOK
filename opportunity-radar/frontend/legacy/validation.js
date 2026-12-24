// The snapshot contains only daily channel counts. Interview notes never leave this browser.
const productUrl='https://reelpreflight.reelpreflight.workers.dev/'
const channelLabels={direct:'直接访问',reddit:'Reddit',discord:'Discord',github:'GitHub',forum:'论坛',x:'X',friend:'转介绍',youtube:'YouTube',unknown:'未归因',other:'其他'}
const validationFields=['visits','started','finished','pricing','signups','testers','yes_19','maybe','no','feedback']
function counts(rows){
 return Object.fromEntries(validationFields.map(key=>[key,rows.reduce((sum,row)=>sum+row[key],0)]))
}
function ratio(n,d){return d?(100*n/d).toFixed(1)+'%':'—'}
function copyButton(parent,label,value){
 const b=add(parent,'button',label,'v-copy')
 b.onclick=async()=>{
  try{await navigator.clipboard.writeText(value);b.textContent='已复制';setTimeout(()=>b.textContent=label,1800)}
  catch{prompt('请复制以下内容',value)}
 }
}
function interviews(){
 const key='radar.reelpreflight.interviews.v1'
 const copy=legacyBook(key,[],v=>Array.isArray(v)&&v.every(x=>x&&typeof x.note==='string'&&Number.isSafeInteger(x.id)))
 let notes=copy.value
 const area=panel('访谈记录','只记录近 30 天实际批量生成过视频的创作者。每人一条，以匿名编号记录，避免填写邮箱、客户名和文件路径。仅保存在当前浏览器。')
 const line=add(area,'div','','heading')
 const status=add(line,'strong',''),message=add(line,'small','')
 const rows=add(area,'div','','v-rows v-sub')
 const labels={qualified:'有效访谈',loss:'说出实际损失',trial:'愿提供去敏清单',accepted:'看过报告后接受 $19'}
 function summary(){
  const valid=notes.filter(n=>n.qualified)
  const [a,b,c,d]=[valid.length,...['loss','trial','accepted'].map(k=>valid.filter(n=>n[k]).length)]
  status.textContent='有效 '+a+'/5　损失 '+b+'/3　实测意愿 '+c+'/2　认可试价 '+d+'/1'
  message.textContent=a<5?'继续收集反馈':b>=3&&c>=2&&d>=1?'达到小版本评估门槛，尚需验证付款':'复核反例与替代方案'
 }
 function save(){
  summary()
  try{copy.save(notes)}catch{message.textContent='未保存。请先导出改动，再刷新核对其他窗口。'}
 }
 function entry(record,expanded){
  const card=add(rows,'details','')
  card.open=expanded
  const title=add(card,'summary','')
  const caption=()=>title.textContent='访谈 '+String(record.id).padStart(2,'0')+'　'+(record.note.slice(0,40)||'待补充')
  caption()
  const tags=add(card,'div','','v-tags')
  for(const [k,label] of Object.entries(labels)){
   const l=add(tags,'label',''),check=add(l,'input','')
   check.type='checkbox';check.checked=!!record[k];l.append(label)
   check.onchange=()=>{record[k]=check.checked;save()}
  }
  const note=add(card,'textarea','')
  note.placeholder='上次跑了多少条？怎么核对？哪里出错？损失多少时间？现有脚本解决了什么？'
  note.rows=3;note.value=record.note
  note.oninput=()=>{record.note=note.value;caption();save()}
  add(card,'button','删除这条记录','v-copy').onclick=()=>{
   if(record.note&&!confirm('删除本机这条访谈记录？'))return
   notes=notes.filter(n=>n!==record);card.remove();save()
  }
 }
 notes.forEach(n=>entry(n,false));summary()
 const buttons=add(area,'div','','v-tags')
 add(buttons,'button','＋ 新增访谈','action').onclick=()=>{
  const record={id:1+Math.max(0,...notes.map(n=>n.id)),note:''}
  notes.push(record);entry(record,true);save()
 }
 add(buttons,'button','导出匿名笔记','v-copy').onclick=()=>{
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(notes,null,2)],{type:'application/json'}))
  a.download='reelpreflight-interviews.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
 }
}
function discussions(){
 const area=panel('相关讨论 · '+data.cases.length+' 条','仅作研究线索。优先看近期案例，历史讨论用于理解流程。先了解用户已经解决的问题，不在旧帖或缺陷报告中投放广告。')
 area.classList.add('v-leads')
 const controls=add(area,'div','','filters')
 const priority=select(controls,'优先级',['优先阅读','全部讨论'],draw)
 const category=select(controls,'场景',['全部场景',...group(data.cases,'topic')],()=>{priority.selectedIndex=1;draw()})
 const total=add(controls,'small',''),rows=add(area,'div','')
 function draw(){
  rows.replaceChildren()
  const hits=data.cases.filter(n=>(priority.selectedIndex||n.focus)&&(!category.selectedIndex||category.value===n.topic))
  total.textContent=hits.length+' 条'
  for(let n of hits){
   const d=add(rows,'details',''),s=add(d,'summary','')
   add(s,'span',n.date+' · '+n.topic+' · '+(n.url.includes('reddit.com')?'Reddit':'GitHub'));s.append(n.note)
   add(d,'p',n.question)
   const t=add(d,'div','','v-tags');link(t,'查看原文',n.url);copyButton(t,'复制英文问题',n.question)
  }
  if(!hits.length)add(rows,'small','当前组合没有记录，请选全部讨论。')
 }
 draw()
 const known=new Set(data.cases.map(n=>n.url.replace(/\/$/,'')))
 const matches=data.leads.filter(n=>recent(n,7)&&!known.has(n.url.replace(/\/$/,''))&&
   /comfyui|wan2\.2|videohelpersuite/i.test(n.url+n.title+n.excerpt)&&
   /overnight|queue|filenam|missing (files?|output)|not sav|overwrite|batch|wrong resolution|output folder/i.test(n.title+' '+n.excerpt)).slice(0,15)
 const pending=add(area,'details','')
 add(pending,'summary','近 7 天自动匹配 · 待核实 '+matches.length+' 条（最多显示 15 条）')
 for(const n of matches)link(add(pending,'p',''),time(n.published).slice(0,10)+' · '+n.title,n.url)
}
function validation(){
 const top=panel('')
 top.classList.add('v-head');top.firstChild.remove()
 const head=add(top,'div','','heading'),title=add(head,'div','')
 add(title,'div','产品验证中心  /  COMFYUI','eyebrow')
 add(title,'h2','ReelPreflight')
 const controls=add(head,'div','','filters')
 const period=select(controls,'统计周期',['今天','近 7 天','近 14 天','近 30 天'],draw)
 period.selectedIndex=2
 const sync=add(controls,'button','↻ 同步数据','action')
 const metrics=add(top,'div','','v-track'),foot=add(top,'div','','heading')
 const stamp=add(foot,'small','')
 link(foot,'打开英文站',productUrl)
 const error=add(top,'div','')
 const channel=panel('渠道表现'),table=add(channel,'div','','v-table')
 const result=add(channel,'p',''),feedback=add(channel,'div','','v-sub')
 const links=add(channel,'div','','v-tags v-sub')
 add(links,'small','复制渠道链接')
 for(let tag of ['reddit','discord','x','github','forum','friend'])copyButton(links,channelLabels[tag],productUrl+'?utm_source='+tag)
 function draw(){
  metrics.replaceChildren();table.replaceChildren();feedback.replaceChildren();result.textContent=''
  const snapshot=data.validation
  if(!snapshot){stamp.textContent='尚无快照，请同步数据。';return}
  const date=time(snapshot.synced).slice(0,10)
  const days=[1,7,14,30][period.selectedIndex]
  const rows=snapshot.rows.filter(r=>Date.parse(date)-Date.parse(r.day)<days*86400000)
  const v=counts(rows)
  const today=counts(rows.filter(r=>r.day===date))
  for(const [label,n,note] of [
   ['访问会话',v.visits,'当日 '+today.visits+' 次'],['启动演示',v.started,'启动率 '+ratio(v.started,v.visits)],
   ['完成演示',v.finished,'完成 / 启动 '+ratio(v.finished,v.started)],['去重预约',v.signups,'预约 / 访问 '+ratio(v.signups,v.visits)],
   ['接受 $19 试价',v.yes_19,'愿实测 '+v.testers+' 人']]){
   const block=add(metrics,'div','')
   add(block,'small',label);add(block,'b',n);add(block,'small',note)
  }
  stamp.textContent='D1 快照 · 北京时间 '+time(snapshot.synced)+' · 按同步日回看'+(Date.now()-Date.parse(snapshot.synced)>86400000?' · 超过 24 小时未更新':'')
  const t=add(table,'table',''),tr=add(add(t,'thead',''),'tr','')
  for(const k of ['渠道','访问','启动','完成','看过价格区','预约','预约 / 访问','接受 $19'])add(tr,'th',k)
  const body=add(t,'tbody','')
  const rank=group(rows,'channel').map(k=>({k,...counts(rows.filter(r=>r.channel===k))})).sort((a,b)=>b.signups-a.signups||b.visits-a.visits)
  for(const r of rank){
   const line=add(body,'tr','')
   const values=[channelLabels[r.k],r.visits,r.started,r.finished,r.pricing,r.signups,ratio(r.signups,r.visits),r.yes_19]
   values.forEach((v,i)=>{add(line,'td',v).dataset.label=tr.children[i].textContent})
  }
  if(!rank.length)add(table,'p','该时段没有记录。')
  result.textContent='按标签页会话统计，可能包含自测。预约按保留的邮箱去重，未验证邮箱归属。两者独立计数，比值仅供参考。'
  add(feedback,'strong','预约反馈　愿意 '+v.yes_19+'　考虑 '+v.maybe+'　拒绝 '+v.no+'　未答 '+(v.signups-v.yes_19-v.maybe-v.no))
  add(feedback,'p','填写经历 '+v.feedback+' 份。此处只显示汇总。口头试价不计成交，也不计入下方访谈。')
  add(feedback,'small','首轮 14 天观察目标　100 次目标访问 · 20 次完成 · 5 条预约。直接流量需另核实来源。')
 }
 function apply(snapshot){
  if(snapshot&&(!data.validation||Date.parse(snapshot.synced)>=Date.parse(data.validation.synced))){
   data.validation=snapshot;draw()
  }
 }
 draw()
 if(data.mirror){
  sync.hidden=true
  error.textContent='仅展示汇总快照，访谈笔记保留在本机。'
 }else if(location.protocol==='file:'){
  sync.hidden=true;link(error,'打开本机服务同步数据','http://127.0.0.1:8769/#validation')
 }else{
  fetch('/validation').then(r=>r.json()).then(x=>apply(x.snapshot)).catch(()=>{})
  sync.onclick=async()=>{
   sync.disabled=true;sync.textContent='正在同步…';error.textContent=''
   try{
    const r=await fetch('/validation',{method:'POST',headers:{'X-Radar':'collect'}})
    const res=await r.json()
    if(!r.ok||!res.snapshot)throw Error(res.error||'同步失败，请重启本机服务。')
    apply(res.snapshot)
   }catch(e){error.textContent=e instanceof TypeError?'无法连接本机雷达，已保留快照。':e.message}
   finally{sync.disabled=false;sync.textContent='↻ 同步数据'}
  }
 }
 if(!data.mirror)interviews()
 discussions()
}
