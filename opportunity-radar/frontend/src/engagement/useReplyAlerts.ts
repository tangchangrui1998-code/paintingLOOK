import { computed, onMounted, onUnmounted, ref, watch, type ComputedRef } from 'vue'

const deliveredKey = 'radar.replies.notified.v1'
const desktopKey = 'radar.replies.desktop.v1'
const storageWarning = '浏览器无法保存提醒设置，刷新后可能重复提醒。'
const denied = '系统通知已被浏览器阻止，请检查站点权限。'

/** Delivery receipts are independent of read receipts. Only opaque reply IDs are stored. */
export function useReplyAlerts(keys: ComputedRef<string[]>, ready: ComputedRef<boolean>) {
  const supported = window.isSecureContext && typeof Notification === 'function'
  const enabled = ref(false)
  const warning = ref('')
  const pending = ref<string[]>([])
  const notice = computed(() => pending.value.length)
  const dismiss = () => { pending.value = [] }
  const handled = new Set<string>()
  let requesting = false
  let disposed = false

  function syncPreference() {
    if (!supported) return
    if (Notification.permission !== 'granted') enabled.value = false
    try {
      const optedIn = localStorage.getItem(desktopKey) === '1'
      enabled.value = optedIn && Notification.permission === 'granted'
      if (optedIn && Notification.permission === 'denied') warning.value = denied
      else if (warning.value === denied) warning.value = ''
    } catch { warning.value = storageWarning }
  }

  async function toggle() {
    if (!supported || requesting) return
    requesting = true
    warning.value = ''
    try {
      if (enabled.value) enabled.value = false
      else {
        const state = Notification.permission === 'default'
          ? await Notification.requestPermission() : Notification.permission
        enabled.value = state === 'granted'
        if (!enabled.value) warning.value = state === 'denied' ? denied : '未开启系统通知，站内提醒仍有效。'
      }
      try { localStorage.setItem(desktopKey, enabled.value ? '1' : '0') }
      catch { warning.value = storageWarning }
    } catch {
      warning.value = '无法开启系统通知，站内提醒仍有效。'
    } finally { requesting = false }
  }

  function desktop(count: number) {
    if (!enabled.value) return
    const failed = () => { warning.value = '系统通知未能送达，仍可在工作台查看新回复。' }
    try {
      const popup = new Notification('商机雷达', { body: '收到 ' + count + ' 条新回复', tag: 'radar-replies' })
      popup.onerror = failed
      popup.onclick = () => {
        window.focus()
        location.hash = 'replies'
        popup.close()
        dismiss()
      }
    } catch { failed() }
  }

  function deliver() {
    // Recheck the latest state after waiting for another tab to finish.
    if (disposed || !ready.value) return
    const unread = [...new Set(keys.value)]
    const candidates = unread.filter(id => !handled.has(id))
    if (!candidates.length) return
    candidates.forEach(id => handled.add(id))
    let fresh = candidates
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(deliveredKey) ?? '[]')
      if (!Array.isArray(saved) || !saved.every(id => typeof id === 'string')) throw Error()
      const delivered = new Set(saved)
      fresh = candidates.filter(id => !delivered.has(id))
      if (fresh.length) {
        const keep = new Set([...saved.slice(-1024), ...unread])
        localStorage.setItem(deliveredKey, JSON.stringify([...keep]))
      }
    } catch { warning.value = storageWarning }
    if (!fresh.length) return
    pending.value.push(...fresh)
    syncPreference()
    desktop(fresh.length)
  }

  syncPreference()
  watch([keys, ready], ([ids, valid]) => {
    if (!valid) return
    const unread = new Set(ids)
    pending.value = pending.value.filter(id => unread.has(id))
    if (!ids.some(id => !handled.has(id))) return
    try {
      if (navigator.locks) {
        void navigator.locks.request(deliveredKey, deliver).catch(deliver)
        return
      }
    } catch { /* Some privacy modes also block Web Locks. */ }
    deliver()
  }, { immediate: true })

  function storage(event: StorageEvent) {
    if (event.key === desktopKey || event.key === null) syncPreference()
  }
  onMounted(() => {
    window.addEventListener('storage', storage)
    window.addEventListener('focus', syncPreference)
  })
  onUnmounted(() => {
    disposed = true
    window.removeEventListener('storage', storage)
    window.removeEventListener('focus', syncPreference)
  })
  return { notice, dismiss, supported, enabled, toggle, warning }
}
