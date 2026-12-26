// No network or storage in the checker. Only fixed labels can reach the
// optional review page, via a URL fragment that is never in the HTTP request.
export const labels = new Map([
  ['checker_open','Opened the checker'],
  ['sample_open','Opened the Night Shift sample'],
  ['sample_kept','Kept a sample pick after a rerun'],
  ['batch_checked','Checked an imported batch'],
  ['project_saved','Requested a project download'],
  ['project_opened','Reopened a project'],
  ['renders_added','Added new renders'],
  ['report_exported','Requested a report download'],
  ['offline_download','Requested the offline checker']
])

export function canShare() {
  return ['https:', 'http:'].includes(location.protocol) &&
    navigator.doNotTrack !== '1' && !navigator.globalPrivacyControl && !!globalThis.crypto?.randomUUID
}

export function usageSummary(link) {
  if (!link || !canShare()) return ()=>{}
  const actions = new Set(['checker_open'])
  let id
  link.hidden = false
  link.addEventListener('click', event=>{
    if (!canShare()) {event.preventDefault();return}
    id ??= crypto.randomUUID()
    link.hash = [id, ...actions].join(',')
  })
  return action=>{ if (labels.has(action)) actions.add(action) }
}
