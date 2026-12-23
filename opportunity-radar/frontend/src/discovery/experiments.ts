import { computed, readonly, ref } from 'vue'

const key = 'radar.v1.experiments'
export const phases = ['待调查', '验证中', '准备开发', '开发中', '推广中', '有成交', '已搁置'] as const
type Phase = typeof phases[number]
export interface Experiment {
  name: string
  url: string
  phase: Phase
  trial?: string
  feedback?: string
  channel?: string
  sales?: string
}

// Keep the original browser notebook intact, including fields added by other versions.
const list = ref<Experiment[]>([])
const message = ref('')
export const experiments = readonly(list)
export const storageError = readonly(message)
export const savedLinks = computed(() => new Set(list.value.map(x => x.url)))
export const jumpTo = ref('')

function read(): Experiment[] {
  const rows: unknown = JSON.parse(localStorage.getItem(key) ?? '[]')
  if (!Array.isArray(rows) || rows.some(x => typeof x?.url !== 'string' || typeof x.name !== 'string'
    || !phases.includes(x.phase))) throw new Error('invalid notebook')
  return rows
}

function reload() {
  try {
    list.value = read()
    message.value = ''
  } catch {
    message.value = '实验记录读取失败，请检查浏览器本地存储。原数据未改动。'
  }
}
if (typeof window !== 'undefined') {
  reload()
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) reload()
  })
}

function persist(update: (rows: Experiment[]) => void) {
  try {
    // Merge the edited field into the latest version, even after a change in another tab.
    const rows = read()
    update(rows)
    localStorage.setItem(key, JSON.stringify(rows))
    list.value = rows
    message.value = ''
    return true
  } catch {
    message.value = '未保存，请检查浏览器本地存储与可用空间。'
    return false
  }
}

export function addExperiment(name: string, url: string, trial = '') {
  const ok = persist(rows => {
    const index = rows.findIndex(x => x.url === url)
    rows.unshift(index < 0 ? { name, url, trial, phase: phases[0] } : rows.splice(index, 1)[0])
  })
  if (ok) {
    jumpTo.value = url
    location.hash = 'experiments'
  }
  return ok
}

export function editExperiment(url: string, change: Partial<Omit<Experiment, 'name' | 'url'>>) {
  return persist(rows => {
    const row = rows.find(x => x.url === url)
    if (!row) throw new Error('missing experiment')
    Object.assign(row, change)
  })
}

export function exportExperiments(day: string) {
  const blob = new Blob([JSON.stringify(list.value, null, 2)], { type: 'application/json' })
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(blob)
  anchor.download = 'experiments-' + day + '.json'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
}
