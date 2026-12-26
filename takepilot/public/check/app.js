import {decisions, reconcile, reportCSV} from '../checks.js'
import {planCSV, outputsCSV} from '../csv.js'
import {setupInputs} from './import.js'
import {reviewRow} from './review.js'
import {$, el, download, page} from './ui.js'

const size = 40
const bucket = r => !r.plan ? 'extra' : r.decision==='ready' ? 'ready' : 'attention'
const filters = [...document.querySelectorAll('[data-group]')]
const normalize = value => value.normalize('NFC').toLowerCase()
let lists, rows = [], group = 'all', offset = 0
const unsaved = new Set()
const clear = setupInputs((data, sample)=>{
  lists = data
  $('batch').textContent = sample ? 'Night Shift · Sample' : 'Batch checker'
  $('feedback').textContent = 'Select a row to review a take, edit its notes or correct a match.'
  $('shot-options').replaceChildren(...lists.plan.map(shot=>new Option(shot.id,shot.id)))
  $('query').value = ''
  $('status').value = ''
  offset = 0
  group = 'all'
  update()
  page('report')
}, unsaved)

function update() {
  rows = reconcile(lists.plan,lists.outputs)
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
}

function render() {
  const status = $('status').value
  const search = normalize($('query').value.trim())
  for (const button of filters) button.setAttribute('aria-pressed',String(button.dataset.group===group))
  const visible = rows.filter(r=> (group==='all'||bucket(r)===group) && (!status || r.decision===status)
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
    info.append(el('b',file))
    if (row.decision==='ready') {
      const facts = ['Approved final']
      if (main.seconds!=null) facts.push(main.seconds+' s usable')
      if (main.sound!=null) facts.push(main.sound?'Sound present':'Silent')
      if (row.files.length>1) facts.push(row.files.length+' takes')
      info.append(el('small',facts.join(' · ')))
    } else info.append(el('small',row.reason))
    const chevron = el('span','›','chevron')
    chevron.setAttribute('aria-hidden','true')
    button.append(el('b',row.id,'id'),badge,info,chevron)
    button.onclick = ()=>reviewRow(row,rows,lists,saved=>{
      unsaved.add('outputs')
      update()
      const changed = rows.find(r=>r.files.includes(saved))
      $('feedback').textContent = 'Review saved in this tab · '+changed.id+' · '+decisions[changed.decision]+'. Export reviewed outputs to keep your edits.'
      const index = visible.indexOf(row)
      const buttons = list.querySelectorAll('button')
      const target = buttons[Math.min(index-offset,buttons.length-1)] || $('reset-filter')
      target.focus({preventScroll:true})
    })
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
$('query').oninput = ()=>{offset=0;render()}
$('status').onchange = ()=>{offset=0;group='all';render()}
$('reset-filter').onclick = ()=>{$('query').value='';select('all')}
for (const name of ['prev','next']) $(name).onclick = ()=>{
  offset += name==='prev' ? -size : size
  render()
  $('rows').querySelector('button')?.focus()
}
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
    $('export-note').textContent = 'Download requested · '+name+'.csv'
    if (id==='save-plan') unsaved.delete('plan')
    if (id==='save-outputs') unsaved.delete('outputs')
  }
}
for (const button of document.querySelectorAll('[data-clear]')) button.onclick = ()=>{
  if (!confirm('Clear the current batch and any review changes in this tab?')) return
  clear()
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
