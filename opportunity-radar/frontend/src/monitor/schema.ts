// Backup validation runs before the app has loaded the current domain counts.
// Keep these names in sync with backend.store.categories.DOMAINS.
const domains = new Set([
  'all', '视频与剪辑', '音频与语音', '图像与设计', 'AI 与自动化', '文档与数据',
  '开发与运维', '运营与商业', '未分类',
])
export const maxMonitors = 30
export const maxSeen = 3000

export interface MonitorRule {
  id: string
  name: string
  domain: string
  topic: string
  include: string[]
  exclude: string[]
  seen: string[]
}

const fields = ['id', 'name', 'domain', 'topic', 'include', 'exclude', 'seen']
const text = (s: unknown, max: number) => typeof s === 'string' && s.length > 0 &&
  s.length <= max && s.trim() === s && !/[\u0000-\u001f\u007f-\u009f\ud800-\udfff]/u.test(s)
const terms = (v: unknown): v is string[] => Array.isArray(v) && v.length <= 12 && v.every(s => text(s, 48))

function validRule(value: unknown): value is MonitorRule {
  if (!value || typeof value !== 'object' || Array.isArray(value) ||
    Object.keys(value).length !== fields.length || !fields.every(key => Object.hasOwn(value, key))) return false
  const {id, name, domain, topic, include, exclude, seen} = value as Record<string, unknown>
  if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(id) ||
    ['__proto__', 'prototype', 'constructor'].includes(id) || !text(name, 60) ||
    typeof domain !== 'string' || !domains.has(domain) || typeof topic !== 'string' ||
    !terms(include) || !terms(exclude) || !Array.isArray(seen) || seen.length > maxSeen ||
    !seen.every(s => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s)) ||
    new Set(seen).size !== seen.length) return false
  if (!topic) return include.length > 0
  // Missing or retired topics must still be restorable and removable.
  return domain !== 'all' && domain !== '未分类' && !include.length && !exclude.length &&
    topic.startsWith(domain + '/') && /^[a-z0-9-]{1,64}$/.test(topic.slice(domain.length + 1))
}

export function validMonitors(value: unknown): value is MonitorRule[] {
  return Array.isArray(value) && value.length <= maxMonitors && value.every(validRule) &&
    new Set(value.map(rule => rule.id)).size === value.length
}
