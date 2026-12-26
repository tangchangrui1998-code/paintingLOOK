import {decisions, reconcile, reportCSV, durationIssue} from '../checks.js'
import {planCSV, outputsCSV} from '../csv.js'
import {setupInputs} from './import.js'
import {reviewRow} from './review.js'
import {appendRenders} from './append.js'
import {projectJSON} from './project.js'
import {sampleTour} from './tour.js'
import {usageSummary} from './usage.js'
import {$, el, download, page} from './ui.js'

const size = 40
const bucket = r => !r.plan ? 'extra' : r.decision==='ready' ? 'ready' : 'attention'
const filters = [...document.querySelectorAll('[data-group]')]
const normalize = value => value.normalize('NFC').toLowerCase()
let lists, rows = [], group = 'all', offset = 0, isSample = false
const unsaved = new Set()
const note = usageSummary($('usage-review'))
const tour = sampleTour({
  pick(row,file) {
    if (!isSample || !rows.includes(row)) return
    for (const take of row.files) take.selected = take===file
    unsaved.add('outputs')
    update()
    $('feedback').textContent = 'S20 updated. You can change your pick in the report.'
  },
  preview: ()=>addRenders(true)
})
const clear = setupInputs((data, sample, restored)=>{
  lists = data
  isSample = sample
  $('back').textContent = sample ? 'Exit sample' : 'Edit inputs'
  $('report').querySelector('[data-clear]').textContent = sample ? 'Start my own batch' : 'New batch'
  tour.start(sample && !restored)
  $('batch').textContent = sample ? 'Night Shift · Sample' : 'Batch checker'
  $('feedback').textContent = 'Select a row to review a take, edit its notes or correct a match.'
  $('shot-options').replaceChildren(...lists.plan.map(shot=>new Option(shot.id,shot.id)))
  $('query').value = ''
  $('status').value = ''
  offset = 0
  group = 'all'
  update()
  page('report')
  note(sample ? 'sample_open' : restored ? 'project_opened' : 'batch_checked')
}, unsaved)

function update() {
  rows = reconcile(lists.plan,lists.outputs)
  for (const row of rows) {
    row.added = row.files.filter(f=>lists.added?.has(f.filename)).length
    row.flags = row.files.filter(f=>durationIssue(row.plan,f)).length
  }
  const changed = rows.filter(row=>row.added).length
  const flagged = rows.filter(row=>row.flags).length
  if ((group==='changes' && !changed) || (group==='flags' && !flagged)) group='all'
  $('updates').hidden = !changed && !flagged
  $('changes').hidden = !changed
  $('flags').hidden = !flagged
  $('changes').textContent = 'New takes · '+changed+' '+(changed===1?'row':'rows')
  $('flags').textContent = 'Check length · '+flagged+' '+(flagged===1?'row':'rows')
  $('update-note').textContent = changed ? 'Last import added '+lists.added.size+' '+(lists.added.size===1?'file':'files')+'.' : 'Some clips need a duration check.'
  const ready = rows.filter(r=>r.decision==='ready').length
  $('description').textContent = ready+' of '+lists.plan.length+' shots ready for delivery · '+lists.outputs.length+' output files'
  for (const button of filters) {
    const id = button.dataset.group
    button.querySelector('b').textContent = id==='all' ? rows.length : rows.filter(r=>bucket(r)===id).length
  }
  $('issues').disabled = ready===rows.length
  const previous = $('status').value
  $('status').replaceChildren(new Option('All statuses',''))
  for (const [id,label] of Object.entries(decisions)) {
    if (rows.some(r=>r.decision===id)) $('status').add(new Option(label,id))
  }
  if (rows.some(r=>r.decision===previous)) $('status').value=previous
  render()
  tour.render(rows,lists.added)
}

function render() {
  const status = $('status').value
  const search = normalize($('query').value.trim())
  for (const button of filters) button.setAttribute('aria-pressed',String(button.dataset.group===group))
  for (const id of ['changes','flags']) $(id).setAttribute('aria-pressed',String(group===id))
  const matches = r=>group==='changes' ? r.added : group==='flags' ? r.flags : group==='all'||bucket(r)===group
  const visible = rows.filter(r=> matches(r) && (!status || r.decision===status)
    && (!search || normalize(r.id).includes(search) || r.files.some(f=>normalize(f.filename).includes(search))))
  $('reset-filter').disabled = !search && !status && group==='all'
  const list = $('rows')
  list.replaceChildren()
  if (offset>=visible.length) offset = Math.max(0,Math.ceil(visible.length / size)-1)*size
  for (const row of visible.slice(offset,offset+size)) {
    const button = el('button',null,'row')
    button.dataset.decision = row.decision
    button.dataset.groupName = bucket(row)
    const badge = el('span',decisions[row.decision],'badge')
    const info = el('span',null,'detail')
    const main = row.chosen || (row.files.length===1 && row.files[0])
    const file = main ? main.filename : row.files.length ? row.files.length+' matching files' : 'No matching file'
    const headline = el('b',file)
    if (main?.selected) headline.append(el('span','Picked','pick'))
    if (row.added) headline.append(el('span','+'+row.added+' new','new'))
    if (row.flags) headline.append(el('span','Check length','warning'))
    info.append(headline)
    if (row.decision==='ready') {
      const facts = [main.selected ? 'Approved final' : 'Only qualifying final']
      if (main.duration != null) facts.push(main.duration+' s total')
      if (main.seconds!=null) facts.push(main.seconds+' s usable')
      if (main.sound!=null) facts.push(main.sound?'Sound present':'Silent')
      if (row.files.length>1) facts.push(row.files.length+' takes')
      info.append(el('small',facts.join(' · ')))
    } else {
      const length = main?.duration != null && !durationIssue(row.plan,main) ? main.duration+' s total · ' : ''
      info.append(el('small',length+row.reason))
    }
    const chevron = el('span','›','chevron')
    chevron.setAttribute('aria-hidden','true')
    button.append(el('b',row.id,'id'),badge,info,chevron)
    const focusFile = group==='changes' ? row.files.find(f=>lists.added?.has(f.filename))
      : group==='flags' ? row.files.find(f=>durationIssue(row.plan,f)) : null
    button.onclick = ()=>reviewRow(row,rows,lists,saved=>{
      unsaved.add('outputs')
      update()
      const changed = rows.find(r=>r.files.includes(saved))
      $('feedback').textContent = 'Review updated · '+changed.id+' · '+decisions[changed.decision]+'. Save project to keep your edits.'
      const index = visible.indexOf(row)
      const buttons = list.querySelectorAll('button')
      const target = buttons[Math.min(index-offset,buttons.length-1)] || $('reset-filter')
      target.focus({preventScroll:true})
    },focusFile)
    list.append(button)
  }
  if (!visible.length) list.append(el('p','No rows match this view. Clear the filters or try a different search.','empty'))
  $('prev').disabled = !offset
  $('next').disabled = offset+size>=visible.length
  $('range').textContent = visible.length ? (offset+1)+'–'+Math.min(offset+size,visible.length)+' of '+visible.length+' rows' : '0 rows'
}

function select(which) {
  group = which
  offset = 0
  $('status').value = ''
  render()
}
for (const button of filters) button.onclick = ()=>select(button.dataset.group)
for (const id of ['changes','flags']) $(id).onclick = ()=>select(group===id?'all':id)
$('query').oninput = ()=>{offset=0;render()}
$('status').onchange = ()=>{offset=0;group='all';render()}
$('reset-filter').onclick = ()=>{$('query').value='';select('all')}
for (const name of ['prev','next']) $(name).onclick = ()=>{
  offset += name==='prev' ? -size : size
  render()
  $('rows').querySelector('button')?.focus()
}
$('save-project').onclick = ()=>{
  try {
    download('reelpreflight-project',projectJSON(lists,isSample),'json')
    unsaved.clear()
    if (!isSample) note('project_saved')
    $('feedback').textContent = 'Check that the JSON download finished before closing. Use Open project to resume.'
  } catch (err) { $('feedback').textContent = err.message }
}
function addRenders(previewSample=false) {
  appendRenders(lists,isSample,({outputs,added,skipped})=>{
    if (!added.size) {
      $('feedback').textContent = 'No new filenames. Kept all existing reviews and picks.'
      return
    }
    lists.outputs = outputs
    lists.added = added
    unsaved.add('outputs')
    $('query').value = $('status').value = ''
    group = 'all'
    offset = 0
    update()
    if (!isSample) note('renders_added')
    else if ($('tour').dataset.step==='3') note('sample_kept')
    $('feedback').textContent = (skipped ? skipped+' existing filenames skipped. ' : '')+'Previous picks kept. Save project to keep the new takes.'
    if (previewSample && !$('tour').hidden) $('tour-title').focus()
  },previewSample)
}
$('add-renders').onclick = ()=>addRenders()
$('export').onclick = ()=>{
  $('export-note').textContent = ''
  $('downloads').showModal()
  $('downloads').scrollTop = 0
}
const exports = {
  full: ['delivery-report',()=>reportCSV(rows)],
  issues: ['exceptions',()=>reportCSV(rows.filter(row=>row.decision!=='ready'))],
  'save-plan': ['shot-list',()=>planCSV(lists.plan)],
  'save-outputs': ['reviewed-outputs',()=>outputsCSV(lists.outputs)],
}
for (const [id,[name,encode]] of Object.entries(exports)) {
  $(id).onclick = ()=>{
    download(name,encode())
    if (!isSample && (id==='full'||id==='issues')) note('report_exported')
    $('export-note').textContent = 'Download requested · '+name+'.csv'
    if (id==='save-plan') unsaved.delete('plan')
    if (id==='save-outputs') unsaved.delete('outputs')
  }
}
for (const button of document.querySelectorAll('[data-clear]')) button.onclick = ()=>{
  if (!confirm('Clear the current batch and any review changes in this tab?')) return
  if (isSample && location.hash==='#sample' && location.protocol!=='file:') {
    history.replaceState(history.state,'',location.href.split('#')[0])
  }
  clear()
  tour.start(false)
  isSample = false
  lists = null
  rows = []
  $('rows').replaceChildren()
  $('shot-options').replaceChildren()
  $('query').value=''
  $('feedback').textContent=''
  page('import')
}
window.addEventListener('beforeunload',e=>{
  if (!unsaved.size) return
  e.preventDefault()
  e.returnValue = true
})

// Read a direct link once. A hash change in an active tab must never replace
// somebody's own batch or bypass the regular Open sample confirmation.
if (location.hash==='#sample') $('sample').click()
