import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, ApiError, explain, type Status, type TaskRequest } from './api'

/** One task monitor survives section changes. Only job changes invalidate the research library. */
export function useTasks() {
  const status = ref<Status>()
  const error = ref('')
  const taskError = ref('')
  const starting = ref(false)
  const busy = computed(() => starting.value || status.value?.running)
  const provider = computed(() => status.value?.ai.provider)
  const outdated = computed(() => !!status.value && !['official', 'custom', 'invalid'].includes(provider.value || ''))
  const canAnalyze = computed(() => !outdated.value && provider.value !== 'invalid'
    && status.value?.ai.configured && !status.value.ai.draft)
  const refresh = ref(0)
  const revision = ref(0)
  let timer: number | undefined
  let requestNumber = 0

  async function loadStatus(force = false) {
    const current = ++requestNumber
    window.clearTimeout(timer)
    try {
      const snapshot = await api.status()
      if (current !== requestNumber) return
      const previous = status.value
      status.value = snapshot
      error.value = ''
      const changed = previous && (previous.running || previous.last_run?.id !== snapshot.last_run?.id
        || previous.today !== snapshot.today)
      if (!snapshot.running) {
        if (force || changed) refresh.value++
        if (changed) revision.value++
      } else {
        timer = window.setTimeout(() => loadStatus(), 2500)
      }
    } catch (cause) {
      if (current === requestNumber) error.value = explain(cause)
    }
  }
  async function run(task: TaskRequest) {
    if (!status.value || error.value || busy.value || outdated.value || (task.action === 'analyze' && !canAnalyze.value)) return
    starting.value = true
    taskError.value = ''
    try {
      await api.start(task)
      await loadStatus(true)
    } catch (cause) {
      // A conflict or rate limit does not mean the service is offline.
      taskError.value = explain(cause)
      if (cause instanceof ApiError && cause.status === 409) await loadStatus()
    } finally {
      starting.value = false
    }
  }
  function onFocus() { if (!starting.value) void loadStatus(true) }
  onMounted(() => {
    void loadStatus()
    window.addEventListener('focus', onFocus)
  })
  onUnmounted(() => {
    requestNumber++
    window.clearTimeout(timer)
    window.removeEventListener('focus', onFocus)
  })
  return { status, error, taskError, busy, canAnalyze, outdated, provider, loadStatus, run, refresh, revision }
}
