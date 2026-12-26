import { computed, onUnmounted, reactive, ref, shallowRef, watch } from 'vue'
import { explain } from '../api'
import { readBook, saveBook, bookLocked } from '../notebooks'
import { criteria, queryMonitors, type MatchReport } from './query'
import { maxMonitors, maxSeen, type MonitorRule } from './schema'

const saved = shallowRef(readBook<MonitorRule[]>('monitors', []))
export const rules = computed(() => saved.value)
export const locked = bookLocked('monitors')

export function blankRule(domain: string): MonitorRule {
  const id = crypto.randomUUID?.() || crypto.getRandomValues(new Uint32Array(4)).join('-')
  return {id, name: '', domain, topic: '', include: [], exclude: [], seen: []}
}

function commit(next: MonitorRule[]) {
  if (!saveBook('monitors', next)) return '无法保存监测，请检查本机笔记状态和输入内容。'
  saved.value = next
  return ''
}

export function upsert(rule: MonitorRule) {
  const current = saved.value.find(r => r.id === rule.id)
  if (!current && saved.value.length >= maxMonitors) return '最多保存 30 项监测，请先移除不需要的项目。'
  if (rule.topic && saved.value.some(r => r.id !== rule.id && r.topic === rule.topic)) return '该主题已在监测中。'
  if (saved.value.some(r => r.id !== rule.id && r.name.toLowerCase() === rule.name.toLowerCase() && r.domain === rule.domain)) {
    return '同一领域内已有同名监测，请换个名称。'
  }
  return commit(current ? saved.value.map(r => r.id === rule.id ? {...rule, seen: r.seen} : r)
    : [rule, ...saved.value])
}

export function removeRule(id: string) {
  return commit(saved.value.filter(r => r.id !== id))
}

export function setRead(id: string, fingerprints: string[], read: boolean) {
  const rule = saved.value.find(r => r.id === id)
  if (!rule) return '该监测不存在。'
  if (read && fingerprints.length > maxSeen) return '本次标记超过上限，请先按来源缩小范围。'
  const changed = new Set(fingerprints)
  const seen = rule.seen.filter(f => !changed.has(f))
  if (read) seen.push(...changed)
  return commit(saved.value.map(r => r.id === id ? {...r, seen: seen.slice(-maxSeen)} : r))
}

// Never save examples or count them as unread. Only query them on the empty monitor page.
function sample(id: string, name: string, domain: string, include: string[]): MonitorRule {
  return {id, name, domain, include, exclude: [], topic: '', seen: []}
}
export const suggestions = [
  sample('batch', '批量出片与队列', '视频与剪辑', ['批量','排队','队列','batch','queue']),
  sample('captions', '字幕翻译与交付', '视频与剪辑', ['字幕','subtitle','subtitles','srt']),
  sample('workflows', '工作流执行', 'AI 与自动化', ['工作流','workflow','execution']),
  sample('pdf', 'PDF 文字编辑', '文档与数据', ['PDF editor','PDF text','PDF 编辑','PDF 文字']),
]

export function useMonitorFeed(open: () => boolean, revision: () => number) {
  const days = ref(30)
  const report = shallowRef<MatchReport>()
  const error = ref('')
  const pending = ref(false)
  const retry = ref(0)
  const savedOnly = computed(() => !!saved.value.length)
  const entries = computed(() => savedOnly.value ? saved.value : open() ? suggestions : [])
  const signature = computed(() => JSON.stringify(entries.value.map(criteria)))
  let controller: AbortController | undefined

  watch([signature, days, revision, retry], async ([key, windowDays], previous) => {
    controller?.abort()
    error.value = ''
    pending.value = !!entries.value.length
    if (key !== previous[0] || windowDays !== previous[1]) report.value = undefined
    if (!entries.value.length) return
    const request = controller = new AbortController()
    try {
      const data = await queryMonitors(entries.value, windowDays, request.signal)
      if (!request.signal.aborted) report.value = data
    } catch (cause) {
      if (!request.signal.aborted) error.value = explain(cause)
    } finally {
      if (!request.signal.aborted) pending.value = false
    }
  }, {immediate:true})
  onUnmounted(() => controller?.abort())

  const list = computed(() => {
    const data = report.value
    return entries.value.map(rule => {
      const match = data?.results.find(r => r.id === rule.id)
      const rows = match && data ? match.ids.map(id => data.evidence[id]) : []
      const seen = new Set(rule.seen)
      const unread = savedOnly.value ? rows.filter(e => !seen.has(e.fingerprint)).length : 0
      return {rule, match, rows, seen, unread}
    })
  })
  const unread = computed(() => list.value.reduce((n,row) => n + row.unread, 0))
  return reactive({days, list, report, unread, pending, error, savedOnly, reload: () => retry.value++})
}
export type MonitorFeed = ReturnType<typeof useMonitorFeed>
