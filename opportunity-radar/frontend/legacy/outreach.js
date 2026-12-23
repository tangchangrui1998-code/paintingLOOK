// No external calls. Progress lives only in this browser, keyed by canonical discussion URL.
function outreach(){
 const items=data.outreach, storage='radar.reelpreflight.outreach.v1'
 const stages=['待处理','准备交流','已回复','收到回应','已跳过']
 let saved={},active=null
 try{const v=JSON.parse(localStorage.getItem(storage)||'{}');if(v&&typeof v==='object'&&!Array.isArray(v))saved=v}catch{}
 const entry=x=>saved[x.url]||{}
 const stageOf=x=>stages.includes(entry(x).stage)?entry(x).stage:stages[0]
 const pending=x=>stages.indexOf(stageOf(x))<2
 const age=x=>(Date.parse(data.today)-Date.parse(x.date))/86400000
 const hero=add(box,'section','','ac-head')
 const top=add(hero,'div','','heading')
 const name=add(top,'div','')
 add(name,'div','REELPREFLIGHT   /   '+data.today,'eyebrow')
 add(name,'h2','获客中心')
 const label=add(top,'div','','ac-totals')
 const message=add(hero,'p','')
 const followup=add(hero,'a','打开讨论跟进 →')
 followup.href=location.protocol==='file:'?'../followup.html':'/followup.html'
 followup.style.cssText='display:inline-block;color:#a9f5d7;margin-top:8px;font-size:14px'
 const result=add(box,'section','','ac-results')
 const toolbar=add(box,'div','','filters ac-tools')
 const q=search(toolbar,'搜索讨论或场景',draw)
 const range=select(toolbar,'讨论时间',['近 7 天','今日收录','近 14 天','近 30 天'],draw)
 const source=select(toolbar,'讨论平台',['所有平台',...group(items,'channel')],draw)
 const intent=select(toolbar,'参与建议',['全部建议','可交流','先调研','待核实','仅研究'],draw)
 const priority=select(toolbar,'研究优先级',['全部优先级','高','中','低'],draw)
 const progress=select(toolbar,'跟进状态',['所有状态','待办',...stages],draw)
 const count=add(toolbar,'small','')
 let visible=[]
 const body=add(box,'div','','ac-body')
 const list=add(body,'div','','ac-list')
 const detail=add(body,'article','','ac-detail')
 const footer=add(box,'div','','ac-footer')
 const feedback=add(footer,'span','进度和草稿只保存在当前浏览器。请勿填写个人联系方式。')
 feedback.setAttribute('role','status')
 add(footer,'span','优先级按场景与时效判断，不能推断用户数或付费意愿。')
 function persist(x,values){
  saved[x.url]={...entry(x),...values}
  try{localStorage.setItem(storage,JSON.stringify(saved));feedback.textContent='已保存至本机浏览器 · 未向外发送';feedback.className=''}
  catch{feedback.textContent='浏览器无法保存，当前更改会在离开时丢失。';feedback.className='err'}
 }
 function summary(){
  const added=items.filter(x=>x.recorded===data.today).length
  const high=items.filter(x=>x.priority==='高'&&pending(x)).length
  label.replaceChildren()
  for(const [title,n] of [['今日收录',added],['高优先待办',high],['收到回应',items.filter(x=>stageOf(x)==='收到回应').length]]){
   const b=add(label,'button','')
   b.setAttribute('aria-label','只看'+title)
   b.title='按此条件筛选'
   b.onclick=()=>{
    q.value=''
    intent.selectedIndex=source.selectedIndex=priority.selectedIndex=progress.selectedIndex=0
    range.selectedIndex=title==='今日收录'?1:3
    if(title==='高优先待办'){priority.value='高';progress.value='待办'}
    if(title==='收到回应')progress.value='收到回应'
    active=null
    draw()
   }
   add(b,'b',n);add(b,'span',title)
  }
  message.textContent=high?'今天先看 '+high+' 条高优先讨论。读完原帖，确认问题仍在，再决定是否参与。':'暂无高优先待办。可以复查近期讨论或整理已有回应。'
 }
 function metrics(){
  result.replaceChildren()
  const yesterday=new Date(Date.parse(data.today)-86400000).toISOString().slice(0,10)
  const head=add(result,'div','','heading')
  add(head,'h3','昨日推广 · '+yesterday.slice(5).replace('-','/'))
  const go=add(head,'button','查看产品验证 →','ac-text')
  go.onclick=()=>show('validation')
  const snapshot=data.validation
  if(!snapshot || time(snapshot.synced).slice(0,10)<data.today){
   add(result,'p','尚无覆盖昨日全天的汇总。请在产品验证中同步数据。')
   return
  }
  const rows=snapshot.rows.filter(r=>r.day===yesterday)
  const tagged=rows.filter(r=>['reddit','discord','x','forum','youtube','github','friend'].includes(r.channel))
  const tracked=counts(tagged),other=counts(rows.filter(r=>!tagged.includes(r)))
  const band=add(result,'div','','ac-band')
  for(const [text,num] of [['渠道访问',tracked.visits],['完成演示',tracked.finished],['预约',tracked.signups],['接受 $19 试价',tracked.yes_19]]){
   const part=add(band,'div','')
   add(part,'span',text);add(part,'b',num)
  }
  const summary=add(band,'div','','ac-muted')
  add(summary,'span','直接及未归因 · '+other.visits+' 访问 / '+other.signups+' 预约')
  add(summary,'small','不计入推广，可能含自测 · 更新于 '+time(snapshot.synced).slice(5))
  if(tagged.length){
   const channels=add(result,'details','','ac-channels')
   add(channels,'summary','查看渠道明细')
   for(const ch of group(tagged,'channel')){
    const r=counts(tagged.filter(x=>x.channel===ch))
    add(channels,'p',channelLabels[ch]+' · '+r.visits+' 访问 / '+r.finished+' 完成演示 / '+r.signups+' 预约 / '+r.yes_19+' 接受试价')
   }
  }
 }
 function editor(x,container,initial,key,caption){
  const draft=add(container,'textarea','')
  draft.setAttribute('aria-label',caption)
  draft.value=typeof entry(x)[key]==='string'?entry(x)[key]:initial
  draft.rows=4;draft.maxLength=2000
  const actions=add(container,'div','','ac-actions')
  const copy=add(actions,'button','复制英文草稿','action')
  const reset=add(actions,'button','恢复原稿','ac-text')
  const hint=add(actions,'small','')
  hint.setAttribute('role','status')
  function edit(){persist(x,{[key]:draft.value});hint.textContent='';copy.disabled=!draft.value.trim()}
  draft.oninput=edit
  copy.disabled=!draft.value.trim()
  reset.onclick=()=>{draft.value=initial;edit()}
  copy.onclick=async()=>{
   const value=draft.value.trim()
   if(!value)return
   try{await navigator.clipboard.writeText(value);hint.textContent='已复制 · 未发送'}
   catch{draft.focus();draft.select();hint.textContent='已选中，请手动复制'}
  }
 }
 function selectItem(x){
  active=x.url
  for(const b of list.children)b.setAttribute('aria-pressed',b.dataset.url===active)
  detail.hidden=false
  detail.replaceChildren()
  const position=visible.indexOf(x)
  const pager=add(detail,'div','','ac-pager')
  const back=add(pager,'button','← 上一条','ac-text')
  add(pager,'small',(position+1)+' / '+visible.length)
  const next=add(pager,'button','下一条 →','ac-text')
  back.disabled=position<=0
  next.disabled=position===visible.length-1
  function shift(i){
   selectItem(visible[i])
   list.children[i].scrollIntoView({block:'nearest',inline:'start'})
   detail.scrollIntoView({block:'start'})
  }
  back.onclick=()=>shift(position-1)
  next.onclick=()=>shift(position+1)
  const head=add(detail,'div','','heading')
  add(head,'h2',x.topic)
  link(head,'阅读原帖',x.url)
  add(detail,'small',x.community+' · 原帖 '+x.date+(x.recorded?' · 收录 '+x.recorded:'')+' · '+(x.curated?'已整理':'关键词候选'))
  add(detail,'p',x.note,'ac-note')
  const advice=add(detail,'div','','ac-why')
  for(const [title,text] of [['推荐理由',x.reason],['交流切入点',x.angle],[x.action,x.advice]]){
   const line=add(advice,'div','')
   add(line,'strong',title);add(line,'span',text)
  }
  const row=add(detail,'div','','heading ac-draft-head')
  const research=x.action==='仅研究'
  add(row,'h3',research?'英文访谈问题':'英文回复草稿')
  const stage=select(row,'当前跟进状态',stages,()=>{
   persist(x,{stage:stage.value})
   draw()
  })
  stage.value=stageOf(x)
  const openings={
   '批量生成':"One thing I’d try is numbering the prompts and using the same numbers in the output filenames. I’m researching how creators check batches like this.",
   '废片与版本':"Your point about keeping track of rejected takes caught my eye. I’m researching how people manage multiple versions of a shot.",
   '预览验收':"Reviewing a low-res pass first makes sense. I’m researching how people track shots between that pass and the final render."
  }
  const lead=research?'':((x.curated&&openings[x.topic])||"I’m researching how creators check their video batches.")+' '
  editor(x,detail,lead+x.question,'draft','英文草稿')
  if(x.action==='可交流'){
   const more=add(detail,'details','','ac-invite')
   add(more,'summary','对方主动询问工具时 · 备选回复')
   add(more,'p','先核对社区规则。链接带渠道标记，不能归因到某位用户。')
   const tag={'Reddit':'reddit','Hacker News':'forum'}[x.channel]
   const reply="I’m building ReelPreflight to check a shot list against rendered files. Here’s a demo with sample filenames, no upload required. The desktop checker isn’t available yet. Would this catch the gaps in your workflow?\n"+productUrl+'?utm_source='+tag
   editor(x,more,reply,'invite','工具介绍草稿')
  }
  const follow=add(detail,'details','','ac-follow')
  follow.open=stage.value==='收到回应'||stage.value==='已回复'
  add(follow,'summary','跟进备注 · 仅本机')
  const notes=add(follow,'textarea','')
  notes.setAttribute('aria-label','跟进备注')
  notes.rows=2;notes.maxLength=1000;notes.placeholder='记下原有做法、耗时或反证，不记录姓名和邮箱。'
  notes.value=typeof entry(x).notes==='string'?entry(x).notes:''
  notes.oninput=()=>persist(x,{notes:notes.value})
 }
 function draw(){
  summary()
  const term=q.value.trim().toLowerCase()
  const hits=items.filter(x=>
   (range.selectedIndex===1?x.recorded===data.today:age(x)<[7,0,14,30][range.selectedIndex])&&
   (!source.selectedIndex||x.channel===source.value)&&
   (!intent.selectedIndex||x.action===intent.value)&&
   (!priority.selectedIndex||x.priority===priority.value)&&
   (!progress.selectedIndex||(progress.selectedIndex===1?pending(x):stageOf(x)===progress.value))&&
   [x.note,x.community,x.topic,x.action,x.reason,x.question].join(' ').toLowerCase().includes(term))
  visible=hits
  count.textContent=hits.length+' 条讨论'
  list.replaceChildren()
  for(const x of hits){
   const b=add(list,'button','','ac-item')
   b.dataset.url=x.url
   const line=add(b,'div','','heading')
   add(line,'span',x.community+' · '+x.date.slice(5))
   add(line,'span',x.priority+'优先',x.priority==='高'?'badge good':'badge skip')
   add(b,'strong',x.topic)
   add(b,'div',x.note,'ac-excerpt')
   const marks=add(b,'div','','ac-marks')
   add(marks,'span',x.action)
   add(marks,'span',stageOf(x))
   if(x.recorded===data.today)add(marks,'span','今日收录','ac-new')
   b.onclick=()=>{selectItem(x);if(window.innerWidth<=760)detail.scrollIntoView({block:'start'})}
  }
  body.classList.toggle('ac-empty',!hits.length)
  if(!hits.length){
   detail.hidden=true
   detail.replaceChildren()
   const empty=add(list,'div','','panel')
   add(empty,'h3','当前条件下没有讨论')
   add(empty,'p','可以放宽到最近 30 天，或等待下一次收录。')
   const clear=add(empty,'button','查看近 30 天全部讨论','ac-text')
   clear.onclick=()=>{q.value='';range.selectedIndex=3;source.selectedIndex=intent.selectedIndex=priority.selectedIndex=progress.selectedIndex=0;draw()}
   return
  }
  selectItem(hits.find(x=>x.url===active)||hits.find(pending)||hits[0])
  const selected=list.querySelector('[aria-pressed=true]')
  if(window.innerWidth<=760)list.scrollLeft=selected.offsetLeft-list.firstChild.offsetLeft
  else list.scrollTop=selected.offsetTop-list.firstChild.offsetTop
 }
 metrics()
 draw()
 if(location.protocol==='http:'&&location.hostname==='127.0.0.1'){
  fetch('/validation').then(r=>r.json()).then(({snapshot})=>{
   if(snapshot&&(!data.validation||Date.parse(snapshot.synced)>=Date.parse(data.validation.synced))){
    data.validation=snapshot;metrics()
   }
  }).catch(()=>{})
 }
}
