import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {
  MAX_BYTES, MAX_ROWS, parseCsv, parsePlan, parseOutputs, toCSV, planCSV, outputsCSV
} from '../public/csv.js'

const sample = name => readFileSync(new URL(
  '../../opportunity-radar/research/2026-12-23-fieldwork/sample/' + name, import.meta.url
), 'utf8')

test('fieldwork inputs retain editor metadata through a review export and reimport', () => {
  const plan = parsePlan(sample('shot-list.csv'))
  const outputs = parseOutputs(sample('outputs.csv'))
  assert.equal(plan.length, 20)
  assert.equal(outputs.length, 23)
  assert.deepEqual(plan[4], {id:'S05', seconds:6, sound:false})
  assert.deepEqual(outputs[0], {
    filename:'S10_T01_00001_.mp4', shot:'', version:'final', review:'approved',
    seconds:8, sound:false, selected:false
  })
  assert.equal(outputs.find(r => r.review === 'pending').seconds, null)
  assert.equal(outputs.find(r => r.review === 'rejected').seconds, 0)
  outputs[1].selected = true
  outputs[1].shot = 'S20'
  assert.deepEqual(parsePlan(planCSV(plan)), plan)
  assert.deepEqual(parseOutputs(outputsCSV(outputs)), outputs)
})

test('pasted lists and single-column files preserve unknowns instead of approving takes', () => {
  assert.deepEqual(parsePlan('  S02  \r镜头三.2-X\r\n_S4\n'), ['S02','镜头三.2-X','_S4'].map(id =>
    ({id, seconds:null, sound:null})))
  assert.deepEqual(parsePlan('shot_id\n0001\n0002'), parsePlan('0001\n0002'))
  const raw = '"T01, ""night"".mp4"\nfile with spaces.mov\n镜头三.2-X.MP4'
  const rows = parseOutputs(raw)
  assert.deepEqual(rows, ['T01, "night".mp4','file with spaces.mov','镜头三.2-X.MP4'].map(filename =>
    ({filename, shot:'', version:'unknown', review:'pending', seconds:null, sound:null, selected:false})))
  assert.deepEqual(parseOutputs('filename\n' + raw), rows)
  assert.deepEqual(parseOutputs(outputsCSV(rows)), rows)
  assert.deepEqual(parseOutputs('filename\n'), [])
  assert.deepEqual(parseOutputs(outputsCSV([])), [])
  assert.throws(() => parseOutputs(' \n\t'), /filename/)
  assert.throws(() => parsePlan('shot_id\n'), /at least one shot/)
})

test('BOM, reordered CSV and TSV fields, blank lines and mixed case are supported', () => {
  assert.deepEqual(parsePlan('\uFEFF  \nSOUND_required\tshot_id\tmin_continuous_seconds\r\n NO \tA-1\t0.125'),
    [{id:'A-1', seconds:0.125, sound:false}])
  const raw = 'selected,review,shot_id,filename,sound,version,usable_continuous_seconds\n' +
    'YeS,ApprovED,A01,A01_v2.mp4,yes,FINAL,3.050\n' +
    ',partial,,A01_v3.mp4,no,PREVIEW,1.25'
  assert.deepEqual(parseOutputs(raw), [
    {filename:'A01_v2.mp4', shot:'A01', selected:true, version:'final', review:'approved', seconds:3.05, sound:true},
    {filename:'A01_v3.mp4', shot:'', selected:false, version:'preview', review:'partial', seconds:1.25, sound:false}
  ])
  assert.equal(parseOutputs('filename\treview\na, b.mp4\tpending')[0].filename, 'a, b.mp4')
  assert.equal(parsePlan('shot_id,min_continuous_seconds\nS1,86400')[0].seconds, 86400)
})

test('general CSV codec preserves quotes, line breaks, tabs, commas and empty fields', () => {
  const rows = [['A', 'B', 'C'], ['x,"y"','first\r\nsecond',''], ['','a\tb','last']]
  const encoded = toCSV(rows)
  assert.ok(encoded.startsWith('\uFEFF"A","B","C"\r\n'))
  assert.deepEqual(parseCsv(encoded), rows)
  assert.deepEqual(parseCsv('a,b\r\nx,\r\ny,'), [['a','b'],['x',''],['y','']])
  assert.deepEqual(parseCsv('"a\nb"\tfield\r\n"c""d"\t1'), [['a\nb','field'],['c"d','1']])
})

test('rejects malformed quotes and inconsistent records with physical line numbers', () => {
  assert.throws(() => parsePlan('shot_id\n\n"private\nS2'), /Line 3 .*Close/)
  assert.throws(() => parseOutputs('filename\r\n"take.mp4"x'), /Line 2 .*closing quote/)
  assert.throws(() => parseOutputs('filename\n\nt"ake.mp4'), /Line 3 .*Quote/)
  assert.throws(() => parsePlan('shot_id,sound_required\nS1,yes\n\nS2'), /Line 4 .*column count/)
  assert.throws(() => parseOutputs('filename\nabc,def.mp4'), /Line 2 .*column count/)
  assert.throws(() => parseOutputs('filename\n"a\nb.mp4"'), /Line 2 .*one record/)
  assert.throws(() => parseCsv('"a\nb"\r\nbad"quote'), /Line 3 /)
})

test('rejects missing, duplicate, extra and cross-file headings', () => {
  for (const raw of ['S01,6,yes', 'id\nS01', 'filename\nS01', 'shot_id,SHOT_ID', 'shot_id,unexpected', 'shot_id,']) {
    assert.throws(() => parsePlan(raw), /Line 1 /)
  }
  for (const raw of ['movie.mov,final', 'shot_id\nS01', 'filename,unknown', 'filename, Filename']) {
    assert.throws(() => parseOutputs(raw), /Line 1 /)
  }
})

test('NFC and case-insensitive checks prevent ambiguous plan or output rows', () => {
  assert.throws(() => parsePlan('shot_id\nA01\n  a01 '), /Line 3 .*Duplicate shot_id from line 2/)
  assert.throws(() => parseOutputs('E\u0301pisode.mov\néPISODE.MOV'), /Duplicate filename from line 1/)
  assert.equal(parsePlan('S03\nS030').length, 2)
})

test('validates numbers, review values and flags without silently changing them', () => {
  for (const invalid of ['-1','+1','1e2','0xA','NaN','Infinity','1.0001','86401','1s']) {
    assert.throws(() => parsePlan('shot_id,min_continuous_seconds\nS1,'+invalid), /Line 2 .*seconds/)
    assert.throws(() => parseOutputs('filename,usable_continuous_seconds\nx.mov,'+invalid), /Line 2 .*seconds/)
  }
  assert.throws(() => parsePlan('shot_id,min_continuous_seconds\nS1,0'), /positive/)
  assert.throws(() => parsePlan('shot_id,sound_required\nS1,maybe'), /sound_required/)
  for (const field of ['selected','sound','review','version']) {
    assert.throws(() => parseOutputs('filename,'+field+'\nx.mov,MAYBE'), new RegExp(field))
  }
  assert.throws(() => parseOutputs('filename,shot_id\nx.mov,bad id'), /shot_id/)
})

test('errors do not echo paths, input values, unsupported characters or corrupted text', () => {
  for (const name of ['C:\\private\\x.mov','/private/x.mov','file:private.mov','..','private','\uFFFDprivate.mov',
    'private\u202e.mov','private\u0000.mov','private'+ 'a'.repeat(250) + '.mp4']) {
    assert.throws(() => parseOutputs('filename\n'+name), err =>
      err.message.startsWith('Line 2 ') && !err.message.includes('private'))
  }
  for (const id of ['A'.repeat(101),'.','../id','x\\y','x y','@private','-private','""']) {
    assert.throws(() => parsePlan('shot_id\n' + id), /Line 2 .*shot_id/)
  }
})

test('formula-like names are refused, and arbitrary report fields are neutralized', () => {
  for (const text of ['=A1','\t=1','  +1','-1','@evil','＋8','＝2','\u200B=1','\n@1']) {
    assert.throws(() => parseOutputs('filename\n"' + text + '.mov"'))
    assert.equal(parseCsv(toCSV([[text]]))[0][0], "'" + text)
  }
  assert.equal(parseCsv(toCSV([['正常 title - final.mp4']]))[0][0], '正常 title - final.mp4')
})

test('limits are based on UTF-8 bytes and nonblank data rows, excluding the header', () => {
  assert.equal(MAX_BYTES, 2*1024*1024)
  assert.equal(MAX_ROWS, 5000)
  assert.throws(() => parsePlan('字'.repeat(Math.ceil(MAX_BYTES / 3))), /2 MiB/)
  const raw = Array.from({length:MAX_ROWS}, (_, i) => 'S'+i).join('\n')
  assert.equal(parsePlan('shot_id\n' + raw).length, MAX_ROWS)
  assert.equal(parsePlan(raw).length, MAX_ROWS)
  assert.throws(() => parsePlan(raw + '\nmore'), /5,000/)
  assert.throws(() => parseOutputs('filename\n' + raw + '\nmore'), /5,000/)
  assert.throws(() => parseCsv(','.repeat(1000)), /Too many columns/)
})
