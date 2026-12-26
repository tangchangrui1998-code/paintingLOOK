import {test} from 'node:test'
import assert from 'node:assert/strict'
import {compare,plan,reviewFixture,addedRenders,mediaExpectations,verifyMedia} from '../adapters/reel-review.mjs'
import {createHash} from 'node:crypto'
import {writeFile} from 'node:fs/promises'
import {join} from 'node:path'
import {withScratch} from '../lib/fixtures.mjs'
import {makeDataset} from '../lib/dataset.mjs'

const source = {id:'test',seconds:4,extension:'mp4'}
const entries = [
  {kind:'video',seconds:4,name:'S0001_T01,night.mp4'},
  {kind:'video',seconds:4,name:'S0001_T02.mp4'},
  {kind:'empty',seconds:null,name:'S0002_T01.mp4'}
]
const {picks} = reviewFixture(entries)
const columns = ['filename','version','review','selected','clip_seconds','shot_id','sound','usable_continuous_seconds']
const csv = [
  columns,
  ['S0001_T01,night.mp4','final','approved','yes','4','','',''],
  ['S0001_T02.mp4','final','approved','no','4','','',''],
  ['S0002_T01.mp4','unknown','pending','no','unavailable','','','']
].map(row=>row.map(cell=>'"'+cell+'"').join(',')).join('\r\n')

test('independent media checks reject missing fingerprints, wrong boundaries and leftover holds',async ()=>{
  await withScratch(async dir=>{
    const path = join(dir,'clip.mp4')
    const bytes = Buffer.from('000000206674797069736f6d00000200','hex')
    await writeFile(path,bytes)
    const expected = await mediaExpectations([{kind:'truncated',name:'clip.mp4',source:'test'}],[path])
    const id = 'sha256-'+createHash('sha256').update(bytes).digest('hex')
    const report = '"filename","file_fingerprint","media_issue","review_hold"\n"clip.mp4","'+id+'","truncated",""'
    verifyMedia(report,expected,assert.fail)
    for (const bad of [report.replace(id,''),report.replace('truncated',''),report+'\n"clip.mp4","","",""',
      report.replace(/""$/,'"changed"')]) {
      const errors = []
      verifyMedia(bad,expected,e=>errors.push(e))
      assert.ok(errors.length)
    }
  })
})

test('a missing duration differs from a failed probe and a changed pick must be reported',()=>{
  assert.equal(plan(entries),'shot_id\nS0001\nS0002')
  assert.deepEqual([...picks],[['S0001','S0001_T01,night.mp4']])
  assert.deepEqual(compare(csv,entries,picks),{matched:3,unexpected:0,keptPicks:1,newFiles:0,failures:[]})
  assert.equal(compare(csv.replace('unavailable',''),entries,picks).unexpected,1)
  assert.equal(compare(csv.replace('"4"','"5"'),entries,picks).unexpected,1)
  for (const text of [csv.replace('yes','no'),csv.replace('approved','pending'),csv.replace('T02','T01,night')]) {
    assert.ok(compare(text,entries,picks).failures.length)
  }
  assert.throws(()=>compare('not a report',entries,picks))
  assert.ok(compare(csv,entries,picks,addedRenders(entries,source)).failures.length)
  assert.ok(compare(csv,entries).failures.length)
})

test('reruns never exceed the current product limit or select more than 20 new shots',()=>{
  for (const count of [1,12,100,4999,5000]) {
    const {entries} = makeDataset({count,sources:[source]})
    const extra = addedRenders(entries,source)
    assert.equal(extra.length,Math.min(Math.ceil(count/4),20,5000-count))
    assert.equal(new Set([...entries,...extra].map(f=>f.name)).size,count+extra.length)
  }
})
