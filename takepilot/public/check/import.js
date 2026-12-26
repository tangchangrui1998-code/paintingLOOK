import {parsePlan, parseOutputs, planCSV, outputsCSV, MAX_BYTES, MAX_ROWS} from '../csv.js'
import {examplePlan, exampleOutputs} from './sample.js'
import {checkClips} from './media.js'
import {keepChecks} from './reruns.js'
import {parseProject, MAX_PROJECT_BYTES} from './project.js'
import {$, notice, download, page, sizeOK} from './ui.js'

const kinds = {
  plan: {read:parsePlan, write:planCSV, title:'Shot plan', label:'shot', sample:examplePlan,
    example:'S01\nS02\nS03', hint:'Enter one shot ID per line, or paste a table starting with shot_id.'},
  outputs: {read:parseOutputs, write:outputsCSV, title:'Output files', label:'file', sample:exampleOutputs,
    example:'S01_T01.mp4\nS01_T02.mp4\nS02_T01.mp4', hint:'Enter one filename per line, or paste a table starting with filename. For no files, enter just the filename header.'}
}

export const isList = files=>files.length === 1 && !files[0].type.startsWith('video/') && /\.(csv|txt|tsv)$/i.test(files[0].name)

export async function readFiles(files, key, {measure, signal, onProgress, existing} = {}) {
  if (!files.length) throw Error('Choose a file or paste your list.')
  if (isList(files)) {
    const file = files[0]
    if (file.size > MAX_BYTES) throw Error('Use a list no larger than 2 MiB.')
    let text
    try {
      text = new TextDecoder('utf-8', {fatal:true}).decode(await file.arrayBuffer())
    } catch {
      throw Error('Could not read this list. Save it as UTF-8 and try again.')
    }
    return kinds[key].read(text)
  }
  if (key === 'plan') throw Error('Choose one CSV, TSV or text file for your shot plan.')
  if (files.length > MAX_ROWS) throw Error('Choose up to 5,000 clips at a time.')
  // Validate all names before the optional local file checks.
  const names = files.map(file=>{
    if (!/\.(mov|m4v|mkv|mp4|webm|avi|mxf|mpg|mpeg|mts|m2ts|wmv|ogv|flv|3gp|prores)$/i.test(file.name)) {
      throw Error('Choose one list or a group of video clips. For other formats, paste the filenames.')
    }
    if (file.name !== file.name.trim()) throw Error('Remove leading or trailing spaces in filenames before matching.')
    return '"' + file.name.replaceAll('"','""') + '"'
  })
  const outputs = parseOutputs(['filename', ...names].join('\n'))
  if (!measure) {
    if (existing && files.some(f=>existing(f.name))) {
      throw Error('Some videos share existing names. Enable local file checks above to compare them, or choose only new filenames.')
    }
    return outputs
  }
  const evidence = await checkClips(files,{signal,onProgress,existing})
  return outputs.map((row,i)=>({...row,...evidence[i]}))
}

export function setupInputs(openReport, unsaved) {
  const lists = {plan:null, outputs:null}
  const cards = [...document.querySelectorAll('[data-source]')]
  const loading = new Set()
  const stale = new Set()
  const ticket = {plan:0, outputs:0}
  let pasteKey, sample = false, probe, clips, progress = '', restoring = false, restoreId = 0
  const paste = $('paste')
  function render() {
    const complete = lists.plan && lists.outputs
    const any = lists.plan || lists.outputs
    const busy = !!loading.size || restoring
    $('open-project').disabled = busy
    $('measure').disabled = loading.has('outputs') || restoring
    $('import').querySelector('.inputs').inert = restoring
    $('check').disabled = busy || !complete || !!stale.size
    $('sample').disabled = busy
    $('import').querySelector('[data-clear]').hidden = !any && !stale.size && !busy
    $('progress').textContent = restoring ? 'Opening project…' : busy ? progress || 'Reading your list…' : stale.size ? 'Correct the highlighted input to continue.'
      : complete ? lists.plan.length + ' planned · ' + lists.outputs.length + ' output files. Review your matches next.'
      : 'Add both lists to start. Videos use filenames only unless you enable local checks.'
    for (const card of cards) {
      const key = card.dataset.source
      const config = kinds[key], rows = lists[key]
      const drop = card.querySelector('.drop')
      const primary = drop.querySelector('strong'), detail = drop.querySelector('span')
      if (!drop.original) drop.original = [primary.cloneNode(true),detail.cloneNode(true)]
      const pending = loading.has(key)
      card.classList.toggle('filled', !!rows && !pending && !stale.has(key))
      card.classList.toggle('invalid', stale.has(key))
      card.querySelector('.paste').disabled = pending
      card.querySelector('.paste').lastChild.textContent = rows ? 'Edit list' : key==='plan'?'Paste shot IDs':'Paste filenames'
      drop.querySelector('use').setAttribute('href', card.classList.contains('filled') ? '#ok' : key==='plan'?'#list':'#film')
      if (pending) {
        primary.textContent = 'Reading…'
        detail.textContent = 'Processing in this tab'
      } else if (rows) {
        primary.textContent = rows.length+' '+config.label+(rows.length===1?'':'s')+(stale.has(key)?' retained':' loaded')
        detail.textContent = key==='outputs' ? 'Replace list here · Append via Add renders in report' : 'Choose a replacement or edit the list below'
      } else {
        primary.replaceWith(drop.original[0].cloneNode(true))
        detail.replaceWith(drop.original[1].cloneNode(true))
      }
    }
  }
  function clear() {
    probe?.abort()
    clips = null
    restoreId++
    restoring = false
    progress = ''
    $('measure').checked = false
    $('project-error').hidden = true
    lists.added = null
    lists.replaced = null
    for (const key of Object.keys(kinds)) {
      lists[key] = null
      ticket[key]++
    }
    cards.forEach(card=>notice(card))
    loading.clear()
    stale.clear()
    unsaved.clear()
    sample = false
    render()
  }
  $('open-project').onclick = ()=>$('project-file').click()
  $('project-file').onchange = async e=>{
    const file = e.target.files[0]
    e.target.value = ''
    if (!file || restoring || loading.size) return
    const current = ++restoreId
    restoring = true
    $('project-error').hidden = true
    render()
    try {
      if (!/\.json$/i.test(file.name) || file.size > MAX_PROJECT_BYTES) throw Error('Choose a project JSON file up to 8 MiB.')
      let text
      try {
        text = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
      } catch { throw Error('Could not read the project. Choose a UTF-8 JSON file.') }
      if (current !== restoreId) return
      const restored = parseProject(text)
      if ((lists.plan || lists.outputs) && !confirm('Replace both lists and any unsaved reviews with the saved project?')) return
      clear()
      lists.plan = restored.plan
      lists.outputs = restored.outputs
      sample = restored.sample === true
      render()
      openReport(lists,sample,true)
    } catch (err) {
      if (current !== restoreId) return
      $('project-error').textContent = err.message
      $('project-error').hidden = false
    } finally {
      if (current === restoreId) {
        restoring = false
        render()
      }
    }
  }
  function accept(key, parsed, pasted=false, table=false) {
    const config = kinds[key]
    if (key==='outputs' && lists.outputs) parsed = keepChecks(lists.outputs,parsed,{videos:!table && !pasted})
    const encoded = config.write(parsed)
    if (!sizeOK(encoded, MAX_BYTES)) throw Error('Split this batch so the reviewed CSV also fits within 2 MiB.')
    if (!lists[key] || encoded !== config.write(lists[key])) {
      if (unsaved.has(key) && !confirm('Replace your unexported edits to '+config.title+'? Cancel to keep the current list.')) return false
      if (!pasted && key==='outputs' && !unsaved.has(key) && lists.outputs?.some(f=>f.selected) &&
          !confirm('Replace the list, including your picks? To keep them, cancel and use Add renders on the report.')) return false
      if (key==='outputs') lists.added = lists.replaced = null
      if (pasted) unsaved.add(key)
      else unsaved.delete(key)
    }
    lists[key] = parsed
    if (key==='outputs') clips = null
    $('project-error').hidden = true
    sample = false
    stale.delete(key)
    notice(document.querySelector('[data-source="'+key+'"]'))
    return true
  }
  async function load(key, files, card) {
    if (restoring) return
    const current = ++ticket[key]
    if (key==='outputs') {
      probe?.abort()
      probe = new AbortController()
      progress = ''
    }
    loading.add(key)
    notice(card)
    render()
    try {
      const parsed = await readFiles(files, key, {
        measure:$('measure').checked,
        signal:probe?.signal,
        onProgress:(done,total)=>{
          progress = 'Checking local files · '+done+' of '+total
          $('progress').textContent = progress
        }
      })
      if (current !== ticket[key]) return
      if (!accept(key, parsed,false,isList(files))) stale.delete(key)
      else if (key==='outputs' && !isList(files)) clips = files
    } catch (e) {
      if (current !== ticket[key]) return
      notice(card,e.message + (lists[key]?' Edit the previous list to reuse it.':''))
      stale.add(key)
    } finally {
      if (current === ticket[key]) {
        if (key==='outputs') progress = ''
        loading.delete(key)
        render()
      }
    }
  }
  for (const card of cards) {
    const key = card.dataset.source
    const config = kinds[key]
    const input = card.querySelector('input'), drop = card.querySelector('.drop')
    card.querySelector('.template').onclick = ()=>download(key==='plan'?'shot-list':'outputs',config.sample)
    drop.onclick = ()=>input.click()
    input.onchange = ()=>{
      if (input.files.length) load(key,[...input.files],card)
      input.value = ''
    }
    drop.ondragover = e=>{e.preventDefault();drop.classList.add('over')}
    drop.ondragleave = ()=>drop.classList.remove('over')
    drop.ondrop = e=>{
      e.preventDefault()
      drop.classList.remove('over')
      if (!document.querySelector('dialog[open]')) load(key,[...e.dataTransfer.files],card)
    }
    card.querySelector('.paste').onclick = ()=>{
      pasteKey = key
      $('paste-title').textContent = config.title
      $('paste-help').textContent = config.hint
      $('text').value = lists[key] ? config.write(lists[key]).replace(/^\uFEFF/,'') : ''
      $('text').placeholder = config.example
      notice(paste)
      paste.showModal()
      $('text').focus()
    }
  }
  // Dropping a clip outside the picker must not navigate away from a review.
  for (const type of ['dragover','drop']) window.addEventListener(type,e=>{
    if (e.dataTransfer.types.includes('Files')) e.preventDefault()
  })
  $('apply').onclick = ()=>{
    try {
      if (!accept(pasteKey,kinds[pasteKey].read($('text').value),true)) return
      render()
      paste.close()
    } catch (e) { notice(paste,e.message) }
  }
  paste.onclose = ()=>{if (!paste.open) $('text').value=''}
  $('sample').onclick = ()=>{
    if ((lists.plan || lists.outputs) && !confirm('Replace both lists with the sample? Export any reviews you want to keep first.')) return
    clear()
    lists.plan = parsePlan(examplePlan)
    lists.outputs = parseOutputs(exampleOutputs)
    sample = true
    render()
    openReport(lists, sample)
  }
  // Let the user opt in after picking clips, until opening the report. Never
  // keep a File reference with a saved review or read it again on resume.
  $('measure').onchange = ()=>{
    if (clips && !stale.has('outputs')) load('outputs',clips,document.querySelector('[data-source="outputs"]'))
  }
  $('check').onclick = ()=>{
    clips = null
    openReport(lists, sample)
  }
  $('back').onclick = ()=>{
    if (sample) return $('report').querySelector('[data-clear]').click()
    render()
    page('import')
  }
  return clear
}
