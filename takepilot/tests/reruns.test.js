import {test} from 'node:test'
import assert from 'node:assert/strict'
import {MAX_ROWS, parseOutputs, parseCsv, parsePlan} from '../public/csv.js'
import {reconcile, reportCSV} from '../public/checks.js'
import {prepareRerun} from '../public/check/reruns.js'

test('append preserves manual assignments, reviews, picks and absent files, even for a conflicting input CSV', ()=>{
  const plan = parsePlan('S01\nS02')
  const prior = parseOutputs('filename,shot_id,version,review,selected\nÉ.mov,S01,final,approved,yes\nS02.mp4,,final,approved,')
  const snapshot = structuredClone(prior)
  const more = parseOutputs('filename,shot_id,version,review,selected\nE\u0301.MOV,S02,preview,rejected,no\nS01_new.mov,,final,approved,yes')
  const {outputs,added,skipped} = prepareRerun(prior).preview(more)
  assert.equal(skipped,1)
  assert.deepEqual([...added],['S01_new.mov'])
  assert.deepEqual(prior,snapshot)
  assert.deepEqual(outputs.slice(0,2),snapshot)
  assert.equal(outputs[2].review,'pending')
  assert.equal(outputs[2].selected,false)
  assert.deepEqual(reconcile(plan,outputs).map(r=>r.chosen.filename),['É.mov','S02.mp4'])
  assert.equal(prepareRerun(outputs).preview(more).added.size,0)
})

test('the combined batch must remain exportable, with no mutation on failure', ()=>{
  const full = Array.from({length:MAX_ROWS}, (_,i)=>({filename:'S'+i+'.mov'}))
  const fresh = parseOutputs('extra.mov')
  assert.throws(()=>prepareRerun(full).preview(fresh),/5,000/)
  const large = full.slice(0,-1).map(f=>({filename:'月'.repeat(155)+f.filename}))
  assert.throws(()=>prepareRerun(large).preview(fresh),/2 MiB/)
  assert.equal(large.length,MAX_ROWS-1)
})

test('total clip length can rule out a take but cannot certify usable seconds or silently replace a pick', ()=>{
  const plan = parsePlan('shot_id,min_continuous_seconds\nS01,4')
  const [file] = parseOutputs('filename,version,review,clip_seconds\nS01.mp4,final,approved,4')
  const row = patch=>reconcile(plan,[{...file,...patch}])[0]
  assert.equal(row({}).decision,'pending_review')
  assert.equal(row({seconds:4}).decision,'ready')
  assert.equal(row({seconds:4.001}).decision,'pending_review')
  assert.equal(row({duration:3.999}).decision,'too_short')
  assert.equal(row({duration:null}).decision,'pending_review')
  assert.equal(row({duration:null,seconds:4}).decision,'ready')
  const [conflict] = reconcile(plan,[{...file,selected:true,seconds:5},{...file,filename:'S01_b.mov',seconds:4}])
  assert.equal(conflict.decision,'pending_review')
  assert.equal(conflict.chosen,null)
  const [columns,report] = parseCsv(reportCSV([row({seconds:4,duration:8})]))
  assert.equal(report[columns.indexOf('clip_seconds')],'8')
  assert.equal(report[columns.indexOf('usable_continuous_seconds')],'4')
})
