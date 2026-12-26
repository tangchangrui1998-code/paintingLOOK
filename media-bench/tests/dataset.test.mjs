import {test} from 'node:test'
import assert from 'node:assert/strict'
import {makeDataset} from '../lib/dataset.mjs'

const sources = [
  {id:'moon-a', extension:'mp4', seconds:4},
  {id:'example_2', extension:'webm', seconds:3.375}
]
const make = options => makeDataset({sources, ...options})

test('v1 defaults produce reproducible entries and stable fault locations', () => {
  const dataset = make()
  assert.deepEqual(dataset, make({seed:42, count:100, badPercent:5}))
  assert.equal(dataset.version, 1)
  assert.equal(dataset.entries.length, 100)
  const faults = entries => entries.map((e,i) => [i,e.kind]).filter(([,kind]) => kind !== 'video')
  assert.deepEqual(faults(dataset.entries), [
    [9,'text'], [24,'empty'], [25,'empty'], [40,'text'], [58,'truncated']
  ])
  assert.notDeepEqual(faults(dataset.entries), faults(make({seed:43}).entries))
  const increased = make({badPercent:20})
  for (const [i] of faults(dataset.entries)) assert.deepEqual(increased.entries[i], dataset.entries[i])
})

test('names are unique, path-free and preserve shot and take prefixes at full size', () => {
  const {entries} = make({count:5000, seed:2147483647, badPercent:0})
  const names = entries.map(e => e.name)
  assert.equal(new Set(names.map(name => name.normalize('NFC').toLowerCase())).size, 5000)
  assert.deepEqual(names.slice(0,4), ['S0001_T01.mp4','S0001_T02.webm','S0001_T03.mp4','S0001_T04.webm'])
  for (const marker of ['镜头',' ',',']) assert.ok(names.some(name => name.includes(marker)))
  assert.ok(names.some(name => name.length > 200))
  for (const [i, entry] of entries.entries()) {
    const {id, seconds, extension} = sources[i % sources.length]
    assert.equal(entry.kind, 'video')
    assert.equal(entry.source, id)
    assert.equal(entry.seconds, seconds)
    assert.ok(entry.name.startsWith('S'+String(1+Math.floor(i/4)).padStart(4,'0')+'_T0'+(1+i%4)))
    assert.ok(entry.name.endsWith('.'+extension))
    assert.ok(Buffer.byteLength(entry.name) <= 255)
    assert.doesNotMatch(entry.name, /[\\/:]/)
  }
})

test('fault counts round once, even for tiny or entirely invalid batches', () => {
  for (const [count, badPercent] of [[1,49],[1,50],[3,100],[120,17],[5000,100]]) {
    const {entries} = make({count, seed:0, badPercent})
    const bad = entries.filter(e => e.kind !== 'video')
    assert.equal(bad.length, Math.round(count * badPercent / 100))
    for (const [n,kind] of ['empty','text','truncated'].entries()) {
      assert.equal(bad.filter(e => e.kind === kind).length, Math.floor((bad.length+2-n)/3))
    }
    for (const [i,e] of entries.entries()) {
      if (e.kind === 'video') continue
      assert.equal(e.seconds, null)
      assert.equal(e.source, e.kind === 'truncated' ? sources[i % sources.length].id : null)
    }
  }
})

test('rejects out-of-range numbers, unstable IDs and unsafe extensions', () => {
  for (const [field, upper, lower] of [['seed',2147483647,0],['count',5000,1],['badPercent',100,0]]) {
    for (const v of [lower-1, upper+1, '5', 1.5, Infinity, NaN, null]) {
      assert.throws(() => make({[field]:v}), RangeError)
    }
  }
  for (const invalid of [null, [], [null], [sources[0], sources[0]]]) {
    assert.throws(() => makeDataset({sources:invalid}), TypeError)
  }
  for (const [field, invalid] of Object.entries({
    id:['','./dir','abc/def','D:\\clip',null,123,'a'.repeat(65)],
    extension:['','../mp4','.mp4','MP4','mp4?key',123],
    seconds:[0,-1,'4',NaN,Infinity]
  })) {
    for (const value of invalid) {
      assert.throws(() => make({sources:[{...sources[0], [field]:value}]}), TypeError)
    }
  }
})
