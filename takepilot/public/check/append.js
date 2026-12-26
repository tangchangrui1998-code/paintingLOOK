import {isList, readFiles} from './import.js'
import {prepareRerun} from './reruns.js'
import {$, el, notice} from './ui.js'

export function appendRenders(lists, sample, onCommit, previewSample = false) {
  const dialog = $('append'), input = $('render-files'), apply = $('merge-renders')
  const drop = $('render-drop'), summary = $('merge-summary'), measure = $('measure-new')
  const {existing, preview} = prepareRerun(lists.outputs,lists.plan)
  const conflicts = $('merge-conflicts'), items = $('replacement-list')
  function showConflicts(replaced) {
    items.replaceChildren()
    conflicts.hidden = !replaced.length
    for (const {next,reason} of replaced) {
      const prior = existing(next.filename)
      const item = el('li',next.filename)
      const facts = [reason==='changed' ? 'Content changed' : 'No previous fingerprint']
      if (next.hold!=='candidate') facts.push('Delivery on hold')
      if (next.mediaIssue) facts.push('Incomplete video')
      else if (prior.duration!=null && next.duration!=null) facts.push(prior.duration+' s → '+next.duration+' s')
      item.append(el('small',facts.join(' · ')))
      items.append(item)
    }
  }
  let pending, proposal, choice
  apply.disabled = true
  apply.textContent = 'Add renders'
  measure.checked = $('measure').checked
  notice(dialog)
  summary.textContent = ''
  showConflicts([])
  $('sample-rerun').hidden = !sample || previewSample
  drop.hidden = input.disabled = measure.closest('label').hidden = sample
  const fine = dialog.querySelector('.fine')
  fine.dataset.original ??= fine.textContent
  fine.textContent = sample ? 'Night Shift uses sample files only. Start a new batch for your own renders.' : fine.dataset.original
  async function stage(files) {
    pending?.abort()
    pending = new AbortController()
    const signal = pending.signal
    choice = files
    proposal = null
    apply.disabled = true
    apply.textContent = 'Add renders'
    showConflicts([])
    notice(dialog)
    summary.textContent = 'Checking filenames…'
    try {
      const incoming = await readFiles(files,'outputs',{
        signal, existing, measure:measure.checked,
        onProgress:(done,total)=>{summary.textContent = 'Checking local files · '+done+' of '+total}
      })
      if (signal.aborted) return
      proposal = preview(incoming,{listOnly:isList(files)})
      const n = proposal.added.size, r = proposal.replaced.length
      const parts = [n ? n+' new '+(n===1?'file':'files') : 'No new filenames']
      if (r) parts.push(r+' to review again')
      if (proposal.skipped || !r) parts.push(proposal.skipped+' existing skipped')
      parts.push(proposal.outputs.length+' total')
      if (proposal.namesOnly) parts.push('List only · contents not compared')
      summary.textContent = parts.join(' · ')
      showConflicts(proposal.replaced)
      apply.textContent = r ? (n ? 'Add '+n+' & reset '+r : 'Reset '+r+(r===1?' review':' reviews'))
        : n ? 'Add '+n+(n===1?' render':' renders') : 'Done'
      apply.disabled = false
    } catch (err) {
      if (signal.aborted) return
      summary.textContent = ''
      notice(dialog,err.message)
    }
  }
  drop.onclick = ()=>{if (!sample) input.click()}
  drop.ondragover = e=>{e.preventDefault();drop.classList.add('over')}
  drop.ondragleave = ()=>drop.classList.remove('over')
  drop.ondrop = e=>{
    e.preventDefault()
    drop.classList.remove('over')
    if (!sample) stage([...e.dataTransfer.files])
  }
  input.onchange = ()=>{
    if (!sample && input.files.length) stage([...input.files])
    input.value = ''
  }
  measure.onchange = ()=>{if (choice) stage(choice)}
  const showSample = ()=>stage([new File(['S01_T02.mp4\nS16_T02.mp4\nS20_T03.mp4'],'sample.csv',{type:'text/csv'})])
  $('sample-rerun').onclick = sample ? showSample : null
  apply.onclick = ()=>{
    if (!proposal) return
    dialog.close()
    onCommit(proposal)
  }
  dialog.onclose = ()=>{
    if (dialog.open) return
    pending?.abort()
    showConflicts([])
    drop.classList.remove('over')
    choice = proposal = null
    input.onchange = measure.onchange = apply.onclick = dialog.onclose = null
    drop.ondrop = drop.ondragover = drop.ondragleave = drop.onclick = $('sample-rerun').onclick = null
  }
  dialog.showModal()
  dialog.scrollTop = 0
  if (sample && previewSample) showSample()
}
