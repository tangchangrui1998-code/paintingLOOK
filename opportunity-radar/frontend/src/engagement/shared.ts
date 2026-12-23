import { computed, nextTick, onActivated, onMounted, onUnmounted, ref, type Ref, shallowRef, watch } from 'vue'

const metrics = ['visits', 'started', 'finished', 'pricing', 'signups', 'testers', 'yes_19', 'maybe', 'no', 'feedback'] as const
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

/** Keep legacy notebook keys. Never replace malformed data or edits from another window. */
export function notebook<T>(key: string, initial: T, check: (data: T) => boolean) {
  const warning = ref('')
  let original: string | null = null
  let value = initial
  let locked = false
  try {
    original = localStorage.getItem(key)
    if (original !== null) {
      const parsed = JSON.parse(original)
      if (!check(parsed)) throw Error()
      value = parsed
    }
  } catch {
    locked = true
    warning.value = '无法读取本机记录，已停止写入以保护原数据。'
  }
  const records = ref(value) as Ref<T>
  function commit(next: T) {
    if (locked) throw Error('本机记录不可用，未保存。')
    if (!check(next)) throw Error('请检查记录内容及日期。')
    const encoded = JSON.stringify(next)
    try {
      if (localStorage.getItem(key) !== original) throw Error('stale')
      localStorage.setItem(key, encoded)
    } catch (e) {
      throw Error(e instanceof Error && e.message === 'stale' ? '另一个窗口已有修改，请先复制当前编辑内容，再刷新页面。' : '浏览器未能保存，请检查存储权限或空间。')
    }
    original = encoded
    records.value = next
    warning.value = ''
  }
  return { records, commit, locked, warning }
}

export function autosave<T>(key: string, initial: T, check: (data: T) => boolean) {
  const { records, commit, locked, warning } = notebook(key, initial, check)
  watch(records, value => {
    try { commit(value) }
    catch (e) { warning.value = (e as Error).message }
  }, {deep:true, flush:'sync'})
  return { records, locked, warning }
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
