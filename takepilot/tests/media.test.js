import {test} from 'node:test'
import assert from 'node:assert/strict'
import {getEventListeners} from 'node:events'
import {readDurations} from '../public/check/media.js'

// Only expose metadata events and object URLs. No playback or File readers.
function browser(t) {
  const urls = new Map(), timers = new Map(), videos = []
  let issued = 0
  t.mock.method(URL, 'createObjectURL', file => {
    if (file.failURL) throw Error('Unsupported file')
    const url = 'blob:test-' + (++issued)
    urls.set(url, file)
    return url
  })
  t.mock.method(URL, 'revokeObjectURL', url => assert.ok(urls.delete(url)))
  t.mock.method(globalThis, 'setTimeout', (fn, ms) => {
    assert.ok(ms > 0 && ms <= 30000)
    timers.set(fn, ms)
    return fn
  })
  t.mock.method(globalThis, 'clearTimeout', fn => timers.delete(fn))
  globalThis.document = {
    createElement(tag) {
      assert.equal(tag, 'video')
      const video = {
        videoWidth:1280, videoHeight:720,
        set src(url) {
          this.file = urls.get(url)
          if (this.file.failSrc) throw Error('Unsupported URL')
        },
        removeAttribute(key) { assert.equal(key, 'src') },
        load() { this.released = true },
      }
      videos.push(video)
      return video
    },
  }
  t.after(() => {
    delete globalThis.document
    assert.equal(urls.size, 0)
    assert.equal(timers.size, 0)
    for (const video of videos) {
      assert.equal(video.preload, 'metadata')
      assert.equal(video.onloadedmetadata, null)
      assert.equal(video.onerror, null)
      if (video.file) assert.equal(video.released, true)
    }
  })
  return {videos, urls, timers}
}

const tick = () => new Promise(resolve => setImmediate(resolve))
const clips = n => Array.from({length:n}, (_, i) => ({size:42, name:'shot'+i+'.mp4'}))

test('out-of-order reads retain input order and bound the number of open clips', async t => {
  const {videos, urls} = browser(t)
  const files = clips(21)
  const progress = []
  const result = readDurations(files, {onProgress:(n,total) => progress.push([n,total])})
  assert.equal(videos.length, 4)
  for (let n = 0; n < files.length; n++) {
    assert.ok(urls.size <= 4)
    const video = videos.findLast(v => !v.released)
    video.duration = files.indexOf(video.file) + 0.1236
    video.onloadedmetadata()
    await tick()
  }
  assert.deepEqual(await result, files.map((_,i) => i + 0.124))
  assert.deepEqual(progress, files.map((_,i) => [i+1,files.length]))
})

test('empty, unsupported, timed out, audio-only and invalid reads are unknown', async t => {
  const {videos, timers} = browser(t)
  const values = [0, -1, NaN, Infinity, 86400.0001, 0.0004, 86400, 0.001]
  const result = readDurations([
    {size:0}, {size:7,failURL:true}, {size:7,failSrc:true}, ...clips(3+values.length)
  ])
  await tick()
  const [bad, hung, audio] = videos.filter(v => v.file && !v.released)
  bad.onerror()
  assert.ok(!hung.released)
  timers.keys().next().value()
  assert.ok(hung.released)
  audio.duration = 2
  audio.videoWidth = 0
  audio.onloadedmetadata()
  for (const value of values) {
    await tick()
    const video = videos.find(v => v.file && !v.released)
    video.duration = value
    video.onloadedmetadata()
  }
  assert.deepEqual(await result, [...Array(12).fill(null), 86400, 0.001])
  assert.deepEqual(await readDurations([]), [])
})

test('abort discards progress, frees active clips and does not start queued work', async t => {
  const {videos, urls} = browser(t)
  const controller = new AbortController()
  const {signal} = controller
  const result = readDurations(clips(100), {signal,onProgress:assert.fail})
  videos[1].duration = 5
  videos[1].onloadedmetadata()
  controller.abort('user canceled')
  assert.equal(urls.size, 0)
  await assert.rejects(result, {name:'AbortError'})
  await assert.rejects(readDurations(clips(1), {signal}), {name:'AbortError'})
  assert.equal(videos.length, 4)
  assert.deepEqual(getEventListeners(signal,'abort'), [])
})

test('a progress handler failure also cleans up concurrent probes', async t => {
  const {videos} = browser(t)
  const result = readDurations(clips(10), {onProgress(){throw Error('handler failed')}})
  videos[0].onerror()
  await assert.rejects(result, /handler failed/)
  assert.equal(videos.length, 4)
})
