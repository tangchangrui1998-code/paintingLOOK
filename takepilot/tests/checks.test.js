import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {decisions, qualified, reconcile, reportCSV} from '../public/checks.js'
import {outputsCSV, parseCsv, parseOutputs, parsePlan, planCSV} from '../public/csv.js'
import {examplePlan, exampleOutputs} from '../public/check/sample.js'

const plan = (id='S03', extras={}) => ({id, seconds:6, sound:true, ...extras})
const file = (filename='S03.mp4', extras={}) => ({
  filename, shot:'', version:'final', review:'approved', seconds:6, sound:true, selected:false, ...extras,
})
const fixture = name => readFileSync(new URL(
  '../../opportunity-radar/research/2026-12-23-fieldwork/'+name, import.meta.url), 'utf8')

test('independent Night Shift exercise matches all decisions, selected files and extras in order', () => {
  const shots = parsePlan(fixture('sample/shot-list.csv'))
  const files = parseOutputs(fixture('sample/outputs.csv'))
  assert.deepEqual(parsePlan(examplePlan), shots)
  assert.deepEqual(parseOutputs(exampleOutputs), files)
  const expected = parseCsv(fixture('answer-key.csv')).slice(1).map(row => row.slice(0,3))
  assert.equal(shots.length, 20)
  assert.equal(files.length, 23)
  const rows = reconcile(shots, files)
  assert.equal(rows.filter(r => r.decision === 'ready').length, 13)
  assert.equal(rows.filter(r => r.plan && r.decision !== 'ready').length, 7)
  assert.equal(rows.filter(r => !r.plan).length, 1)
  assert.deepEqual(new Set(rows.map(r => r.decision)), new Set(Object.keys(decisions)))
  assert.deepEqual(rows.map(r => [r.id,r.decision,r.chosen?.filename ?? '']), expected)
  assert.equal(new Set(rows.flatMap(r => r.files)).size, 23)
  assert.ok(rows.every(r => r.reason && r.action))

  const [header, ...report] = parseCsv(reportCSV(rows))
  assert.deepEqual(header.slice(0,5), ['shot_id','decision','selected_or_candidate','reason','next_action'])
  assert.deepEqual(report.map(row => row.slice(0,3)), expected)
  const names = report.flatMap(row => JSON.parse(row[header.indexOf('filenames')]))
  assert.deepEqual(names.sort(), files.map(f => f.filename).sort())
  assert.equal(parseCsv(reportCSV(rows.filter(r => r.decision !== 'ready'))).length, 9)
})

test('exporting both reviewed inputs and reloading preserves corrections and the selected take', () => {
  const shots = parsePlan(examplePlan)
  const files = parseOutputs(exampleOutputs)
  const [preferred] = files.filter(f => f.filename.startsWith('S20_'))
  preferred.selected = true
  const extra = files.find(f => f.filename.startsWith('S030_'))
  extra.shot = 'S03'
  const edited = reconcile(shots,files)
  assert.equal(edited.length, 20)
  assert.equal(edited.filter(r => r.decision === 'ready').length, 15)
  assert.equal(edited[2].chosen, extra)
  assert.equal(edited[19].chosen, preferred)
  const restored = reconcile(parsePlan(planCSV(shots)),parseOutputs(outputsCSV(files)))
  assert.deepEqual(restored, edited)
  assert.equal(reportCSV(restored), reportCSV(edited))
})

test('only complete ID prefixes with allowed delimiters match and original input stays intact', () => {
  const shot = Object.freeze(plan())
  const names = ['S03.mp4','s03_0001.mov','S03.01.mkv','S03-t1.mp4','S03 v2.mp4','S03']
  const extras = ['S030_v1.mp4','S03a.mp4','prefix_S03.mp4','S030_v2.mp4']
  const files = [...names,...extras].map(name => Object.freeze(file(name)))
  const [row,...outside] = reconcile([shot], Object.freeze(files))
  assert.equal(row.plan, shot)
  assert.deepEqual(row.files.map(f => f.filename), names)
  assert.equal(row.files[2], files[2])
  assert.deepEqual(outside.map(r => r.files[0].filename), extras)
  assert.ok(outside.every(r => !r.plan && !r.chosen && r.decision === 'outside_plan'))
  assert.equal(outside[0].id, 'S030')
  assert.equal(reconcile([plan('S03.mp4')], [file()])[0].decision, 'unmatched')
})

test('ambiguous IDs require assignment and manual assignments override even an exact filename', () => {
  const shots = [plan(),plan('S03_B'),plan('S03_B.4')]
  const take = file('S03_B.4_0002.mov')
  for (const list of [shots, [...shots].reverse()]) {
    const rows = reconcile(list,[take])
    assert.ok(rows.slice(0,3).every(r => r.decision === 'unmatched'))
    assert.equal(rows[3].decision, 'outside_plan')
    assert.match(rows[3].reason, /Several/)
  }
  take.shot = 's03_b.4'
  const other = file('S03.mp4',{shot:'S03_B'})
  const stale = file('S03.mov',{shot:'NOT_IN_PLAN'})
  const rows = reconcile(shots,[take,other,stale])
  assert.equal(rows[0].decision, 'unmatched')
  assert.equal(rows[1].chosen, other)
  assert.equal(rows[2].chosen, take)
  assert.equal(rows[3].id, 'NOT_IN_PLAN')
  assert.equal(rows[3].decision, 'outside_plan')
})

test('Unicode IDs use canonical normalization and preserve the original spelling', () => {
  const name = '镜头.CAFÉ'
  const take = file('镜头.cafe\u0301_01.mp4')
  const [row] = reconcile([plan(name)], [take])
  assert.equal(row.id, name)
  assert.equal(row.chosen, take)
})

test('known duration and audio requirements need explicit evidence, even with an approved final', () => {
  for (const [patch,decision] of [
    [{}, 'ready'], [{seconds:5.99},'too_short'], [{sound:false},'missing_sound'],
    [{seconds:null},'pending_review'], [{sound:null},'pending_review'],
    [{review:'pending'},'pending_review'], [{review:'rejected'},'all_rejected'],
    [{review:'partial',seconds:7},'pending_review'], [{review:'partial',seconds:3},'too_short'],
    [{version:'preview'},'preview_only'], [{version:'unknown'},'pending_review'],
  ]) {
    const take = file('S03_approved_final.mp4', patch)
    const [row] = reconcile([plan()], [take])
    assert.equal(row.decision, decision, JSON.stringify(patch))
    assert.equal(qualified(row.plan, take), decision === 'ready')
  }
  for (const sound of [null,false]) {
    const shot = plan('S03',{seconds:null,sound})
    assert.equal(qualified(shot, file('S03.mp4',{seconds:null,sound:null})),true)
    assert.equal(qualified(shot, file('S03.mp4',{seconds:0,sound:false})),false)
    assert.equal(qualified(shot, file('S03.mp4',{review:'partial'})),false)
  }
})

test('no blind selection by numeric counter, order, length or a stale saved choice', () => {
  const shot = plan()
  const first = file('S03_0004.mp4')
  const second = file('S03_0005.mp4',{seconds:10})
  const rejected = file('S03_0006.mp4',{review:'rejected'})
  for (const files of [[first,second,rejected],[rejected,second,first]]) {
    const [row] = reconcile([shot],files)
    assert.equal(row.decision, 'choose_version')
    assert.equal(row.chosen, null)
  }
  first.selected = true
  const current = () => reconcile([shot],[first,second,rejected])[0]
  assert.equal(current().chosen, first)
  assert.equal(current().decision, 'ready')
  second.selected = true
  assert.equal(current().decision, 'choose_version')
  assert.equal(current().chosen, null)
  second.selected = false
  first.sound = false
  assert.equal(current().decision, 'pending_review')
  assert.equal(current().chosen, null)
  first.selected = false
  assert.equal(current().chosen, second)
  rejected.selected = true
  assert.equal(current().decision, 'pending_review')
  assert.equal(current().chosen, null)
})

test('mixed blockers stay available for review and a rejected take cannot hide a preview', () => {
  const short = file('S03_a.mp4',{seconds:2})
  const silent = file('S03_b.mp4',{sound:false})
  const preview = file('S03_c.mp4',{version:'preview'})
  const rejected = file('S03_d.mp4',{review:'rejected'})
  const [mixed] = reconcile([plan()],[short,silent,preview,rejected])
  assert.equal(mixed.decision, 'pending_review')
  assert.equal(mixed.chosen, null)
  assert.equal(mixed.files.length, 4)
  assert.equal(reconcile([plan()],[preview,rejected])[0].decision, 'preview_only')
  assert.equal(reconcile([plan()],[short,preview,rejected])[0].decision, 'too_short')
  assert.equal(reconcile([plan()],[silent,preview,rejected])[0].decision, 'missing_sound')
  assert.equal(reconcile([plan()],[])[0].decision, 'unmatched')
})

test('report keeps quoted filenames intact and neutralizes formula-like cell values', () => {
  const files = [file('S03_take,"cut".mov'), file('=1+2.mp4',{shot:'=1+2'})]
  const rows = reconcile([plan(),plan('=1+2')],files)
  const [header, first, last] = parseCsv(reportCSV(rows))
  assert.equal(first[2], files[0].filename)
  assert.deepEqual(JSON.parse(first[header.indexOf('filenames')]),[files[0].filename])
  assert.doesNotMatch(last[0], /^\s*[=+\-@]/)
  assert.doesNotMatch(last[2], /^\s*[=+\-@]/)
  assert.equal(parseCsv(reportCSV([])).length, 1)
})

test('a 5000-shot project retains plan order independent of output sorting', () => {
  const shots = Array.from({length:5000}, (_,i) => plan('C'+i))
  const files = shots.map(item => file(item.id+'_take1.mp4')).reverse()
  const rows = reconcile(shots,files)
  assert.equal(rows.length, 5000)
  assert.ok(rows.every((r,i) => r.plan === shots[i] && r.chosen === files[4999-i] && r.decision === 'ready'))
})
