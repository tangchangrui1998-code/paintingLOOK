import {toCSV} from './csv.js'

export const decisions = {
  ready: 'Ready',
  unmatched: 'Unmatched',
  all_rejected: 'All rejected',
  too_short: 'Too short',
  missing_sound: 'Missing sound',
  preview_only: 'Preview only',
  pending_review: 'Needs review',
  choose_version: 'Choose version',
  outside_plan: 'Outside plan',
}

// Use the same key as the CSV reader, but preserve spelling for display and export.
const key = text => text.normalize('NFC').toLowerCase()

function match(index, file) {
  if (file.shot) return {plan:index.get(key(file.shot)), id:file.shot}

  const dot = file.filename.lastIndexOf('.')
  const stem = dot > 0 ? file.filename.slice(0, dot) : file.filename
  // Look up only complete, delimited prefixes. For example, S03 and S03_A
  // could both explain S03_A_00001.mp4, so leave that assignment to a person.
  let plan
  for (let end=1; end<=stem.length; end++) {
    if (end < stem.length && !'._- '.includes(stem[end])) continue
    const candidate = index.get(key(stem.slice(0, end)))
    if (!candidate) continue
    if (plan) return {id:stem, ambiguous:true}
    plan = candidate
  }
  return {plan, id:stem.split(/[._ -]/, 1)[0] || stem}
}

// File duration is a ceiling. Only the reviewer knows how much is usable.
function durationProblem(plan, file) {
  if (file.mediaIssue==='truncated') return 'truncated'
  if (file.duration === undefined) return ''
  if (file.duration === null) return file.seconds == null ? 'unavailable' : ''
  if (file.duration < (plan?.seconds ?? 0)) return 'short'
  if (file.seconds > file.duration) return 'overrun'
  return ''
}

export function durationIssue(plan, file) {
  switch (durationProblem(plan,file)) {
    case 'truncated': return 'Incomplete video. Data is missing. Replace the file before approval.'
    case 'unavailable': return 'Duration unavailable. Verify playback and enter usable seconds.'
    case 'short': return 'Clip runs '+file.duration+' s. The plan requires '+plan.seconds+' s.'
    case 'overrun': return 'Usable seconds exceed the '+file.duration+' s clip length.'
    default: return ''
  }
}

// Keep one shortcut per problem, in file order. A shot can be ready while
// another take needs attention. Never infer a delivery pick from the order.
export function durationWarnings({plan,files,chosen}) {
  const groups = new Map()
  for (const file of files) {
    const problem = durationProblem(plan,file)
    if (!problem) continue
    if (!groups.has(problem)) groups.set(problem,[])
    groups.get(problem).push(file)
  }
  return Array.from(groups, ([problem,takes])=>{
    const n = takes.length
    const subject = n+(chosen && !takes.includes(chosen) ? ' other' : '')+(n===1 ? ' take' : ' takes')
    const label = problem==='short' ? subject+(n===1 ? ' is short' : ' are short')
      : problem==='truncated' ? 'Incomplete video · '+subject
      : problem==='unavailable' ? 'Duration unavailable for '+subject
      : 'Usable time exceeds clip length for '+subject
    return {label,file:takes[0]}
  })
}

function assess(plan, file) {
  if (file.review === 'rejected') return 'all_rejected'
  if (file.mediaIssue || file.hold) return 'pending_review'
  if (file.version === 'preview') return 'preview_only'
  if (file.duration != null && file.duration < (plan.seconds ?? 0)) return 'too_short'
  if (durationIssue(plan,file)) return 'pending_review'
  if (file.version !== 'final') return 'pending_review'
  if (file.seconds != null && (file.seconds <= 0 || file.seconds < (plan.seconds ?? 0))) return 'too_short'
  if (plan.sound === true && file.sound === false) return 'missing_sound'
  if (file.review !== 'approved' ||
      (plan.seconds != null && !Number.isFinite(file.seconds)) ||
      (plan.sound === true && file.sound !== true)) return 'pending_review'
  return 'ready'
}

export function qualified(plan, file) {
  return !!plan && assess(plan, file) === 'ready'
}

function decide(plan, files) {
  const row = (decision, chosen, reason, action) => ({id:plan.id, plan, files, decision, chosen, reason, action})
  if (!files.length) return row('unmatched', null,
    'No filename matches this shot.', 'Check for a rename or a missing entry before rendering again.')

  const picks = files.filter(f => f.selected)
  if (picks.length > 1) return row('choose_version', null,
    'Multiple files were selected for this shot.', 'Clear the conflicting selections and choose one approved final.')
  if (picks.length && !qualified(plan, picks[0])) return row('pending_review', null,
    durationIssue(plan,picks[0]) || 'The selected file does not meet the delivery requirements.', 'Clear the selection or review the selected file.')

  // Replacing a delivery file must never indirectly promote another approved
  // take. Only a deliberate new pick or review can resolve this hold.
  const held = files.find(f=>f.hold && f.hold!=='candidate')
  if (!picks.length && held) return row('pending_review',null,
    held.mediaIssue ? durationIssue(plan,held) : held.hold==='changed'
      ? 'The delivery file changed. Its previous approval was cleared.'
      : 'The previous delivery file could not be verified. Its approval was cleared.',
    'Review '+held.filename+' or explicitly pick another approved final.')

  const eligible = files.filter(f => qualified(plan, f))
  if (picks.length || eligible.length === 1) return row('ready', picks[0] || eligible[0],
    picks.length ? 'The chosen final meets the shot requirements.' : 'One approved final meets the shot requirements.',
    'Use this file for delivery.')
  if (eligible.length > 1) return row('choose_version', null,
    eligible.length+' approved finals meet the requirements.', 'Choose one final after comparing the takes.')

  const kept = files.filter(f => f.review !== 'rejected')
  if (!kept.length) return row('all_rejected', null,
    'Every matching file was rejected.', 'Check the rejection notes and decide whether to replace the shot.')
  const candidates = kept.filter(f => f.version !== 'preview')
  if (!candidates.length) return row('preview_only', kept.length === 1 ? kept[0] : null,
    'Only previews remain for this shot.', 'Find or export a final and review it.')

  // Describe a common blocker only if all remaining candidates share it.
  // Do not invent a preferred take based on the order of the output list.
  const chosen = candidates.length === 1 ? candidates[0] : null
  if (candidates.every(f=>f.mediaIssue)) return row('pending_review',null,
    durationIssue(plan,candidates[0]),'Add a complete render or choose a different take.')
  if (candidates.every(f => assess(plan, f) === 'too_short')) {
    const reason = plan.seconds == null ? 'The review notes show zero usable seconds.'
      : chosen ? durationIssue(plan,chosen) || 'Only '+chosen.seconds+' s usable. This shot requires '+plan.seconds+' s.'
        : 'Every candidate falls short of the required '+plan.seconds+' s.'
    return row('too_short', chosen, reason, 'Check the continuous usable range or find a longer take.')
  }
  if (candidates.every(f => assess(plan, f) === 'missing_sound')) return row('missing_sound', chosen,
    'Sound is required. Only silent finals are available.', 'Check the audio track or supply a version with sound.')
  if (!chosen) return row('pending_review', null, 'The available takes still need review.',
    'Check each take for missing details and confirm which final to deliver.')
  const issue = durationIssue(plan,chosen)
  if (issue) return row('pending_review',chosen,issue,'Verify the source clip and correct the review notes.')
  const missing = []
  if (chosen.version !== 'final') missing.push('final version')
  if (chosen.review !== 'approved') missing.push('approval')
  if (plan.seconds != null && !Number.isFinite(chosen.seconds)) missing.push('usable seconds')
  if (plan.sound === true && chosen.sound == null) missing.push('sound')
  return row('pending_review', chosen, 'This take still needs review.', 'Confirm '+missing.join(', ')+'.')
}

export function reconcile(plan, outputs) {
  const index = new Map(plan.map(item => [key(item.id), item]))
  const groups = new Map(plan.map(item => [item, []]))
  const outside = []
  for (const file of outputs) {
    const matchInfo = match(index, file)
    if (matchInfo.plan) {
      groups.get(matchInfo.plan).push(file)
      continue
    }
    outside.push({
      id:matchInfo.id, plan:null, files:[file], decision:'outside_plan', chosen:null,
      reason:matchInfo.ambiguous ? 'Several shot IDs match this filename.'
        : file.shot ? 'The assigned ID is absent from the plan.' : 'No planned shot ID matches this filename.',
      action:'Verify the filename and assign a shot only if it belongs in the plan.',
    })
  }
  return [...plan.map(item => decide(item, groups.get(item))), ...outside]
}

const yesNo = value => value == null ? '' : value ? 'yes' : 'no'

export function reportCSV(rows) {
  const measured = rows.some(row=>row.files.some(file=>file.duration !== undefined))
  return toCSV([
    ['shot_id','decision','selected_or_candidate','reason','next_action','min_continuous_seconds',
      'sound_required','version','review','usable_continuous_seconds','sound','filenames',
      ...(measured ? ['clip_seconds'] : [])],
    ...rows.map(({id, decision, chosen, reason, action, plan, files}) => [
      id, decision, chosen?.filename ?? '', reason, action, String(plan?.seconds ?? ''), yesNo(plan?.sound),
      chosen?.version ?? '', chosen?.review ?? '', String(chosen?.seconds ?? ''), yesNo(chosen?.sound),
      JSON.stringify(files.map(file => file.filename)),
      ...(measured ? [chosen?.duration === null ? 'unavailable' : chosen?.duration] : []),
    ]),
  ])
}
