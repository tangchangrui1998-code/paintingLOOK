import { bookLocked, readBook, saveBook, bookError, type BookKey } from '../notebooks'
import { computed, nextTick, onActivated, onMounted, onUnmounted, ref, type Ref, shallowRef, watch } from 'vue'

const metrics = ['visits', 'started', 'finished', 'pricing', 'signups', 'testers', 'yes_19', 'maybe', 'no', 'feedback', 'orphan_sessions'] as const
type Stats = Record<typeof metrics[number], number>
type Row = Stats & { day: string; channel: string }
export type Snapshot = { synced: string; rows: Row[] }
type Case = { date: string; url: string; topic: string; note: string; question: string; focus?: boolean }
export type Discussion = Case & {
  channel: string; community: string; recorded: string | null; priority: string; reason: string
  angle: string; action: string; advice: string; curated: boolean
}
export type Dataset = {
  today: string; clock: string; validation?: Snapshot; cases: Case[]; outreach: Discussion[]
  leads: { title: string; url: string; published: string; excerpt: string }[]
}

export const site = 'https://reelpreflight.reelpreflight.workers.dev/'
export const channels: Record<string, string> = {
  direct:'直接访问', reddit:'Reddit', discord:'Discord', github:'GitHub', forum:'论坛', x:'X',
  friend:'转介绍', youtube:'YouTube', unknown:'未归因', other:'其他'
}

export const bjTime = (stamp: string) => new Date(Date.parse(stamp) + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' ')
export const groups = (rows: string[]) => [...new Set(rows)].sort()
export const totals = (rows: Row[]) => Object.fromEntries(metrics.map(key => [key, rows.reduce((sum, row) => sum + (row[key] || 0), 0)])) as Stats
export const byChannel = (rows: Row[]) => groups(rows.map(r => r.channel)).map(id => ({
  id, label: channels[id] || id, ...totals(rows.filter(r => r.channel === id)),
})).sort((a, b) => b.signups - a.signups || b.visits - a.visits)

/** GET reads the existing local snapshot. Only the dedicated sync button may request a new one. */
export function useSnapshot(data: () => Dataset) {
  const local = shallowRef<Snapshot>()
  const syncing = ref(false)
  const error = ref('')
  const snapshot = computed(() => {
    const report = data().validation
    return local.value && (!report || Date.parse(local.value.synced) >= Date.parse(report.synced)) ? local.value : report
  })
  let reading = false
  async function load(sync = false) {
    if (syncing.value || (reading && !sync)) return
    if (sync) {
      syncing.value = true
      error.value = ''
    } else reading = true
    try {
      const response = await fetch('/validation', sync ? {method:'POST', headers:{'X-Radar':'collect'}} : {})
      const result = await response.json()
      const next = result.snapshot as Snapshot | undefined
      if (!response.ok || !next || !Array.isArray(next.rows) || !Number.isFinite(Date.parse(next.synced))) {
        if (sync) error.value = result.error || '同步失败，已保留原有快照。'
        return
      }
      if (!local.value || Date.parse(next.synced) >= Date.parse(local.value.synced)) local.value = next
    } catch {
      if (sync) error.value = '无法连接本机服务，已保留原有快照。'
    } finally {
      if (sync) syncing.value = false
      else reading = false
    }
  }
  onMounted(() => load())
  onActivated(() => load())
  return { snapshot, syncing, error, sync: () => load(true) }
}

/** Forms edit independent copies. A failed save never replaces another tab’s version. */
export function notebook<T>(key: BookKey, initial:T) {
  const locked = bookLocked(key)
  const storageError = bookError(key)
  const warning = ref('')
  const records = ref(readBook(key,initial)) as Ref<T>
  function commit(next:T) {
    if (!saveBook(key,next)) throw Error(storageError.value || '请检查记录内容及日期。')
    records.value=next
    warning.value=''
  }
  return { records, commit, locked, warning, storageError }
}

export function autosave<T>(key:BookKey, initial:T) {
  const { records, commit, locked, warning, storageError } = notebook(key, initial)
  watch(records, value => {
    try { commit(value) }
    catch (e) { warning.value = (e as Error).message }
  }, {deep:true, flush:'sync'})
  return { records, locked, warning, storageError }
}

export function useNotice() {
  const notice = ref('')
  let timer: number | undefined
  function flash(message: string) {
    window.clearTimeout(timer)
    notice.value = message
    timer = window.setTimeout(() => { notice.value = '' }, 2600)
  }
  onUnmounted(() => window.clearTimeout(timer))
  return {notice, flash}
}


/** Keep the active row inside the side list without scrolling the entire workspace. */
export function revealTicket<T>(list: Ref<HTMLElement | undefined>, item: Ref<T>, selector: string) {
  watch(item, async () => {
    await nextTick()
    const parent = list.value
    const target = parent?.querySelector<HTMLElement>(selector)
    if (!target || !parent) return
    const box = parent.getBoundingClientRect(), card = target.getBoundingClientRect()
    if (card.top < box.top || card.bottom > box.bottom) parent.scrollTop += card.top - box.top
    if (card.left < box.left || card.right > box.right) parent.scrollLeft += card.left - box.left
  }, {immediate:true})
}
