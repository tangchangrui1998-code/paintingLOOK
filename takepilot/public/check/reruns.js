import {MAX_ROWS, MAX_BYTES, outputsCSV} from '../csv.js'

const key = name=>name.normalize('NFC').toLowerCase()

// An append is a union of filenames, not a replacement review or a disk scan.
// Build a proposal first so cancel, read errors and quota failures are atomic.
export function prepareRerun(previous) {
  const seen = new Set(previous.map(file=>key(file.filename)))
  const skip = file=>seen.has(key(file.filename))
  function preview(incoming) {
    const fresh = incoming.filter(file=>!skip(file)).map(file=>({
      ...file, selected:false, review:file.review==='approved' ? 'pending' : file.review
    }))
    if (previous.length + fresh.length > MAX_ROWS) throw Error('Adding these files would exceed 5,000 outputs. Split the batch first.')
    const outputs = previous.concat(fresh)
    if (new TextEncoder().encode(outputsCSV(outputs)).length > MAX_BYTES) {
      throw Error('The combined list exceeds 2 MiB. Split the batch first.')
    }
    return {outputs, added:new Set(fresh.map(f=>f.filename)), skipped:incoming.length-fresh.length}
  }
  return {skip, preview}
}
