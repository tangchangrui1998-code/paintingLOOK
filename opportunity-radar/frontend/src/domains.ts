import { computed, ref, shallowRef, watch } from 'vue'

// One scope for research pages. Operation logs and reply alerts are always global.
const key = 'radar.ui.domain.v1'
export const domain = ref('all')
export const domainCounts = shallowRef<Record<string, number>>({})
export const domainNames = computed(() => Object.keys(domainCounts.value))
export const isProjectScope = computed(() => ['all', '视频与剪辑'].includes(domain.value))
export const experimentDomains = shallowRef<Record<string,string>>({})
try { domain.value = localStorage.getItem(key) || 'all' } catch { /* This session only */ }
watch(domain, value => {
  try { localStorage.setItem(key, value) } catch { /* Optional preference */ }
})
let initialized = false
export function setDomains(counts?: Record<string,number>, focus?: string) {
  domainCounts.value = counts || {}
  // A reload starts at the machine's focus. Polling must never undo a manual switch.
  if (!initialized && focus && domainNames.value.includes(focus)) domain.value = focus
  initialized = true
  if (!domainNames.value.includes(domain.value)) domain.value = 'all'
}
export function inScope(value?: string, scope = domain.value) {
  return scope === 'all' || (value || '未分类') === scope
}
