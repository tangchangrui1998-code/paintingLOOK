import {test} from 'node:test'
import assert from 'node:assert/strict'
import {MAX_BYTES, MAX_ROWS, parsePlan, parseOutputs} from '../public/csv.js'
import {reconcile} from '../public/checks.js'
import {MAX_PROJECT_BYTES, projectJSON, parseProject} from '../public/check/project.js'

const plan = parsePlan('shot_id,min_continuous_seconds,sound_required\nS01,3.125,yes\n镜头02,,no')
const outputs = parseOutputs([
  'filename,version,review,usable_continuous_seconds,sound,shot_id,selected',
  'S01_take3.mp4,final,approved,4,yes,,no',
  '"old, ""moon"".mp4",final,approved,3.125,yes,S01,yes',
  '镜头02.mov,preview,partial,0,no,,'
].join('\n'))
const encoded = projectJSON({plan, outputs})
const project = JSON.parse(encoded)

test('sample projects stay separate from user batches without changing the original format',()=>{
  const sample = parseProject(projectJSON({plan,outputs}, true))
  assert.deepEqual(sample,{plan,outputs,sample:true})
  assert.equal(parseProject(encoded).sample,undefined)
  for(const patch of [{sample:'true'},{sample:false},{sample:true,extra:'no'}]){
    assert.throws(()=>parseProject(JSON.stringify({...project,...patch})))
  }
})

test('a saved project restores the exact pick, manual assignment and review notes', () => {
  const restored = parseProject('\uFEFF'+encoded)
  assert.deepEqual(restored, {plan, outputs})
  assert.equal(reconcile(restored.plan, restored.outputs)[0].chosen.filename, 'old, "moon".mp4')
  assert.equal(projectJSON(restored), encoded)
  assert.deepEqual(parseProject(projectJSON({plan,outputs:[]})), {plan,outputs:[]})
})

test('measured, unavailable and unprobed clips keep distinct states across a project round trip', () => {
  const clips = [{...outputs[0],duration:4.875},{...outputs[1],duration:null},outputs[2]]
  const text = projectJSON({plan,outputs:clips})
  const restored = parseProject(text)
  assert.deepEqual(restored.outputs, clips)
  assert.equal(restored.outputs[0].seconds, 4)
  assert.equal(restored.outputs[1].selected, true)
  assert.throws(()=>parseProject(JSON.stringify({...project,outputsCSV:'filename,clip_seconds\nx.mov,0'})), /clip_seconds/)
})

test('a project includes only review tables, even with attached file or UI objects', () => {
  const privateState = {path:'/private/test', reviewer:'private reviewer', file:{data:'private bytes'}}
  privateState.file.self = privateState.file
  assert.equal(projectJSON({
    ...privateState, plan:plan.map(p=>({...p,...privateState})), outputs:outputs.map(o=>({...o,...privateState}))
  }), encoded)
})

test('reading an incomplete, unrelated or unsupported project fails without echoing the input', () => {
  for (const text of [null, '', 'null', '[]', '{"private":', '42', 'filename\na.mp4',
    ...[{format:'Other'}, {version:2}, {version:'1'}, {planCSV:undefined}, {outputsCSV:[]},
      {private:'private data'}, {planCSV:'shot_id'}, {outputsCSV:'filename\nprivate/path.mov'},
      {outputsCSV:'filename\n＝private.mp4'}, {outputsCSV:'filename,selected\nx.mov,private'},
      {outputsCSV:'filename\na.mov\nA.MOV'}, {planCSV:'S01\ns01'}]
      .map(changes=>JSON.stringify({...project,...changes}))]) {
    assert.throws(()=>parseProject(text), e=>!!e.message && !e.message.includes('private'))
  }
})

test('saving does not silently rename files, approve malformed rows or drop duplicates', () => {
  for (const bad of [[{filename:'=1.mp4'}], [{filename:'bad/path.mp4'}], [...outputs, outputs[0]],
    [{...outputs[0], selected:'no'}], [{...outputs[0], review:'maybe'}]]) {
    assert.throws(()=>projectJSON({plan,outputs:bad}))
  }
  assert.throws(()=>projectJSON({plan:[],outputs}))
})

test('project limits include UTF-8 bytes and the fully expanded CSV after import', () => {
  assert.throws(()=>parseProject('月'.repeat(MAX_PROJECT_BYTES/3+1)), /8 MiB/)
  assert.throws(()=>parseProject(JSON.stringify({...project, planCSV:'x'.repeat(MAX_BYTES+1)})), /2 MiB/)
  const names = Array.from({length:MAX_ROWS}, (_,i)=>'月'.repeat(135)+i+'.mp4').join('\n')
  assert.ok(Buffer.byteLength(names) < MAX_BYTES)
  assert.throws(()=>parseProject(JSON.stringify({...project, outputsCSV:names})), /2 MiB/)
  assert.throws(()=>projectJSON({plan,outputs:Array(MAX_ROWS+1).fill(outputs[0])}), /5,000/)
})
