import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {inspectFile} from '../public/check/integrity.js'
import {checkClips} from '../public/check/media.js'
import {prepareRerun,keepChecks} from '../public/check/reruns.js'
import {parseOutputs,parsePlan,outputsCSV,parseCsv} from '../public/csv.js'
import {projectJSON,parseProject} from '../public/check/project.js'
import {reconcile,reportCSV,qualified,durationWarnings} from '../public/checks.js'

const bytes = name=>readFileSync(new URL('../public/umbra/'+name+'.mp4',import.meta.url))
const clip = (data,name='S01_A.mp4')=>new File([data],name,{type:'video/mp4',lastModified:42})
const sha = data=>createHash('sha256').update(data).digest()
const first = bytes('moon-a')
const baseline = 'sha256-'+sha(first).toString('hex')
const plan = parsePlan('shot_id,min_continuous_seconds,sound_required\nS01,4,yes')
const reviewed = parseOutputs('filename,version,review,usable_continuous_seconds,sound,selected,clip_seconds\nS01_A.mp4,final,approved,4,yes,yes,4\nS01_B.mp4,final,approved,4,yes,no,4')
reviewed[0].fingerprint = baseline
const incoming = {...parseOutputs('S01_A.mp4')[0],duration:4,fingerprint:'sha256-'+sha(bytes('moon-b')).toString('hex')}
const decision = files=>reconcile(plan,files)[0]

test('identity covers interior bytes even with the same name, timestamp, length and duration',async ()=>{
  const other = Buffer.from(first)
  other[other.length>>1] ^= 1
  assert.deepEqual(await inspectFile(clip(first)),{fingerprint:baseline})
  assert.deepEqual(await inspectFile(clip(first,'other.mp4')),{fingerprint:baseline})
  assert.notEqual((await inspectFile(clip(other))).fingerprint,baseline)
  // No document exists here. A duplicate must not need a new metadata probe.
  assert.deepEqual(await checkClips([clip(first)],{existing:()=>reviewed[0]}),[{fingerprint:baseline,duration:4}])
})

test('larger files use bounded block reads and include the last partial block',async ()=>{
  const data = bytes('umbra'), block = 8*1024*1024
  assert.ok(data.length>block && data.length<block*2)
  const source = clip(data)
  const file = {size:source.size,slice(start,end){
    assert.ok(end-start<=block && end<=source.size)
    return source.slice(start,end)
  }}
  const expected = sha(Buffer.concat([sha(data.subarray(0,block)),sha(data.subarray(block))]))
  assert.deepEqual(await inspectFile(file),{fingerprint:'blocks8-'+expected.toString('hex')})
  data[data.length-1] ^= 1
  assert.notEqual((await inspectFile(clip(data))).fingerprint,'blocks8-'+expected.toString('hex'))
})

test('missing media is blocked even if the header duration and sample tables survive',async ()=>{
  const mdat = first.indexOf('mdat')-4
  assert.ok(mdat>first.indexOf('moov'))
  for (const n of [0,16,mdat,mdat+4,Math.floor(first.length/2),first.length-1]) {
    const cut = Buffer.from(first.subarray(0,n))
    const [result] = await checkClips([clip(cut)])
    assert.equal(result.mediaIssue,'truncated')
    assert.equal(result.duration,null)
    if (n>mdat+8) {
      for (const length of [0,n-mdat]) {
        cut.writeUInt32BE(length,mdat)
        assert.equal((await inspectFile(clip(cut))).mediaIssue,'truncated')
      }
    }
  }
  const zero = Buffer.from(first)
  zero.writeUInt32BE(0,mdat)
  assert.equal((await inspectFile(clip(zero))).mediaIssue,undefined)
})

test('64-bit MP4 box lengths, AVI lengths and unknown layouts have distinct outcomes',async ()=>{
  const mp4 = Buffer.from('000000086d6f6f76000000016d6461740000000000000011aa','hex')
  assert.equal((await inspectFile(clip(mp4))).mediaIssue,undefined)
  for (const n of [18,24]) assert.equal((await inspectFile(clip(mp4.subarray(0,n)))).mediaIssue,'truncated')
  mp4.writeBigUInt64BE(2n**60n,16)
  assert.equal((await inspectFile(clip(mp4))).mediaIssue,'truncated')
  assert.equal((await inspectFile(clip(Buffer.from('RIFFxxxxAVI ')))).mediaIssue,'truncated')
  assert.equal((await inspectFile(clip(Buffer.from('unknown video format')))).mediaIssue,undefined)
})

test('an unfinished MP4 fragment or WebM segment cannot masquerade as a complete video',async ()=>{
  const fragment = Buffer.from('000000086d6f6f76000000096d646174aa000000086d6f6f66000000096d646174bb','hex')
  const webm = Buffer.from('1a45dfa3801853806701000000000000061f43b67581ff','hex')
  const live = Buffer.from('1a45dfa38018538067ff1f43b67581ff','hex')
  for (const data of [fragment,webm,live]) {
    assert.equal((await inspectFile(clip(data))).mediaIssue,undefined)
    assert.equal((await inspectFile(clip(data.subarray(0,-1)))).mediaIssue,'truncated')
  }
  assert.equal((await inspectFile(clip(fragment.subarray(0,-9)))).mediaIssue,'truncated')
})

test('abort or a failed read cannot approve a partial comparison or publish late progress',async ()=>{
  const c = new AbortController()
  const interrupted = {size:1,slice:()=>({arrayBuffer(){c.abort();return new ArrayBuffer(1)}})}
  await assert.rejects(checkClips([interrupted],{signal:c.signal,onProgress:assert.fail}),{name:'AbortError'})
  const short = {size:4,slice:()=>new Blob(['A'])}
  await assert.rejects(checkClips([short],{onProgress:assert.fail}),/Could not finish/)
  await assert.rejects(inspectFile({size:4,slice(){throw Error('private path')}}),e=>!e.message.includes('private'))
})

test('replacement clears stale fields and cannot silently promote the other final',()=>{
  const original = structuredClone(reviewed)
  const update = prepareRerun(reviewed,plan)
  const {outputs,replaced,added,skipped} = update.preview([{...incoming,filename:'s01_a.MP4',selected:true,review:'approved'}])
  assert.deepEqual(reviewed,original)
  assert.equal(added.size+skipped,0)
  assert.equal(replaced.length,1)
  assert.equal(replaced[0].reason,'changed')
  assert.deepEqual(outputs[0],{...incoming,filename:'s01_a.MP4',hold:'changed'})
  assert.equal(outputs[1],reviewed[1])
  assert.equal(decision(outputs).decision,'pending_review')
  assert.equal(decision(outputs).chosen,null)
  assert.equal(decision([outputs[0],{...outputs[1],selected:true}]).chosen.filename,'S01_B.mp4')
  assert.equal(prepareRerun(outputs,plan).preview([incoming]).skipped,1)
  assert.equal(prepareRerun(outputs,plan).preview([incoming]).outputs[0].hold,'changed')
  const restored = parseProject(projectJSON({plan,outputs})).outputs
  assert.deepEqual(restored,outputs)
  assert.equal(decision(restored).decision,'pending_review')
  assert.equal(parseCsv(reportCSV([decision(restored)]))[1][2],'')
})

test('unverifiable legacy identities cannot inherit a review, while plain lists and identical checks preserve picks',()=>{
  const prior = [{...reviewed[0],shot:'S01',fingerprint:undefined},reviewed[1]]
  const {outputs,replaced} = prepareRerun(prior,plan).preview([incoming])
  assert.equal(replaced[0].reason,'unverified')
  assert.equal(outputs[0].shot,'S01')
  assert.equal(outputs[0].hold,'unverified')
  assert.equal(decision(outputs).decision,'pending_review')
  assert.equal(prepareRerun(reviewed,plan).preview([{...incoming,fingerprint:baseline}]).outputs[0],reviewed[0])
  assert.equal(prepareRerun(reviewed,plan).preview(parseOutputs('S01_A.mp4')).namesOnly,1)
  const auto = [{...reviewed[0],selected:false}]
  assert.equal(prepareRerun(auto,plan).preview([incoming]).outputs[0].hold,'changed')
  const alternate = prepareRerun(reviewed,plan).preview([{...incoming,filename:'S01_B.mp4'}]).outputs
  assert.equal(decision(alternate).chosen,reviewed[0])
  assert.equal(alternate[1].hold,'candidate')
  assert.throws(()=>keepChecks(alternate,reviewed),/blocked/)
})

test('known missing bytes trump manual timing and survive CSV, assignment, project and repeat import',()=>{
  const broken = {...incoming,mediaIssue:'truncated',duration:null}
  const manual = {...broken,version:'final',review:'approved',sound:true,seconds:4}
  assert.equal(qualified(plan[0],manual),false)
  assert.equal(decision([manual]).decision,'pending_review')
  assert.match(decision([manual]).reason,/Incomplete/)
  assert.equal(decision([manual]).chosen,null)
  assert.equal(durationWarnings(decision([manual]))[0].file,manual)
  const {outputs} = prepareRerun(reviewed,plan).preview([broken])
  assert.deepEqual(parseOutputs(outputsCSV(outputs)),outputs)
  assert.deepEqual(parseProject(projectJSON({plan,outputs})).outputs,outputs)
  assert.equal(prepareRerun(outputs,plan).preview([incoming]).outputs[0].mediaIssue,'truncated')
  assert.throws(()=>keepChecks(outputs,reviewed),/different video|blocked/)
  assert.throws(()=>keepChecks(outputs,[{...reviewed[0],fingerprint:undefined}]),/blocked/)
  assert.throws(()=>parseOutputs(outputsCSV([manual])),/blocked/)
  assert.throws(()=>parseOutputs('filename,media_issue\nS01.mp4,bad'),/media_issue/)
  assert.throws(()=>parseOutputs('filename,file_fingerprint\nS01.mp4,not-a-hash'),/file_fingerprint/)
  assert.throws(()=>parseOutputs('filename,review_hold\nS01.mp4,ready'),/review_hold/)
})

test('appending a prior CSV with fingerprints cannot clear a damaged file or replace a checked pick',()=>{
  const broken = {...incoming,mediaIssue:'truncated',duration:null}
  const {outputs} = prepareRerun(reviewed,plan).preview([broken])
  const stale = parseOutputs(outputsCSV([...reviewed,{...incoming,filename:'S01_C.mp4'}]))
  const proposed = prepareRerun(outputs,plan).preview(stale,{listOnly:true})
  assert.equal(proposed.replaced.length,0)
  assert.equal(proposed.namesOnly,2)
  assert.deepEqual(proposed.outputs.slice(0,2),outputs)
  assert.equal(proposed.outputs[0].mediaIssue,'truncated')
  assert.equal(proposed.outputs[0].hold,'changed')
  assert.equal(proposed.outputs[2].filename,'S01_C.mp4')
  assert.equal(decision(proposed.outputs).decision,'pending_review')
  const good = prepareRerun(reviewed,plan).preview(parseOutputs(outputsCSV(outputs)),{listOnly:true})
  assert.equal(good.replaced.length,0)
  assert.deepEqual(good.outputs,reviewed)
})

test('replacing inputs with unchecked videos cannot erase known damage or a replacement hold',()=>{
  const unchecked = parseOutputs('s01_a.MP4')
  const repaired = [{...incoming,fingerprint:baseline}]
  for (const blocked of [{...incoming,mediaIssue:'truncated',duration:null},{...incoming,hold:'changed'}]) {
    assert.throws(()=>keepChecks([blocked],unchecked,{videos:true}),/local checks/)
    assert.deepEqual(keepChecks([blocked],repaired,{videos:true}),repaired)
    const other = parseOutputs('S01_D.mp4')
    assert.deepEqual(keepChecks([blocked],other,{videos:true}),other)
  }
  assert.deepEqual(keepChecks(reviewed,unchecked,{videos:true}),unchecked)
})
