import {MAX_BYTES, MAX_ROWS, parsePlan, parseOutputs, planCSV, outputsCSV} from '../csv.js'

// Two 2 MiB tables, with room for JSON escaping of CSV quotes and line breaks.
export const MAX_PROJECT_BYTES = 4 * MAX_BYTES
const format = 'ReelPreflight'
const version = 1
const encoder = new TextEncoder()

function checkSize(text) {
  if (typeof text !== 'string') throw Error('Choose a ReelPreflight JSON project.')
  if (text.length > MAX_PROJECT_BYTES || encoder.encode(text).length > MAX_PROJECT_BYTES) {
    throw Error('Use a project file no larger than 8 MiB.')
  }
}

// Serialize only the fields in the CSV schema. Keep transient UI state, file
// handles and local paths out of the project, even if attached to a row.
function exportTable(rows, write, read) {
  if (!Array.isArray(rows) || rows.length > MAX_ROWS || rows.some(r=>!r || typeof r !== 'object')) {
    throw Error('Each project list must contain at most 5,000 rows.')
  }
  const csv = write(rows)
  const checked = read(csv)
  // CSV export escapes formula-like filenames and converts flags to yes/no.
  // Never silently rename a file or change a review during a save.
  if (checked.some((row,i)=>Object.keys(row).some(k=>rows[i][k] !== undefined && rows[i][k] !== row[k]))) {
    throw Error('Check the filenames and review fields before saving this project.')
  }
  return csv
}

export function projectJSON({plan, outputs}, sample = false) {
  const text = JSON.stringify({
    format, version,
    ...(sample ? {sample:true} : {}),
    planCSV:exportTable(plan, planCSV, parsePlan),
    outputsCSV:exportTable(outputs, outputsCSV, parseOutputs)
  }, null, 2)
  checkSize(text)
  return text
}

export function parseProject(text) {
  checkSize(text)
  let data
  try {
    data = JSON.parse(text.replace(/^\uFEFF/, ''))
  } catch {
    throw Error('Could not read this project. Choose a valid ReelPreflight JSON file.')
  }
  const sample = data?.sample === true
  if (data?.format !== format || data.version===undefined || Object.keys(data).length !== (sample ? 5 : 4) ||
      typeof data.planCSV !== 'string' || typeof data.outputsCSV !== 'string') {
    throw Error('Choose a ReelPreflight project with a shot plan and output list.')
  }
  if (data.version !== version) throw Error('This project version is not supported.')
  const plan = parsePlan(data.planCSV)
  const outputs = parseOutputs(data.outputsCSV)
  // A compact, hand-edited list can fit on import but overflow on re-export.
  if (encoder.encode(planCSV(plan)).length > MAX_BYTES || encoder.encode(outputsCSV(outputs)).length > MAX_BYTES) {
    throw Error('Split this batch so each exported CSV fits within 2 MiB.')
  }
  return sample ? {plan, outputs, sample} : {plan, outputs}
}
