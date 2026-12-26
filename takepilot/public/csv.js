// The same UTF-8 tables can be pasted, loaded from disk or exported for another session.
export const MAX_BYTES = 2 * 1024 * 1024
export const MAX_ROWS = 5000
const planFields = ['shot_id', 'min_continuous_seconds', 'sound_required']
const outputFields = ['filename', 'version', 'review', 'usable_continuous_seconds', 'sound', 'shot_id', 'selected']
const measuredFields = [...outputFields, 'clip_seconds']
const checkedFields = [...measuredFields, 'file_fingerprint', 'media_issue', 'review_hold']
const headers = new Set([...planFields, ...checkedFields, 'id', 'shot', 'shots', 'shotid', 'shot_ids',
  'name', 'file', 'file_name', 'files', 'filenames', 'seconds', 'duration'])

function fail(line, message) {
  throw new Error('Line ' + line + ' · ' + message)
}

// Track the first physical line of each record, even after a quoted newline.
// Detect the separator outside quotes, then keep it fixed for the entire file.
function records(text) {
  if (typeof text !== 'string') throw new Error('Choose a UTF-8 text file.')
  if (text.length > MAX_BYTES || new TextEncoder().encode(text).length > MAX_BYTES) {
    throw new Error('Each file must be 2 MiB or smaller.')
  }
  text = text.replace(/^\uFEFF/, '')
  const rows = []
  let cells = [], separator = '', quoted = false
  let start = 0, rowStart = 0, line = 1, rowLine = 1
  for (let i = 0; i <= text.length; i++) {
    const ch = text[i]
    const newline = ch === '\r' || ch === '\n'
    if (quoted) {
      if (ch === undefined) fail(rowLine, 'Close the quoted field.')
      if (ch === '"') {
        if (text[i+1] === '"') i++
        else quoted = false
      } else if (newline) {
        if (ch === '\r' && text[i+1] === '\n') i++
        line++
      }
      continue
    }
    if (ch === '"') {
      if (i !== start) fail(line, 'Quote the entire field and double any quotes inside it.')
      quoted = true
      continue
    }
    if (!separator && (ch === ',' || ch === '\t')) separator = ch
    if (ch !== undefined && !newline && ch !== separator) {
      if (text[start] === '"') fail(line, 'Unexpected text after a closing quote.')
      continue
    }
    const field = text.slice(start, i)
    cells.push(field.startsWith('"') ? field.slice(1, -1).replaceAll('""', '"') : field)
    if (cells.length > 64) fail(rowLine, 'Too many columns.')
    start = i + 1
    if (ch === separator) continue
    if (text.slice(rowStart, i).trim()) {
      if (rows.length >= MAX_ROWS + 1) fail(rowLine, 'Use at most 5,000 data rows.')
      rows.push({line: rowLine, cells})
      separator ||= ','
    } else if (!rows.length) separator = ''
    if (ch === '\r' && text[i+1] === '\n') i++
    rowStart = start = i + 1
    rowLine = ++line
    cells = []
  }
  return rows
}

export function parseCsv(text) {
  return records(text).map(row => row.cells)
}

function table(text, fields, makeRow) {
  const rows = records(text)
  const primary = fields[0]
  if (!rows.length) throw new Error('Enter a list or a table starting with ' + primary + '.')
  const first = rows[0]
  let columns = first.cells.map(cell => cell.trim().toLowerCase())
  if (columns.length === 1 && !headers.has(columns[0])) {
    columns = [primary] // No header is needed for a plain one-per-line list.
  } else {
    if (!columns.includes(primary)) fail(first.line, 'Include a ' + primary + ' header.')
    if (new Set(columns).size !== columns.length) fail(first.line, 'Remove the duplicate column heading.')
    if (columns.some(name => !fields.includes(name))) fail(first.line, 'Use only ' + fields.join(', ') + '.')
    rows.shift()
  }
  if (rows.length > MAX_ROWS) fail(rows[MAX_ROWS].line, 'Use at most 5,000 data rows.')
  if (!rows.length && fields === planFields) fail(first.line, 'Add at least one shot below the header.')
  const seen = new Map()
  return rows.map(({line, cells}) => {
    if (cells.length !== columns.length) fail(line, 'Check the column count. Quote filenames containing commas.')
    const values = {}
    for (let i = 0; i < columns.length; i++) {
      if (/[\p{Cc}\p{Cs}\uFFFD\uFEFF\u2028\u2029\u202A-\u202E\u2066-\u2069]/u.test(cells[i])) {
        fail(line, 'Use UTF-8 text with one record per line and no control characters.')
      }
      values[columns[i]] = cells[i].trim()
    }
    const result = makeRow(values, line)
    const key = values[primary].normalize('NFC').toLowerCase()
    if (seen.has(key)) fail(line, 'Duplicate ' + primary + ' from line ' + seen.get(key) + '.')
    seen.set(key, line)
    return result
  })
}

function shotId(value, line) {
  if (value.length > 100 || !/^[\p{L}\p{N}_][\p{L}\p{N}\p{M}_.-]*$/u.test(value)) {
    fail(line, 'Use a shot_id of up to 100 letters, numbers, underscores, dots or hyphens. Start with a letter, number or underscore.')
  }
  return value
}

function duration(value, field, line) {
  if (!value) return null
  const n = Number(value)
  const positive = field !== 'usable_continuous_seconds'
  if (!/^\d+(?:\.\d{1,3})?$/.test(value) || n > 86400 || (positive && !n)) {
    fail(line, 'Use ' + (positive ? 'positive' : 'non-negative') + ' seconds up to 86400 with at most 3 decimal places for ' + field + '.')
  }
  return n
}

function choice(value, field, allowed, fallback, line) {
  if (!value) return fallback
  const key = value.toLowerCase()
  if (!allowed.includes(key)) fail(line, 'Use ' + allowed.join(' / ') + ' or leave ' + field + ' blank.')
  return key
}

function yesNo(value, field, line) {
  if (!value) return null
  return choice(value, field, ['yes', 'no'], null, line) === 'yes'
}

export function parsePlan(text) {
  return table(text, planFields, (row, line) => ({
    id: shotId(row.shot_id, line),
    seconds: duration(row.min_continuous_seconds, 'min_continuous_seconds', line),
    sound: yesNo(row.sound_required, 'sound_required', line)
  }))
}

// Quoting alone doesn't stop spreadsheets from evaluating a formula.
function formula(value) {
  return /^[\s\p{Cc}\p{Cf}]*[=+\-@]/u.test(value.normalize('NFKC'))
}

export function parseOutputs(text) {
  return table(text, checkedFields, (row, line) => {
    const name = row.filename
    if (name.length > 255 || /[\\/:]/.test(name) || !/^.+\.[a-z0-9]{1,16}$/i.test(name) || formula(name)) {
      fail(line, 'Use a filename with its extension, up to 255 characters. Remove paths and leading =, +, - or @.')
    }
    if (row.file_fingerprint && !/^(sha256|blocks8)-[a-f0-9]{64}$/.test(row.file_fingerprint)) {
      fail(line,'Use an exported file_fingerprint or leave it blank.')
    }
    const mediaIssue = choice(row.media_issue,'media_issue',['truncated'],'',line)
    const hold = choice(row.review_hold,'review_hold',['changed','unverified','candidate'],'',line)
    const file = {
      filename: name,
      ...(row.file_fingerprint ? {fingerprint:row.file_fingerprint} : {}),
      ...(mediaIssue ? {mediaIssue} : {}),
      ...(hold ? {hold} : {}),
      // Blank = no check. An unsuccessful probe must survive a save and reload.
      ...(row.clip_seconds ? {duration: row.clip_seconds === 'unavailable' ? null
        : duration(row.clip_seconds, 'clip_seconds', line)} : {}),
      shot: row.shot_id ? shotId(row.shot_id, line) : '',
      version: choice(row.version, 'version', ['final', 'preview', 'unknown'], 'unknown', line),
      review: choice(row.review, 'review', ['approved', 'rejected', 'partial', 'pending'], 'pending', line),
      seconds: duration(row.usable_continuous_seconds, 'usable_continuous_seconds', line),
      sound: yesNo(row.sound, 'sound', line),
      selected: yesNo(row.selected, 'selected', line) ?? false
    }
    if (mediaIssue && file.duration!==null) fail(line,'Incomplete clips require unavailable in clip_seconds.')
    if ((hold || mediaIssue) && (file.selected || file.review==='approved')) {
      fail(line,'Clear the pick and approval for a blocked file.')
    }
    return file
  })
}

function encode(value) {
  const text = String(value ?? '')
  const safe = formula(text) || /^[\r\n\t]/.test(text) ? "'" + text : text
  return '"' + safe.replaceAll('"', '""') + '"'
}

export function toCSV(rows) {
  return '\uFEFF' + rows.map(row => row.map(encode).join(',')).join('\r\n')
}

const flag = value => value == null ? '' : value ? 'yes' : 'no'

export function planCSV(plan) {
  return toCSV([planFields, ...plan.map(row => [row.id, row.seconds, flag(row.sound)])])
}

export function outputsCSV(outputs) {
  const checked = outputs.some(row=>row.fingerprint || row.mediaIssue || row.hold)
  const measured = checked || outputs.some(row=>row.duration !== undefined)
  return toCSV([checked ? checkedFields : measured ? measuredFields : outputFields, ...outputs.map(row => [
    row.filename, row.version, row.review, row.seconds, flag(row.sound), row.shot, flag(row.selected),
    ...(measured ? [row.duration === null ? 'unavailable' : row.duration] : []),
    ...(checked ? [row.fingerprint,row.mediaIssue,row.hold] : [])
  ])])
}
