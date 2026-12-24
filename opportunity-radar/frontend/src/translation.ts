import { ref, shallowReactive } from 'vue'
import type { Observation } from './api'

type Source = Pick<Observation, 'id' | 'revision' | 'title' | 'excerpt'>
type Text = Pick<Source, 'title' | 'excerpt'>
type Entry = { pending: true } | { error: string } | { result: Text; visible: boolean }
type Engine = { translate(text: string, options: {signal: AbortSignal}): Promise<string> }
const pair = {sourceLanguage: 'en', targetLanguage: 'zh'}
interface BrowserTranslator {
  availability(options: typeof pair): Promise<string>
  create(options: typeof pair & {
    signal: AbortSignal
    monitor: (monitor: EventTarget) => void
  }): Promise<Engine>
}

// Only the displayed source text is eligible. Never pass the observation object to an engine.
export function english(item: Text): Text {
  function field(text: string) {
    const value = text.trim()
    const letters = value.match(/[a-z]/gi)?.length || 0
    const han = value.match(/\p{Script=Han}/gu)?.length || 0
    return letters >= 2 && letters > han * 2 ? value : ''
  }
  const title = field(item.title)
  const excerpt = field(item.excerpt)
  return {title, excerpt: excerpt === title ? '' : excerpt}
}

export function createTranslations() {
  const entries = shallowReactive(new Map<string, Entry>())
  const progress = ref('')
  let engine: Promise<Engine> | undefined
  const key = ({id, revision}: Source) => id + '/' + revision
  const read = (item: Source) => entries.get(key(item))

  async function prepare() {
    const api = (globalThis as {Translator?: BrowserTranslator}).Translator
    if (!api || await api.availability(pair) === 'unavailable') {
      throw new DOMException('Unavailable', 'NotSupportedError')
    }
    // Aborting after creation would also destroy the shared translator.
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 90000)
    try {
      return await api.create({...pair, signal: controller.signal, monitor(monitor) {
        monitor.addEventListener('downloadprogress', event => {
          const percent = Math.round((event as ProgressEvent).loaded * 100)
          progress.value = percent < 100 ? '语言包 ' + percent + '%' : '正在准备…'
        })
      }})
    } finally {
      clearTimeout(timer)
      progress.value = ''
    }
  }

  async function toggle(item: Source) {
    const id = key(item)
    const current = entries.get(id)
    if (current && 'pending' in current) return
    if (current && 'result' in current) {
      entries.set(id, {...current, visible: !current.visible})
      return
    }
    const {title, excerpt} = english(item)
    if (!title && !excerpt) return
    entries.set(id, {pending:true})
    // Create on the click so browser activation is still present for the first download.
    const session = engine ??= prepare()
    try {
      const translator = await session
      async function translate(text: string) {
        if (!text) return ''
        const value = (await translator.translate(text, {signal: AbortSignal.timeout(30000)})).trim()
        if (!value) throw new Error('Empty translation')
        return value
      }
      const result = {title: await translate(title), excerpt: await translate(excerpt)}
      entries.set(id, {result, visible:true})
    } catch (error) {
      if (engine === session) engine = undefined
      const unavailable = error instanceof DOMException && error.name === 'NotSupportedError'
      entries.set(id, {error: unavailable ? '当前浏览器不支持本地英中翻译，可用桌面版 Chrome 打开看板。'
        : '本地翻译失败，请检查语言包下载或重试。'})
    } finally {
      // A few pages of results, only in this tab. A new revision always starts clean.
      for (const [old, value] of entries) {
        if (entries.size <= 90) break
        if (!('pending' in value) && old !== id) entries.delete(old)
      }
    }
  }
  return {read, toggle, progress}
}

export const translations = createTranslations()
