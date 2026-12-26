const $ = id => document.getElementById(id)
const icon = name => '<svg aria-hidden="true"><use href="#' + name + '"/></svg>'
const api = async (path, payload) => {
  const response = await fetch('/api/' + path, payload && {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload), keepalive:true,
    referrerPolicy:'no-referrer', redirect:'error'
  })
  if (!response.ok) throw Error(response.status)
  return response.json()
}

const sources = ['reddit','discord','youtube','x','github','forum','friend']
const referrers = {
  github:['github.com'], reddit:['reddit.com','redd.it'], discord:['discord.com','discord.gg'],
  youtube:['youtube.com','youtu.be'], x:['x.com','twitter.com','t.co'], forum:['forum.comfy.org']
}
function source() {
  const tag = new URLSearchParams(location.search).get('utm_source')
  if (tag) return sources.includes(tag) ? tag : 'other'
  if (!document.referrer) return 'direct'
  const host = new URL(document.referrer).hostname.toLowerCase().replace(/\.$/,'')
  for (const [channel,domains] of Object.entries(referrers)) {
    if (domains.some(domain=>host===domain || host.endsWith('.'+domain))) return channel
  }
  return 'other'
}
const allowed = ()=>navigator.doNotTrack !== '1' && !navigator.globalPrivacyControl && !!crypto.randomUUID
let session, channel = 'unknown'
function track(event) {
  if (session && allowed()) api('event',{consent:true,event,session,channel}).catch(()=>{})
}
const pricing = new IntersectionObserver(entries=>{
  if (entries.some(e=>e.isIntersecting)) {track('pricing'); pricing.disconnect()}
})
function measure(enabled) {
  pricing.disconnect()
  session = undefined
  channel = 'unknown'
  const control = $('metrics')
  control.disabled = !allowed()
  control.checked = enabled && allowed()
  try {
    if (control.checked) {
      session = sessionStorage.rpConsent==='v2' && sessionStorage.rpSession || crypto.randomUUID()
      channel = sessionStorage.rpConsent==='v2' && sessionStorage.rpSource || source()
      sessionStorage.rpSession = session
      sessionStorage.rpSource = channel
      sessionStorage.rpConsent = 'v2'
    } else {
      for (const key of ['rpConsent','rpSession','rpSource']) sessionStorage.removeItem(key)
    }
  } catch {
    control.checked = false
    control.disabled = true
    session = undefined
    channel = 'unknown'
  }
  $('metrics-status').textContent = control.disabled ? 'Sharing is disabled by your browser settings.'
    : control.checked ? 'Website counts are on for this tab.' : 'Website counts are off.'
  if (session) {
    track('view')
    pricing.observe($('pricing'))
  }
}
let optedIn = false
try { optedIn = sessionStorage.rpConsent==='v2' } catch {}
measure(optedIn)
$('metrics').onchange = ()=>measure($('metrics').checked)
for (const link of document.querySelectorAll('a[download="ReelPreflight.html"]')) {
  link.addEventListener('click',()=>{
    if (session && allowed()) api('usage',{consent:true,channel,session,events:['offline_download']}).catch(()=>{})
  })
}

const pad = number => String(number).padStart(2,'0')
const file = number => 'ECL_' + pad(number) + '.mp4'
const preset = '1920 × 1088'
const missingNumbers = [2,5]
let shots, stage, expanded, timer, outputs
function reset(){
  clearTimeout(timer)
  stage='start'
  expanded=false
  outputs = new Set()
  shots=Array.from({length:20},(_,i)=>({
    id:i+1, name:file(i===2?2:i+1), size:i===4?'1920 × 1080':preset
  }))
  render()
}
function getIssues(){
  const names=new Set()
  const issues=[]
  for (const shot of shots) {
    if (names.has(shot.name)) issues.push({
      label:'Shot '+pad(shot.id)+' would overwrite '+shot.name+'.',
      action:'Rename to '+file(shot.id), fix(){shot.name=file(shot.id)}
    })
    names.add(shot.name)
    if (shot.size!==preset) issues.push({
      label:'Shot '+pad(shot.id)+' is '+shot.size+'. This batch requires '+preset+'.',
      action:'Use '+preset,fix(){shot.size=preset}
    })
  }
  return issues
}
function render(){
  const issues=getIssues()
  const missing=shots.filter(s=>!outputs.has(s.name))
  if(stage==='check'&&!issues.length) stage='ready'
  const [phase,heading,action]={
    start:['01 / PREFLIGHT','20 shots ready to check','Run preflight'],
    check:['01 / PREFLIGHT',issues.length+(issues.length===1?' issue':' issues')+' to fix',issues.length===1?'Fix issue':'Fix both issues'],
    ready:['02 / OVERNIGHT RUN','All 20 shots passed','Simulate render'],
    running:['02 / OVERNIGHT RUN','Simulating an overnight run…','Running…'],
    verify:['03 / NEXT MORNING','Output folder ready','Check outputs'],
    report:['04 / REVIEW',outputs.size+' matched, '+missing.length+' missing','Download CSV']
  }[stage]
  $('phase').textContent=phase
  $('headline').textContent=heading
  $('advance').innerHTML=action+icon(stage==='report'?'folder':'arrow')
  $('advance').disabled=stage==='running'
  document.querySelector('.meter').hidden=stage!=='running'
  $('tiles').innerHTML=shots.slice(0,expanded?20:5).map((shot,i)=>{
    const bad = stage==='check' && (shots.filter(s=>s.name===shot.name).length>1 || shot.size!==preset)
      || stage==='report' && !outputs.has(shot.name)
    const status = bad ? 'bad' : ['start','verify'].includes(stage) ? '' : 'good'
    const label = bad ? (stage==='report'?'Missing':'Issue') : status ? (stage==='report'?'Matched':'Passed') : 'Unchecked'
    const position = (i%4)*100/3+'% '+Math.floor(i/4)*25+'%'
    return '<div class="tile '+status+'" role="img" aria-label="Shot '+shot.id+', '+shot.name+', '+label+'">'+
      '<div class="still" style="--pos:'+position+'"><span>'+pad(shot.id)+'</span></div>'+
      '<div class="caption">'+shot.name+(bad?icon('warn'):status?icon('check'):'<i></i>')+'</div></div>'
  }).join('')
  $('expand').textContent=expanded?'Show fewer shots ↑':'Show all 20 shots ↓'
  $('expand').setAttribute('aria-expanded',expanded)
  $('fixes').replaceChildren()
  $('invite').hidden=stage!=='report'
  if(stage==='check') for (const issue of issues) {
    const row=document.createElement('div'), button=document.createElement('button')
    row.className='issue'
    button.textContent=issue.action+' →'
    button.onclick=()=>{issue.fix();render();$('advance').focus({preventScroll:true})}
    row.append(issue.label,button)
    $('fixes').append(row)
  }
  if(stage==='report'){
    const note=document.createElement('p')
    note.textContent='Review '+missing.map(s=>s.name).join(' and ')+'. Check for renamed files before rerunning either shot.'
    $('fixes').append(note)
  }
  $('context').textContent=stage==='report'?'Sample results · No jobs retried':'Sample shot list · '+preset+' · MP4'
}
function download(){
  const rows=['shot,expected_file,status,next_step',...shots.filter(s=>!outputs.has(s.name))
    .map(s=>[s.id,s.name,'unmatched','Check for renamed files before rerunning'].join(','))]
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([rows.join('\r\n')],{type:'text/csv;charset=utf-8'}))
  a.download='eclipse-review.csv'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),5000)
}
$('advance').onclick=()=>{
  switch(stage){
    case 'start': stage='check';track('demo_start');break
    case 'check': getIssues().forEach(issue=>issue.fix());break
    case 'ready':
      stage='running'
      timer=setTimeout(()=>{
        outputs=new Set(shots.filter(s=>!missingNumbers.includes(s.id)).map(s=>s.name))
        stage='verify'
        render()
      },1250)
      break
    case 'verify': stage='report';track('demo_complete');break
    case 'report': download();return
  }
  render()
}
$('reset').onclick=reset
$('expand').onclick=()=>{expanded=!expanded;render()}
reset()

const config=api('config').catch(()=>({mode:'offline'}))
const form=$('signup'), submit=form.querySelector('[type=submit]')
const messages={
  local:'Local preview · Requests stay on this computer. No email will be sent.',
  live:'Planned price is $19 once. No payment today.',
  offline:'Signups are offline. The sample demo still works.'
}
function keys(){
  try{return JSON.parse(localStorage.rpRemovals || '[]').filter(k=>k.until>Date.now())}catch{return []}
}
config.then(({mode,contact})=>{
  $('mode').textContent=messages[mode]
  submit.disabled=mode==='offline'
  $('hosting').textContent=mode==='live'?'Cloudflare hosts the site and database. We use your IP address for rate limiting. Our signup and analytics tables do not store it.':messages[mode]
  if(contact){
    const link=document.createElement('a')
    link.href='mailto:'+contact
    link.textContent=contact
    $('contact').append(link)
  }else $('contact').textContent='In local preview, ask the person running this site for help.'
})
document.querySelectorAll('[data-join]').forEach(b=>b.onclick=()=>{
  form.hidden=false
  $('joined').hidden=true
  $('failure').textContent=''
  $('access').showModal()
})
document.querySelectorAll('[data-privacy]').forEach(b=>b.onclick=()=>{
  $('removed').textContent=''
  $('remove').hidden=!keys().length
  $('privacy').showModal()
})
document.querySelectorAll('.exit,#done').forEach(b=>b.onclick=()=>b.closest('dialog').close())
form.onsubmit=async e=>{
  e.preventDefault()
  submit.disabled=true
  $('failure').textContent=''
  try{
    const {mode}=await config
    const payload=Object.fromEntries(new FormData(form))
    const token=crypto.randomUUID()
    await api('signup',{...payload,channel,token,consent:payload.consent==='on',trial:payload.trial==='on'})
    let message=mode==='local'?'Test request received on this computer.':'Thanks for requesting early access!'
    try{
      localStorage.rpRemovals=JSON.stringify([...keys(),{token,until:Date.now()+90*86400000}])
    }catch{message+=' Storage unavailable. Contact the operator for removal.'}
    $('saved').textContent=message+' If you already joined, your original request stays in place.'
    form.reset()
    $('questions').open=false
    form.hidden=true
    $('joined').hidden=false
    $('done').focus()
  }catch(err){
    $('failure').textContent=err.message==='429'?'Too many requests. Wait a minute, then try again.':'Could not save your request. Check your email address and connection, then try again.'
  }finally{submit.disabled=false}
}
$('remove').onclick=async()=>{
  $('remove').disabled=true
  try{
    for(const {token} of keys()) await api('remove',{token})
    localStorage.removeItem('rpRemovals')
    $('removed').textContent='Any entries linked to this browser’s keys have been removed.'
    $('remove').hidden=true
  }catch{$('removed').textContent='Removal failed. Please try again or contact us.'}
  finally{$('remove').disabled=false}
}
