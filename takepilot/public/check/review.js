import {qualified, reconcile, decisions, durationIssue} from '../checks.js'
import {MAX_BYTES, outputsCSV} from '../csv.js'
import {$, notice, sizeOK} from './ui.js'

const key = id => id.normalize('NFC').toLowerCase()
const dialog = $('inspect')
const fields = ['version','review','seconds','sound','assignment','preferred']
const requirements = plan => !plan ? 'No matching shot. Check the plan before assigning this file.'
  : [plan.seconds==null ? 'No minimum duration' : 'At least '+plan.seconds+' continuous seconds',
     plan.sound ? 'Sound required' : 'Sound optional'].join(' · ')

export function reviewRow(row, rows, lists, commit, focusFile) {
  const unmatched = !row.files.length
  const files = unmatched ? rows.filter(r=>!r.plan).map(r=>r.files[0]) : row.files
  const take = $('take')
  const plans = new Map(lists.plan.map(p=>[key(p.id),p]))
  const drafts = new Map()
  const picks = new Map()
  let current, automatic, choseTake
  $('inspect-title').textContent = row.id+' · '+decisions[row.decision]
  $('requirements').textContent = requirements(row.plan)
  $('reason').textContent = row.reason
  $('action').textContent = row.decision==='ready' ? 'Delivery file · '+row.chosen.filename : row.action
  notice(dialog)
  take.replaceChildren()
  $('takes').hidden = !files.length
  $('save').hidden = !files.length
  if (unmatched) {
    take.add(new Option('Choose a file outside the plan…',''))
    if (files.length) $('action').textContent = 'Verify the file first. Only the file shown below will be assigned and saved.'
  }
  for (const [i,f] of files.entries()) {
    const label = [f.hold ? 'Review again' : lists.replaced?.has(f.filename) ? 'Replaced' : lists.added?.has(f.filename) ? 'New' : '',
      f.selected ? 'Picked' : '',f.mediaIssue ? 'Incomplete' : durationIssue(row.plan,f) ? 'Check length' : '',
      f.filename].filter(Boolean).join(' · ')
    take.add(new Option(label, String(i)))
  }
  const held = files.find(f=>f.hold && f.hold!=='candidate') || files.find(f=>f.hold)
  take.value = unmatched ? '' : String(Math.max(0, files.indexOf(focusFile || row.chosen || files.find(f=>f.selected) || held)))
  const target = file => file.shot ? plans.get(key(file.shot)) : automatic
  function draft() {
    const value = {...current, version:$('version').value, review:$('review').value,
      seconds:$('seconds').value==='' ? null : $('seconds').valueAsNumber,
      sound:$('sound').value ? $('sound').value==='yes' : null,
      shot:$('assignment').value.trim(), selected:$('preferred').checked}
    if (value.hold && (value.review==='rejected' || qualified(target(value),{...value,hold:undefined}))) delete value.hold
    return value
  }
  function describe() {
    if (!current) return
    const data = draft(), plan = target(data)
    const assigned = plan && plan!==row.plan ? plan.id+' · ' : ''
    $('requirements').textContent = assigned+requirements(plan)
    const valid = qualified(plan,data)
    const issue = durationIssue(plan,data)
    $('clip-length').hidden = data.duration === undefined && !issue
    $('clip-length').textContent = data.mediaIssue ? 'Incomplete video · timing unavailable' : issue || (data.duration == null
      ? 'Duration unavailable · manual timing' : 'Clip length · '+data.duration+' s total')
    $('clip-length').classList.toggle('warning',!!issue)
    $('preferred').disabled = !data.selected && !valid
    $('hint').textContent = data.mediaIssue ? 'You can reject this take or leave it pending.'
      : !plan ? 'Enter an existing shot ID to match this file.'
      : data.selected && !valid ? 'Clear the selection or confirm a qualifying final.'
      : valid ? 'Selecting a take replaces any earlier choice for this shot.'
      : 'Only an approved final that meets the plan can be selected.'
  }
  function show() {
    notice(dialog)
    choseTake = false
    current = take.value==='' ? null : files[Number(take.value)]
    if (row.decision==='ready') {
      $('reason').textContent = current===row.chosen ? row.reason : 'Reviewing another take.'
    }
    // Native selects can truncate the differentiating suffix on small screens.
    $('take-name').textContent = current?.filename || ''
    $('take-name').hidden = !current || take.selectedOptions[0].text.length<=16
    $('notes').hidden = !current
    $('replacement-note').hidden = !current?.hold
    $('replacement-note').textContent = !current?.hold ? '' : current.hold==='candidate'
      ? 'This take was replaced. Review the new version before picking it.'
      : (current.hold==='changed' ? 'File contents changed.' : 'Previous contents could not be verified.')+' Review this file again or pick another take.'
    $('clip-length').hidden = !current
    $('save').disabled = !current
    if (!current) {
      $('requirements').textContent = requirements(row.plan)
      return
    }
    // Resolve the filename independently so clearing a manual assignment
    // previews exactly the same match as the report.
    automatic = current.shot
      ? reconcile(lists.plan,[{...current,shot:''}]).find(r=>r.files.length)?.plan
      : row.plan
    const file = drafts.get(current) || current
    $('review').querySelector('option[value=approved]').disabled = !!current.mediaIssue
    $('version').value = file.version
    $('review').value = file.review
    $('seconds').value = file.seconds ?? ''
    $('sound').value = file.sound==null ? '' : file.sound?'yes':'no'
    $('assignment').value = unmatched ? row.id : file.shot
    $('assignment').readOnly = unmatched
    $('preferred').checked = file.selected
    describe()
  }
  // Store edits to multiple takes in a dialog draft. Cancel never mutates a row.
  function stage(switching=false) {
    if (!current) return true
    const value = draft()
    const plan = target(value)
    const original = drafts.get(current) || current
    if (value.mediaIssue && (value.review==='approved' || value.selected)) {
      notice(dialog,'Incomplete videos cannot be approved or picked. Add a complete render first.')
      return false
    }
    if (value.hold && value.review==='approved') {
      notice(dialog,'Review the replacement against the shot requirements before approving it.')
      return false
    }
    if (!$('seconds').validity.valid) {
      notice(dialog,'Enter 0 to 86,400 seconds with up to three decimal places.')
      return false
    }
    if (value.duration != null && value.seconds > value.duration && (!switching || value.seconds!==original.seconds)) {
      notice(dialog,'Usable seconds cannot exceed the full clip length of '+value.duration+' s.')
      return false
    }
    if (unmatched && switching) {
      drafts.set(current,value)
      return true
    }
    // Browsing the options must not silently resolve conflicting imported picks.
    if (switching && !choseTake && Object.keys(value).every(k=>value[k]===original[k])) return true
    if (value.shot && !plan) {
      notice(dialog,'Use an existing shot ID or leave the assignment blank for automatic matching.')
      return false
    }
    if (value.selected && !qualified(plan,value)) {
      notice(dialog,'Clear the preferred take or confirm a qualifying final before saving.')
      return false
    }
    if (value.shot) value.shot = plan.id
    drafts.set(current,value)
    if (!value.selected) picks.delete(current)
    if (value.selected && (choseTake || target(original)!==plan)) {
      picks.set(current,plan)
      for (const file of row.files) {
        if (file === current) continue
        const prior = drafts.get(file) || file
        if (!prior.selected) continue
        const assigned = picks.get(file) || row.plan
        if (assigned === plan) {
          drafts.set(file,{...prior,selected:false})
          picks.delete(file)
        }
      }
    }
    return true
  }
  for (const name of fields) $(name).oninput = ()=>{
    if (name==='preferred') choseTake = $('preferred').checked
    notice(dialog)
    describe()
  }
  take.onchange = ()=>{
    if (!stage(true)) {
      take.value = String(files.indexOf(current))
      return
    }
    show()
  }
  $('save').onclick = ()=>{
    if (!current || !stage()) return
    // A tentative reassignment can be undone while switching takes. Only the
    // final destinations may replace a preferred file in a different shot.
    const replace = new Set(picks.values())
    const displaced = new Set(rows.filter(r=>r!==row && replace.has(r.plan)).flatMap(r=>r.files))
    const updated = lists.outputs.map(file=>{
      if (unmatched && file!==current) return file
      if (displaced.has(file) && file.selected) return {...file,selected:false}
      return drafts.get(file) || file
    })
    if (!sizeOK(outputsCSV(updated),MAX_BYTES)) {
      notice(dialog,'This edit would exceed 2 MiB. Split the output list first.')
      return
    }
    lists.outputs = updated
    dialog.close()
    commit(drafts.get(current))
  }
  dialog.onclose = ()=>{
    if (dialog.open) return
    for (const name of fields) $(name).oninput = null
    take.onchange = $('save').onclick = dialog.onclose = null
    take.replaceChildren()
    $('take-name').textContent = ''
    $('clip-length').textContent = ''
    $('replacement-note').textContent = ''
    $('requirements').textContent = ''
    $('reason').textContent = ''
    $('action').textContent = ''
    $('assignment').value = ''
    $('inspect-title').textContent = ''
  }
  show()
  dialog.showModal()
  dialog.scrollTop = 0
}
