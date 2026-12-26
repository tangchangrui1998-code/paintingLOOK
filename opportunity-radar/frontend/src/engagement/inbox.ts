import { computed, onMounted, onUnmounted, ref, shallowRef, watch, type ComputedRef } from 'vue'
import { api, explain } from '../api'

export type Check = {
  day:string; checked_at:string; status:'ok'|'partial'|'unavailable'|'locked'|'deleted'
  source:'manual'|'review'; summary:string; summary_at?:string; summary_source?:'manual'|'review'
}
export type Reply = {
  key:string; unread:boolean; url:string; parent_url:string; kind:'direct'|'nested'|'unknown'
  summary:string; impact:string; draft:string; posted_at:string; detected:string
}
export type Thread = {
  kind?:'post'|'comment'
  draft_id?:string
  domain?:string
  id:string; topic:string; comment_url:string; post_url:string; parent_url:string; posted_day_bjt:string
  verified_at:string; visibility:string; baseline:string; until:string; active:boolean; paused:boolean
  mine:{url:string; day:string; note:string}[]; replies:Reply[]; checks:Check[]
}
export type Summary = { unread_keys:string[]; invalid:number }
export type Inbox = Summary & { today:string; threads:Thread[] }

export const checkLabels = {
  ok:'已核实公开回复', partial:'部分核实', unavailable:'暂时无法核实', locked:'讨论已锁定', deleted:'内容已删除'
}
export const lastCheck = (t:Thread)=>t.checks[0]
export const checkLabel = (t:Thread)=>lastCheck(t) ? checkLabels[lastCheck(t).status] : '尚未核查'
export const unreadCount = (t:Thread)=>t.replies.filter(r=>r.unread).length
export function recordedReplies(t:Thread) {
  if (t.replies.length) return '已记录 '+t.replies.length+' 条回复'
  return lastCheck(t)?.status==='ok' ? '未发现回复' : ''
}

export type Change =
  | {action:'add'|'add_post'; url:string; topic:string; day:string; until:string; domain:string; draft_id?:string}
  | {action:'link_post'; id:string; url:string; domain:string; draft_id:string}
  | {action:'continue'; id:string; url:string; day:string; note:string; until?:string}
  | {action:'check'; id:string}
  | {action:'pause'; id:string; paused:boolean}
  | {action:'extend'; id:string; until:string}
  | {action:'read'; id:string; keys:string[]}

const receipt = 'radar.replies.refresh.v1'

// Poll only the local index. Entering the tab or returning to the window does not contact Reddit.
export function useInbox(open: ComputedRef<boolean>) {
  const data = shallowRef<Inbox>()
  const summary = shallowRef<Summary>()
  const error = ref('')
  const loading = ref(false)
  const busy = ref<Change['action']>()
  const keys = computed(() => summary.value?.unread_keys ?? [])
  const unread = computed(() => keys.value.length)
  const ready = computed(() => !!summary.value && !error.value)
  const unavailable = computed(() => !!error.value || !!summary.value?.invalid)
  let sequence = 0
  let timer: number | undefined

  function update(value: Summary | Inbox) {
    if ('threads' in value) data.value = value
    summary.value = value
    error.value = ''
  }
  async function refresh() {
    if (busy.value) return
    const id = ++sequence
    loading.value = true
    try {
      const value = await (open.value ? api.replies() : api.replySummary())
      if (sequence === id) update(value)
    } catch (cause) {
      if (sequence === id) error.value = explain(cause)
    } finally {
      if (sequence === id) loading.value = false
    }
  }
  async function change(action: Change) {
    if (busy.value) throw Error('正在保存，请稍后再试。')
    sequence++
    loading.value = false
    busy.value = action.action
    try {
      const result = await api.updateReplies(action)
      update(result)
      try { localStorage.setItem(receipt, String(Date.now())) } catch { /* Other tabs will poll */ }
      return result
    } finally { busy.value = undefined }
  }
  function onStorage(e: StorageEvent) { if (e.key === receipt) void refresh() }
  function visible() { if (!document.hidden) void refresh() }
  watch(open, value => { if (value) void refresh() })
  onMounted(() => {
    void refresh()
    timer = window.setInterval(refresh, 60000)
    window.addEventListener('focus', visible)
    window.addEventListener('storage', onStorage)
    document.addEventListener('visibilitychange', visible)
  })
  onUnmounted(() => {
    sequence++
    window.clearInterval(timer)
    window.removeEventListener('focus', visible)
    window.removeEventListener('storage', onStorage)
    document.removeEventListener('visibilitychange', visible)
  })
  return { data, error, loading, busy, keys, unread, ready, unavailable, refresh, change }
}
export type ReplyInbox = ReturnType<typeof useInbox>
