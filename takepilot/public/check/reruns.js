import {MAX_ROWS, MAX_BYTES, outputsCSV} from '../csv.js'
import {reconcile} from '../checks.js'

const key = name=>name.normalize('NFC').toLowerCase()

// A reviewed table can supply notes for clips just inspected in this tab.
// Do not let an older CSV discard the measurements, clear a hold or resurrect
// an old approval. Starting a different batch is a separate, explicit action.
export function keepChecks(previous, incoming, {videos=false}={}) {
  const prior = new Map(previous.map(f=>[key(f.filename),f]))
  return incoming.map(file=>{
    const old = prior.get(key(file.filename))
    if (!old?.fingerprint && !old?.mediaIssue && !old?.hold) return file
    // Edit inputs replaces the whole list. Never copy measurements from a
    // different video, or lift a block based on its name alone.
    if (videos) {
      if ((old.mediaIssue || old.hold) && !file.fingerprint) {
        throw Error('Enable local checks and select the videos again before replacing a blocked file.')
      }
      return file
    }
    if (old.fingerprint && file.fingerprint && file.fingerprint!==old.fingerprint) {
      throw Error('This list refers to different video content. Use Add renders to compare files or start a new batch.')
    }
    if ((old.hold || old.mediaIssue) && (file.selected || file.review==='approved')) {
      throw Error('This list would approve a blocked file. Review the replacement in the report first.')
    }
    return {...file,
      ...(old.fingerprint ? {fingerprint:old.fingerprint} : {}),
      ...(old.duration!==undefined && !file.mediaIssue ? {duration:old.duration} : {}),
      ...(old.mediaIssue ? {mediaIssue:old.mediaIssue} : {}),
      ...(old.hold ? {hold:old.hold} : {})}
  })
}

// Stage every change before committing. A canceled or failed import never
// alters an existing row, including the pick that would have been displaced.
export function prepareRerun(previous,plan) {
  const seen = new Map(previous.map(file=>[key(file.filename),file]))
  const existing = name=>seen.get(key(name))
  const deliveries = new Set(plan && reconcile(plan,previous).filter(r=>r.decision==='ready').map(r=>r.chosen))
  function preview(incoming,{listOnly=false}={}) {
    const fresh = [], replacements = new Map()
    let namesOnly = 0
    for (const file of incoming) {
      const prior = existing(file.filename)
      if (!prior) {
        fresh.push({...file,selected:false,review:file.review==='approved' ? 'pending' : file.review})
        continue
      }
      // Saved tables may contain old fingerprints. Only a fresh local file
      // check can replace evidence for an existing name, even after a repair.
      if (listOnly || (!file.fingerprint && !file.mediaIssue)) {
        namesOnly++
        continue
      }
      if (file.fingerprint && file.fingerprint===prior.fingerprint && (!file.mediaIssue || prior.mediaIssue)) continue
      const reason = file.fingerprint && prior.fingerprint && file.fingerprint!==prior.fingerprint ? 'changed' : 'unverified'
      const delivery = prior.selected || deliveries.has(prior) || (prior.hold && prior.hold!=='candidate')
      const next = {
        filename:file.filename,shot:prior.shot,version:'unknown',review:'pending',selected:false,seconds:null,sound:null,
        ...(file.fingerprint ? {fingerprint:file.fingerprint} : {}),
        ...(file.duration!==undefined ? {duration:file.duration} : {}),
        ...(file.mediaIssue ? {mediaIssue:file.mediaIssue} : {}),
        // Protect alternate takes from stale CSV approvals, too. They do not
        // place an unrelated, still-valid delivery on hold.
        hold:delivery ? reason : 'candidate'
      }
      replacements.set(prior,{reason,next})
    }
    if (previous.length + fresh.length > MAX_ROWS) throw Error('Adding these files would exceed 5,000 outputs. Split the batch first.')
    const outputs = previous.map(f=>replacements.get(f)?.next || f).concat(fresh)
    if (new TextEncoder().encode(outputsCSV(outputs)).length > MAX_BYTES) {
      throw Error('The combined list exceeds 2 MiB. Split the batch first.')
    }
    const replaced = [...replacements.values()]
    return {outputs,added:new Set(fresh.map(f=>f.filename)),replaced,namesOnly,
      skipped:incoming.length-fresh.length-replaced.length}
  }
  return {existing,preview}
}
