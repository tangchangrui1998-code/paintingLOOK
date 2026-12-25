// Local-only. No fetch, and no local notebook data is added to these entries.
function setupResearch(){
 const labels={research:'全部资料',studies:'专题研报',lab:'案例与实测',toolkit:'验证工具',archive:'日报与周报'}
 const root=location.protocol==='file:'?'../':'/'
 const files=data.research||[]
 const archive=[
  ...data.reviews.map(r=>({section:'archive',kind:'日报',date:r.date,title:r.decision,
   summary:r.items.map(x=>x.topic).join(' · ')||'本期没有新增研判',words:r.coverage})),
  ...data.weekly.map(([date,body])=>({section:'archive',kind:'周报',date,body,
   title:body.trim().split('\n')[0]||date+' 周分析',summary:body.trim().split('\n').filter(Boolean)[1]||''}))
 ].sort((a,b)=>b.date.localeCompare(a.date))
 const entries=[...files,...archive]
 const normalize=s=>s.toLowerCase().replace(/[\s_-]/g,'')
 const terms=new Map(entries.map(x=>[x,normalize([labels[x.section],x.kind,x.date,x.title,x.summary,x.words,x.body,
    ...Object.keys(x.links||{})].join(' '))]))
 function visit(x){
  if(x.kind==='日报'){
   $('dates').value=x.date
   report()
   show('brief')
   return
  }
  // Plain text and a small Markdown subset, using only DOM text nodes.
  const dialog=add(document.body,'dialog','','rs-reader')
  dialog.setAttribute('aria-label',x.title)
  const header=add(dialog,'div','','heading')
  add(header,'strong',(x.kind||'专题研报')+'　'+x.date)
  add(header,'button','关闭','action').onclick=()=>dialog.close()
  dialog.onclose=()=>dialog.remove()
  let table=null
  for(const line of x.body.trim().split('\n')){
   if(!line.trim())continue
   if(line.startsWith('|')){
    if(/^\|[-|: ]+$/.test(line))continue
    const cell=table?'td':'th'
    if(!table)table=add(dialog,'table','')
    const row=add(table,'tr','')
    for(const v of line.split('|').slice(1,-1))add(row,cell,v.trim())
    continue
   }
   table=null
   const el=add(dialog,line.startsWith('#')?'h3':'p','')
   const source=line.replace(/^#+\s*/,'')
   let offset=0
   for(const m of source.matchAll(/\[([^\]]+)\]\(([^)]+)\)/g)){
    el.append(source.slice(offset,m.index))
    if(/^https:\/\//i.test(m[2]))link(el,m[1],m[2])
    else if(/^http:\/\/127\.0\.0\.1:(?:8769|8789)\/#(needs|products)$/.test(m[2])){
     add(el,'button',m[1],'ac-text').onclick=()=>{dialog.close();show(m[2].split('#')[1])}
    }else el.append(m[1])
    offset=m.index+m[0].length
   }
   el.append(source.slice(offset))
  }
  dialog.showModal()
 }
 function entry(parent,x){
  const card=add(parent,'article','','rs-card')
  const line=add(card,'div','','heading')
  add(line,'span',x.kind||labels[x.section],'rs-label '+x.section)
  add(line,'time',x.date).dateTime=x.date
  const heading=add(card,'h2','')
  if(x.path)link(heading,x.title,root+x.path)
  else add(heading,'button',x.title).onclick=()=>visit(x)
  add(card,'p',x.summary)
  if(x.links&&Object.keys(x.links).length){
   const links=add(card,'div','','rs-links')
   for(const [caption,anchor] of Object.entries(x.links))link(links,caption,root+x.path+anchor)
  }
 }
 function render(section){
  const shelf=add(box,'div','','rs-shelf')
  const head=add(shelf,'div','','rs-head')
  const title=add(head,'div','','rs-title')
  add(title,'h2','研报库')
  const count=add(title,'small','')
  count.setAttribute('role','status')
  const q=search(head,'搜索研报、产品、关键词',draw)
  q.type='search'
  const dates=[...new Set(entries.map(x=>x.date))].sort().reverse()
  const day=select(head,'资料日期',['全部日期',...dates],draw)
  const content=add(shelf,'div','')
  function draw(){
   content.replaceChildren()
   const tokens=q.value.trim().split(/\s+/).map(normalize)
   const matches=entries.filter(x=>(section==='research'||x.section===section)&&
     (!day.selectedIndex||x.date===day.value)&&tokens.every(t=>terms.get(x).includes(t)))
   count.textContent=matches.length+' 份'
   if(!matches.length){
    const blank=add(content,'div','','panel')
    add(blank,'h3','没有找到符合条件的资料')
    add(blank,'p','可以换个关键词，或查看其他分类。')
    add(blank,'button','查看全部资料','action').onclick=()=>show('research')
    return
   }
   for(const type of ['studies','lab','toolkit','archive']){
    const part=matches.filter(x=>x.section===type)
    if(!part.length)continue
    if(section==='research'){
     const h=add(content,'h3','','rs-group')
     add(h,'span',labels[type]);add(h,'small',part.length)
    }
    const grid=add(content,'div','','grid rs-grid')
    // Keep the front shelf short even after many daily issues. Search has no limit.
    const preview=section==='research'&&!q.value.trim()&&!day.selectedIndex
    for(const x of preview?part.slice(0,4):part)entry(grid,x)
    if(preview&&part.length>4)add(grid,'button','查看全部 '+part.length+' 份'+labels[type]+' →','rs-more').onclick=()=>show(type)
   }
  }
  draw()
 }
 return {labels,views:Object.fromEntries(Object.keys(labels).map(id=>[id,()=>render(id)]))}
}
