import {qualified} from '../checks.js'
import {$, el} from './ui.js'

// This guide only follows a freshly opened Night Shift plan. Its buttons use
// the real sample rows and the regular append, save and clear actions.
export function sampleTour({pick, preview}) {
  const panel = $('tour')
  let active, previous
  function dismiss() {
    active = false
    previous = null
    panel.hidden = true
    delete panel.dataset.step
    $('tour-picks').replaceChildren()
  }
  $('tour-close').onclick = ()=>{
    dismiss()
    $('report').querySelector('h1').focus({preventScroll:true})
  }
  $('tour-save').onclick = ()=>$('save-project').click()
  $('tour-own').onclick = ()=>$('report').querySelector('[data-clear]').click()
  $('tour-next').onclick = preview

  function render(rows, added) {
    if (!active) return
    const row = rows.find(r=>r.plan?.id==='S20')
    const current = row?.decision==='ready' && row.chosen?.selected ? row.chosen : null
    const fresh = row?.files.find(file=>added?.has(file.filename))
    // If someone edits or reassigns these files by hand, only claim success
    // while the original selection and the new, pending take still coexist.
    if (added) {
      if (!previous || current?.filename!==previous || fresh?.review!=='pending' || fresh.selected) {
        return dismiss()
      }
    } else {
      if (row?.files.length!==2 || !row.files.every(file=>qualified(row.plan,file))) return dismiss()
      previous = current?.filename
    }
    const step = added ? 3 : current ? 2 : 1
    panel.hidden = false
    panel.dataset.step = String(step)
    $('tour-step').textContent = 'Sample · '+step+' of 3'
    $('tour-picks').hidden = step!==1
    $('tour-picks').replaceChildren()
    $('tour-next').hidden = step!==2
    $('tour-finish').hidden = $('tour-new').hidden = step!==3
    if (step===1) {
      $('tour-title').textContent = 'Pick a take for S20'
      $('tour-detail').textContent = 'Both versions passed review. Choose one for the edit.'
      for (const [index,file] of row.files.entries()) {
        const action = el('button',null,'secondary')
        action.append(el('strong','Pick '+(index?'B':'A')+' · '+file.seconds+' s usable'),el('small',file.filename))
        action.onclick = ()=>{
          pick(row,file)
          $('tour-next').focus({preventScroll:true})
        }
        $('tour-picks').append(action)
      }
    } else if (step===2) {
      $('tour-title').textContent = 'Now try a rerun'
      $('tour-detail').textContent = 'You picked '+current.filename+'. Add three new files, including a third take of S20.'
    } else {
      $('tour-title').textContent = 'Your S20 pick stayed in place'
      $('tour-detail').textContent = 'Picked · '+current.filename
      $('tour-new').textContent = 'New · Pending review · '+fresh.filename
    }
  }
  return {
    start(enabled) {
      dismiss()
      active = enabled
    },
    render
  }
}
