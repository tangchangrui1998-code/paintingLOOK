import {canShare, labels} from '../check/usage.js'

const $ = id=>document.getElementById(id)
const [session,...events] = location.hash.slice(1,512).split(',')
const valid = location.hash.length<=512 && /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(session) &&
  events[0]==='checker_open' && !events.includes('offline_download') &&
  new Set(events).size===events.length && events.every(name=>labels.has(name))
history.replaceState(null,'',location.pathname)
if (!canShare() || !valid) {
  $('intro').textContent = canShare() ? 'Open this page from the checker to review a summary.' : 'Sharing is disabled by your browser settings.'
} else {
  for (const name of events) {
    const item = document.createElement('li')
    item.textContent = labels.get(name)
    $('actions').append(item)
  }
  $('review').hidden = false
  $('send').onclick = async()=>{
    if (!canShare() || $('send').disabled) return
    $('send').disabled = true
    $('result').textContent = 'Sending…'
    try {
      const response = await fetch('/api/usage',{
        method:'POST', headers:{'Content-Type':'application/json'},credentials:'omit',redirect:'error',
        body:JSON.stringify({consent:true,channel:'unknown',session,events}),
        signal:AbortSignal.timeout(12000)
      })
      if (!response.ok || !(await response.json()).ok) throw Error()
      $('review').hidden = true
      $('intro').textContent = 'Thank you for helping us improve ReelPreflight.'
      $('result').textContent = 'Summary sent. You can close this tab.'
    } catch {
      $('result').textContent = 'Could not confirm delivery. Try again or close this tab.'
      $('send').disabled = false
    }
  }
}
