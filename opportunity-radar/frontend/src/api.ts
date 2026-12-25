export const stages = {
  pending: '待审阅', watch: '关注', research: '深度调研', ignored: '暂不跟进',
} as const
export const aiLabels = {
  ready: '已初筛', pending: '待初筛', failed: '初筛失败', excluded: '不参与初筛',
} as const
export const actions = {
  collect: '采集更新', analyze: '模型初筛', index: '整理索引', ingest: '国内信源导入',
} as const

export type Stage = keyof typeof stages
export type TaskRequest = { action: 'collect'; domain: string } | { action: 'analyze' }
export type Review = { stage: Stage; note: string; revision: number }
export type Run = {
  id: number
  started: string
  finished: string | null
  action: keyof typeof actions
  status: 'running' | 'ok' | 'partial' | 'error'
  summary: string
}

export interface Observation {
  domestic?: {key:string; snapshots: {seen:string; query:string; metrics:Record<string,number>; tags:string[]}[]}
  domain?: string
  domain_source?: 'manual' | 'auto'
  intro_zh?: string
  intro_source?: string
  id: number
  revision: number
  title: string
  excerpt: string
  date: string
  url: string
  kind: string
  source: string
  ai_status: keyof typeof aiLabels
  analysis: {
    summary: string
    scenario: string
    problem: string
    alternative: string
    payment: string
    tags: string[]
  } | null
  reviews: Partial<Record<'user' | 'codex', Review & { updated_at: string }>>
}

export interface Status {
  focus_domain?: string
  cn_unread?: number
  domain_counts?: Record<string,number>
  today: string
  running: boolean
  ai: {
    configured: boolean
    model: string
    provider: 'official' | 'custom' | 'invalid'
    draft?: boolean
    requires_https?: boolean
  }
  counts: Record<'total' | Stage | 'ready' | 'failed', number>
  sources: Array<{source: string; started: string; ok: boolean; added: number}>
  last_run: Run | null
}

// An older server can still serve the latest static files while routing every job to DeepSeek.
export function providerLabel(ai: Status['ai']) {
  if (ai.provider === 'invalid') return '配置不可用'
  if (ai.provider !== 'official' && ai.provider !== 'custom') return '请重启服务'
  if (ai.provider === 'custom' && ai.draft) return '自定义渠道 · 未启用'
  if (!ai.configured) return '未配置'
  return ai.provider === 'custom' ? '自定义渠道' : 'DeepSeek 官方'
}

export interface Filters {
  domain: string
  stage: 'all' | Stage
  source: string
  ai: 'all' | Observation['ai_status']
  q: string
  page: number
  size: number
}

export type Results = {items: Observation[]; total: number; sources: string[]; domains?: string[]
  domain_counts?: Record<string,number>; stage_counts?: Status['counts']}

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch('/api/' + path, { ...options, cache: 'no-store', redirect: 'error' })
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) throw new ApiError(response.status, data?.error || '接口暂时不可用，请检查本机服务。')
  return data
}

function post<T>(path: string, body: unknown) {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Radar': 'collect' },
    body: JSON.stringify(body),
  })
}

export type ModelSettings = Status['ai'] & {
  base_url: string; official_url: string; official_model: string
}
export type ModelTarget = {provider: 'official' | 'custom'; base_url: string; model: string}
export type CollectionSettings = {domain: string; days: number; limit: number; sources: string[]}
export type CollectionState = CollectionSettings & {domains: string[]; available: string[]; invalid?: boolean}

export const api = {
  modelSettings: () => post<ModelSettings>('settings/model', {action: 'read'}),
  testModel: (target: ModelTarget, key: string) =>
    post<{ticket: string}>('settings/model', {action: 'test', ...target, key}),
  saveModel: (change: ({action: 'draft'} & ModelTarget) | {action: 'enable'; ticket: string} | {action: 'disable'}) =>
    post<ModelSettings>('settings/model', change),
  collectionSettings: () => request<CollectionState>('settings/collection'),
  saveCollection: (settings: CollectionSettings) => post<CollectionState>('settings/collection', settings),
  outreach: () => request<import('./engagement/handoff').HandOff>('outreach'),
  trials: () => request<import('./domestic/trials').TrialFeed>('cn-trials'),
  changeTrial: (change:Record<string,unknown>) => post<import('./domestic/trials').TrialFeed>('cn-trials', change),
  dsh: () => request<import('./domestic/dsh').DshFeed>('dsh'),
  changeDsh: (change:Record<string,unknown>) => post<import('./domestic/dsh').DshFeed>('dsh', change),
  cnOutreach: () => request<import('./engagement/cnOutreach').CnFeed>('cn-outreach'),
  updateCnOutreach: (change: import('./engagement/cnOutreach').CnRegister | import('./engagement/cnOutreach').CnDelete) =>
    post<import('./engagement/cnOutreach').CnFeed>('cn-outreach', change),
  cnTracking: () => request<import('./engagement/cnOutreach').CnTracking>('cn-tracking'),
  readCnReplies: (change: import('./engagement/cnOutreach').CnRead) =>
    post<import('./engagement/cnOutreach').CnTracking>('cn-tracking', change),
  xianyu: () => request<import('./engagement/xianyu').XianyuFeed>('xianyu'),
  updateXianyu: (change: import('./engagement/xianyu').XianyuChange) =>
    post<import('./engagement/xianyu').XianyuFeed>('xianyu', change),
  repoCases: () => request<import('./discovery/cases').CaseFeed>('repo-cases'),
  updateCase: (id:number, action:import('./discovery/cases').CaseAction) =>
    post<import('./discovery/cases').CaseFeed>('repo-cases', {id, action}),
  replySummary: () => request<import('./engagement/inbox').Summary>('replies/summary'),
  replies: () => request<import('./engagement/inbox').Inbox>('replies'),
  updateReplies: (change: import('./engagement/inbox').Change) => post<import('./engagement/inbox').Inbox>('replies',change),
  workspace: (domain: string) => request<import('./workspace').WorkspaceData>('workspace?domain=' + encodeURIComponent(domain)),
  status: () => request<Status>('status'),
  runs: () => request<{items: Run[]}>('runs'),
  start: (task: TaskRequest) => post<unknown>('run', task),
  observations: (filters: Filters, signal: AbortSignal) => {
    const query = new URLSearchParams()
    for (const [name, value] of Object.entries(filters)) query.set(name, String(value))
    return request<Results>('observations?' + query, {signal})
  },
  observation: (id: number) => request<Observation>(`observations/${id}`),
  classify: (id: number, domain: string, revision: number) =>
    post<Observation>(`observations/${id}/domain`, {domain, revision}),
  review: (id: number, {stage, note, revision}: Review) =>
    post<Observation>(`observations/${id}/review`, {stage, note, revision}),
}

export const explain = (error: unknown) => error instanceof Error && !(error instanceof TypeError)
  ? error.message : '连接中断，请检查本机雷达服务。'

const clock = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  hourCycle: 'h23', timeZone: 'Asia/Shanghai',
})
export function localTime(iso: string) {
  return Number.isNaN(Date.parse(iso)) ? '—' : clock.format(new Date(iso))
}
