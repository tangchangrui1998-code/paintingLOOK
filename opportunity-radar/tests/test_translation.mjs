// node --experimental-strip-types --test tests/test_translation.mjs
// The fake Translator below never downloads a model or opens a network connection.
import { afterEach, test } from 'node:test'
import assert from 'node:assert/strict'
import { createTranslations, english } from '../frontend/src/translation.ts'

const item = {
  id: 1, revision: 1, title: 'Missing video', excerpt: 'Check the output folder.',
  url: 'https://example.invalid/private', reviews: {user: {note: 'A private review'}},
  analysis: {summary: 'Private summary'}, intro_zh: '资料简介',
}
afterEach(() => { delete globalThis.Translator })

test('only English fields are selected, and duplicates are skipped', () => {
  assert.deepEqual(english({title:'批量导出视频', excerpt:'中文内容'}), {title:'', excerpt:''})
  assert.deepEqual(english({title:'导出失败', excerpt:item.excerpt}), {title:'', excerpt:item.excerpt})
  assert.deepEqual(english({title:item.title, excerpt:item.title}), {title:item.title, excerpt:''})
  assert.deepEqual(english({title:item.title, excerpt:''}), {title:item.title, excerpt:''})
})

test('one click, one shared translation, no notes, metadata or persistent storage', async t => {
  const seen = []
  let created = 0, signal
  t.mock.timers.enable({apis:['setTimeout']})
  globalThis.Translator = {
    async availability(pair) {
      assert.deepEqual(pair, {sourceLanguage:'en', targetLanguage:'zh'})
      return 'downloadable'
    },
    async create(options) {
      created++
      signal = options.signal
      const monitor = new EventTarget()
      options.monitor(monitor)
      monitor.dispatchEvent(Object.assign(new Event('downloadprogress'), {loaded:.65}))
      assert.equal(service.progress.value, '语言包 65%')
      return {async translate(text) { seen.push(text); return '中译 ' + text }}
    },
  }
  const service = createTranslations()
  assert.equal(created, 0)
  await Promise.all([service.toggle(item), service.toggle({...item})])
  assert.equal(service.progress.value, '')
  assert.deepEqual(seen, [item.title, item.excerpt])
  assert.equal(service.read(item).result.title, '中译 Missing video')
  await service.toggle(item)
  assert.equal(service.read(item).visible, false)
  await service.toggle(item)
  assert.equal(service.read(item).visible, true)
  assert.equal(seen.length, 2)
  t.mock.timers.tick(100000)
  assert.equal(signal.aborted, false)
  const newer = {...item, revision:2, title:'Updated video', excerpt:''}
  assert.equal(service.read(newer), undefined)
  await service.toggle(newer)
  assert.equal(service.read(newer).result.title, '中译 Updated video')
  assert.equal(created, 1)
})

test('a slow request cannot replace a later version or a different item', async () => {
  let resolve
  const delayed = new Promise(done => { resolve = done })
  globalThis.Translator = {
    availability: async () => 'available',
    create: async () => ({translate: async text => text === item.title ? delayed : '新版'}),
  }
  const service = createTranslations()
  const old = service.toggle(item)
  const other = {...item,id:2,title:'Second file',excerpt:''}
  const next = {...other,id:1,revision:2}
  await Promise.all([service.toggle(other), service.toggle(next)])
  resolve('旧版')
  await old
  assert.equal(service.read(item).result.title, '旧版')
  assert.equal(service.read(other).result.title, '新版')
  assert.equal(service.read(next).result.title, '新版')
})

test('unsupported browser and download errors allow retry without showing raw errors', async () => {
  const service = createTranslations()
  await service.toggle(item)
  assert.match(service.read(item).error, /不支持/)
  globalThis.Translator = {availability:async () => 'unavailable'}
  await service.toggle(item)
  assert.match(service.read(item).error, /不支持/)
  globalThis.Translator = {
    availability:async () => 'downloadable',
    create:async () => { throw Error('private error') },
  }
  await service.toggle(item)
  assert.doesNotMatch(service.read(item).error, /private/)
  globalThis.Translator.create = async () => ({translate:async () => '已恢复'})
  await service.toggle(item)
  assert.equal(service.read(item).result.excerpt, '已恢复')
})
