import { onUnmounted, reactive } from 'vue'
import { api, ApiError, explain, type Observation, type Review } from './api'

const activeEditors = new Set<ReadonlyMap<number, Review>>()
export function hasUnsavedReviews() {
  return [...activeEditors].some(drafts => drafts.size > 0)
}

// Drafts and writes outlive the details panel when switching between observations.
export function useReviews(onSaved: (updated: Observation) => void, onConflict: (id: number) => Promise<void>) {
  const drafts = reactive(new Map<number, Review>())
  const saving = reactive(new Set<number>())
  const errors = reactive(new Map<number, string>())
  activeEditors.add(drafts)

  function edit(id: number, value?: Review) {
    if (saving.has(id)) return
    errors.delete(id)
    if (value) drafts.set(id, value)
    else drafts.delete(id)
  }

  async function save(id: number) {
    const draft = drafts.get(id)
    if (!draft || saving.has(id)) return
    saving.add(id)
    errors.delete(id)
    try {
      const result = await api.review(id, draft)
      drafts.delete(id)
      onSaved(result)
    } catch (cause) {
      errors.set(id, explain(cause))
      if (cause instanceof ApiError && cause.status === 409) await onConflict(id)
    } finally {
      saving.delete(id)
    }
  }

  function warnUnsaved(event: BeforeUnloadEvent) {
    if (drafts.size) {
      event.preventDefault()
      event.returnValue = true
    }
  }
  window.addEventListener('beforeunload', warnUnsaved)
  onUnmounted(() => {
    activeEditors.delete(drafts)
    window.removeEventListener('beforeunload', warnUnsaved)
  })

  return { drafts, saving, errors, edit, save }
}
