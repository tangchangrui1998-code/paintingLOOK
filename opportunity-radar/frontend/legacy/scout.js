// Local research views. Existing anchors and browser notebook keys remain valid.
function reviewEntry(){
 const file=location.protocol==='file:'
 const local=location.protocol==='http:'&&location.hostname==='127.0.0.1'
 if(data.mirror||(!file&&!local))return
 const header=document.querySelector('header')
 header.classList.add('with-review')
 const entry=add(header,'div','','review-entry')
 header.insertBefore(entry,header.querySelector('.tools'))
 const a=add(entry,'a','审阅中心')
 a.setAttribute('aria-label','审阅中心')
 a.href=file?'http://127.0.0.1:8769/app/#review':'/app/#review'
 if(file){
  add(entry,'span','请先运行「打开雷达.command」').id='review-help'
  a.setAttribute('aria-describedby','review-help')
 }
}

function setupRadar(){
 const {income:cases=[],repos=[],status={}}=data.discovery||{}
 const income=cases.slice().sort((a,b)=>b.recorded.localeCompare(a.recorded))
 const main=document.querySelector('main'), row=document.querySelector('.row'), sub=row.querySelector('.tabs')
 document.title='商机雷达 · Opportunity Radar'
 document.body.classList.add('local-radar')
 reviewEntry()
 const menu=add(main,'nav','','hubnav');menu.setAttribute('aria-label','主导航')
 main.insertBefore(menu,main.querySelector('.hero'))
 const groups=[
  ['今日精选',['brief','weekly','raw']],
  ['赚钱案例',['income','products']],
  ['开源发现',['repos','signals','trends']],
  ['产品机会',['ideas','needs','rank']],
  ['验证中心',['validation','outreach','experiments']]
 ]
 const shelf=setupResearch()
 groups.push(['研报库',Object.keys(shelf.labels)])
 for(const [id,title] of Object.entries({income:'案例拆解',repos:'仓库观察',signals:'需求线索',trends:'增长趋势',experiments:'实验记录',...shelf.labels})){
  add(sub,'button',title).id=id
 }
 const nav=groups.map(([label,ids])=>{
  const b=add(menu,'button',label)
  b.onclick=()=>show(ids[0])
  for(const id of ids)if($(id))sub.append($(id))
  return b
 })
 const digest=add(main,'div','','digest');main.insertBefore(digest,$('findings'))
 const review=add(main,'details','','review-note')
 add(review,'summary','查看日报采样范围与限制')
 main.insertBefore(review,digest)
 function brief(){
  const current=data.reviews[$('dates').selectedIndex]
  $('issue').textContent='独立产品观察　/　'+(current?.date||'等待研判')
  $('coverage').textContent='从真实问题出发，验证谁愿意为解决它付费。'
  review.querySelector('p')?.remove()
  add(review,'p',current?.coverage||'尚无归档')
  const articles=$('findings').querySelectorAll('article')
  current?.items.forEach((item,i)=>{
   const links=articles[i]?.querySelector('.links')
   if(links&&!links.querySelector('.sc-save'))save(links,item.topic,item.links[0]?.[1],item.next)
  })
  digest.replaceChildren()
  const newest=income[0]
  const rows=topics()
  const picks=[
   ['案例库',newest?.name||'等待首个案例',newest?.title||'查看获客与设计方法','income'],
   ['开源观察',repos.length+' 个仓库',rows.length+' 组开放讨论主题，待核查',rows.length?'signals':'repos'],
   ['实验记录',experimentBook().value.length+' 项本机实验','记录访谈、推广与实收','experiments']]
  for(const [label,title,body,id] of picks){
   const b=add(digest,'button','');add(b,'small',label+'　→');add(b,'strong',title);add(b,'span',body)
   b.onclick=()=>show(id)
  }
 }
 $('dates').onchange=()=>{report();brief()}
 function navigate(id){
  if(location.hash!=='#'+id)window.scrollTo(0,0)
  const active=groups.findIndex(([,ids])=>ids.includes(id))
  nav.forEach((n,i)=>n.setAttribute('aria-pressed',i===active))
  for(const el of sub.children)el.hidden=!groups[active][1].includes(el.id)
  document.querySelector('.hero').hidden=digest.hidden=review.hidden=id!=='brief'
  if(id==='brief')brief()
 }
 function incomeView(){
  const hdr=panel('赚钱案例','拆开产品设计、第一批客户和获客动作。金额为各阶段数据，不能直接排名。')
  const bar=add(hdr,'div','','filters'), text=search(bar,'搜索产品、渠道或推广动作',draw)
  const area=select(bar,'方向',['所有方向',...group(income,'area')],draw)
  const cards=add(box,'div','','case-list')
  function draw(){
   cards.replaceChildren()
   for(const c of income){
    if(area.selectedIndex&&area.value!==c.area||!Object.values(c).join(' ').toLowerCase().includes(text.value.toLowerCase().trim()))continue
    const d=add(cards,'details',''),s=add(d,'summary','')
    add(s,'b',c.name);add(s,'span',c.area);add(s,'strong',c.amount)
    add(d,'small',c.basis+'　·　收录于 '+c.recorded)
    add(d,'h2',c.title)
    fields(d,[['产品设计',c.design],['获客动作',c.path],['局限',c.limits],['可借鉴',c.test]])
    const links=add(d,'div','','links')
    c.urls.forEach((url,i)=>link(links,'来源 '+(i+1),url))
    save(links,c.name,c.urls[0],c.test)
   }
   if(cards.firstChild)cards.firstChild.open=true
   else add(cards,'div','没有匹配的收入案例。','panel')
  }
  draw()
 }
 const repoUrl=r=>'https://github.com/'+r.name
 function topics(){
  return repos.flatMap(r=>(r.sample?.topics||[]).filter(t=>t.askers).map(t=>({r,t})))
    .sort((a,b)=>b.t.askers-a.t.askers||b.t.builders-a.t.builders)
 }
 function overview(title,description){
  const head=panel(title,description)
  const count=repos.filter(r=>r.sample).length
  const dates=group(repos,'day')
  add(head,'small',repos.length?'仓库快照 '+dates.join(' / ')+'　·　'+repos.length+' 个仓库，'+count+' 个留有讨论样本':'尚无仓库快照，请用本机服务拉取。')
  if(status.problems?.length)add(head,'div',status.attempt+' · 部分采集失败，保留可用记录。'+status.problems.join('，'),'err')
  return head
 }
 function topicRows(el,r,t){
  add(el,'p',t.topic+'　·　Issue 账号 '+t.askers+'　·　PR 账号 '+t.builders+'　·　合计去重 '+t.accounts)
  for(const it of t.links){
   const line=add(el,'div','','sc-line')
   add(line,'small',it.day.slice(5)+' '+(it.pr?'PR':'Issue')+' #'+it.number)
   const url=repoUrl(r)+(it.pr?'/pull/':'/issues/')+it.number
   link(line,it.title,url)
   if(!it.pr)save(line,t.topic+' · '+r.name+' #'+it.number,url,'回查原文「'+it.title+'」，核实同类问题、现有做法和实际损失。')
  }
 }
 function describeRepo(el,r){
  add(el,'small',r.introZh||'中文简介待补充',r.introZh?'sc-purpose':'sc-pending')
 }
 function signals(){
  const head=overview('需求线索','按同一仓库和主题的开放 Issue 发起账号数排序。标题匹配会混入公告与不同问题，请读完原帖再选一条验证。仅有 PR 的主题留在仓库观察。')
  const entries=topics()
  const bar=add(head,'div','','filters')
  const term=search(bar,'搜索主题、仓库或原帖',draw)
  const kind=select(bar,'讨论范围',['全部线索','至少两个 Issue 账号','同时有 PR'],draw)
  const area=add(box,'div','')
  function draw(){
   area.replaceChildren()
   for(const {r,t} of entries){
    if(kind.selectedIndex===1&&t.askers<2||kind.selectedIndex===2&&!t.builders)continue
    if(![t.topic,r.name,r.introZh,...t.links.map(x=>x.title)].join(' ').toLowerCase().includes(term.value.toLowerCase().trim()))continue
    const d=add(area,'details',''),s=add(d,'summary','')
    add(s,'span',r.sample.day+' · '+t.askers+' 个 Issue 账号')
    s.append(t.topic+'　'+r.name)
    describeRepo(s,r)
    topicRows(d,r,t)
   }
   if(area.firstChild)area.firstChild.open=true
   else add(area,'div','此范围没有可复核的开放讨论。','panel')
  }
  draw()
 }
 function repositories(trend=false){
  const head=trend?overview('增长趋势','按同一仓库 ID 对比北京时间的每日快照。周增变化为本周净增减去前一周净增。缺少对应日时显示 —，首次采样没有增长结论。'):
    overview('仓库观察','近 30 天新仓库。高星组按 Star 取前 30，小众组在 30–499 星中按 Fork 取前 20。Fork 数不能说明有多少人做了有效改动。')
  const bar=add(head,'div','','filters')
  const q=search(bar,'搜索仓库、语言或简介',draw)
  const pool=select(bar,'项目分组',['全部项目',...group(repos,'pool')],draw)
  const sorts=trend?{'7 天增星':'stars7','昨日以来':'stars1','7 天增 Fork':'forks7','周增变化':'accel'}:{'已抽样优先':'sample','累计 Star':'stars','累计 Fork':'forks'}
  const sort=select(bar,'排序方式',Object.keys(sorts),draw)
  const count=add(bar,'small','')
  const area=add(box,'div','','sc-list')
  function num(v){return v==null?'—':(trend&&v>0?'+':'')+v.toLocaleString()}
  function draw(){
   area.replaceChildren()
   const list=repos.filter(r=>(!pool.selectedIndex||r.pool===pool.value)&&[r.name,r.language,r.intro,r.introZh].join(' ').toLowerCase().includes(q.value.trim().toLowerCase()))
   count.textContent=list.length+' 条'
   const key=sorts[sort.value]
   const order=r=>key==='sample'?Number(!!r.sample):r[key]??-Infinity
   if(trend&&!list.some(r=>r[key]!=null))add(area,'div','当前没有可比较的同仓库快照。每日拉取后可查看变化。','panel')
   const labels=trend?['仓库','日增星','周增星','周增 Fork','周增变化']:['仓库','Star','Fork','开放问题','开放 PR']
   const line=add(area,'div','','sc-grid sc-head');labels.forEach(x=>add(line,'span',x))
   for(const r of list.sort((a,b)=>order(b)-order(a))){
    const d=add(area,'details',''),s=add(d,'summary','','sc-grid'),name=add(s,'div','')
    add(name,'b',r.name)
    describeRepo(name,r)
    add(name,'small',r.pool+' · '+r.language+' · '+r.day)
    if(!trend&&r.sample&&r.sample.day!==r.day)add(name,'small','讨论样本取自 '+r.sample.day)
    const nums=trend?[r.stars1,r.stars7,r.forks7,r.accel]:[r.stars,r.forks,r.sample?.issues,r.sample?.prs]
    nums.forEach((v,j)=>{const cell=add(s,'div',num(v));cell.dataset.label=labels[j+1]})
    if(r.intro&&r.intro!==r.introZh)add(d,'p',r.intro)
    add(d,'small','创建 '+r.created+' · 许可标识 '+r.license+' · 复用前需另查许可证')
    const links=add(d,'div','','links')
    link(links,'仓库',repoUrl(r));link(links,'Issues',repoUrl(r)+'/issues');link(links,'Pull requests',repoUrl(r)+'/pulls');link(links,'Fork 列表',repoUrl(r)+'/forks')
    save(links,r.name,repoUrl(r),'查看独立用户的重复问题，复查免费替代与已解决项。')
    if(r.sample){
     add(d,'p',r.sample.day+' 抽样 · 近 30 天创建 · 已关闭问题 '+r.sample.closed+(r.sample.capped?' · 达到 60 条抽样上限':''))
     for(const t of r.sample.topics)topicRows(d,r,t)
    }
   }
   if(!list.length)add(area,'div','没有匹配的仓库。','panel')
  }
  draw()
  add(box,'p','每轮最多抽查 6 个仓库，每库从最新 60 条 Issue 与 PR 中统计近 30 天开放项，过滤已识别机器人。表内数字是样本，— 表示未采样或缺基线。','meta')
 }
 const storageKey='radar.v1.experiments'
 const phases=['待调查','验证中','准备开发','开发中','推广中','有成交','已搁置']
 function experimentBook(){
  return legacyBook(storageKey,[],v=>Array.isArray(v)&&v.every(x=>x&&typeof x.url==='string'&&
   typeof x.name==='string'&&phases.includes(x.phase)))
 }
 function persist(copy){
  try{copy.save(copy.value);return true}
  catch{statusMessage('未保存。请先导出或复制改动，再刷新核对其他窗口。');return false}
 }
 function exportOld(){
  const books={}
  try{
   for(const [k,key] of Object.entries({experiments:storageKey,ideas:'radar.v1.ideas',
     interviews:'radar.reelpreflight.interviews.v1',outreach:'radar.reelpreflight.outreach.v1'})){
    const raw=localStorage.getItem(key)
    if(raw!==null)books[k]=JSON.parse(raw)
   }
   if(!Object.keys(books).length)return statusMessage('旧版浏览器没有已保存的笔记。')
   const file=JSON.stringify({format:'radar.notebooks.v1',books})
   const a=document.createElement('a')
   a.href=URL.createObjectURL(new Blob([file],{type:'application/json'}))
   a.download='radar-private-legacy.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
  }catch{statusMessage('未能导出，请检查旧版浏览器存储。')}
 }
 function save(el,name,url,trial){
  if(!url)return
  const btn=add(el,'button','加入实验','sc-save')
  btn.onclick=()=>{
   const copy=experimentBook(),list=copy.value
   const i=list.findIndex(x=>x.url===url)
   if(i<0)list.unshift({name,url,trial,phase:phases[0]})
   else list.unshift(...list.splice(i,1))
   if(persist(copy))show('experiments')
  }
 }
 function experiments(){
  const head=panel('实验记录','从收入案例、开源线索、需求或产品机会加入。按来源链接去重。本页仅保存在当前浏览器和地址，不会自动发帖、收款或关联预约。')
  add(head,'button','导出旧版笔记','action').onclick=exportOld
  add(head,'p','本页不与新版同步。可将实验、机会笔记、访谈和交流草稿导出到私人文件，在工作台设置中恢复。')
  const copy=experimentBook(),list=copy.value
  if(!list.length){
   add(head,'button','选择产品机会','action').onclick=()=>show('ideas')
   return
  }
  const bar=add(head,'div','','filters')
  const filter=select(bar,'实验阶段',['全部阶段',...phases],draw)
  add(bar,'button','导出实验 JSON','action').onclick=()=>{
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(list,null,2)],{type:'application/json'}))
   a.download='experiments-'+data.today+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  const msg=add(bar,'small','')
  const items=add(box,'div','')
  function draw(){
   items.replaceChildren()
   for(const x of list){
    if(filter.selectedIndex&&filter.value!==x.phase)continue
    const d=add(items,'details',''),summary=add(d,'summary','')
    const badge=add(summary,'span',x.phase);summary.append(x.name)
    const controls=add(d,'div','','filters')
    if(/^https:\/\//i.test(x.url))link(controls,'回查来源',x.url)
    const phase=select(controls,'调整阶段',phases,()=>{x.phase=badge.textContent=phase.value;storeChanges();if(filter.selectedIndex)draw()})
    phase.value=x.phase
    function storeChanges(){msg.textContent=persist(copy)?'已保存至旧版浏览器副本':'未保存，请先导出再刷新'}
    for(const [k,title,hint] of [['trial','验证动作','谁遇到什么问题、如何试、何时停止'],['feedback','真人反馈','近期损失、原有办法、反证与价格反馈'],['channel','推广渠道','渠道、具体动作、触达与试用'],['sales','实际成交与复盘','付费单数、实收金额及币种、退款、维护工时和下次决定']]){
     const label=add(d,'label',title)
     const t=add(label,'textarea','');t.rows=2;t.placeholder=hint;t.value=x[k]||''
     t.oninput=()=>{x[k]=t.value;storeChanges()}
    }
   }
   if(items.firstChild)items.firstChild.open=true
   else add(items,'p','该阶段暂无实验。')
  }
  draw()
 }
 return {navigate,save,researchTabs:Object.keys(shelf.labels),views:{income:incomeView,repos:()=>repositories(),signals,trends:()=>repositories(true),experiments,...shelf.views}}
}
