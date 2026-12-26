import type { MarketData, Lead } from './market/types'
import type { Repository } from './discovery/types'
import type { Dataset } from './engagement/shared'

export type Finding = {
  topic: string; problem: string; verdict: '观察' | '验证' | '放弃'
  payment: string; next: string; alternative: string; links: [string, string][]
}
export type Daily = { date: string; decision: string; coverage: string; items: Finding[] }
export const shelves = {studies:'专题研报', lab:'案例与实测', toolkit:'验证工具', archive:'日报与周报'} as const
export interface Publication {
  section: keyof typeof shelves
  title: string
  summary: string
  date: string
  path?: string
  links?: Record<string,string>
  words?: string
  body?: string
  kind?: '日报' | '周报'
}

export interface WorkspaceData extends MarketData, Omit<Dataset, 'leads' | 'today'> {
  forum_sources?: string[]
  experiment_domains?: Record<string,string>
  generated: string
  leads: (Lead & {published:string; source:string})[]
  reviews: Daily[]
  skipped_reviews?: string[]
  research: Publication[]
  sources: {source:string; ok:number; started:string; detail:string; added:number; examined:number
    domain?:string | null; last_success?:string | null}[]
  weekly: [string,string][]
  discovery: MarketData['discovery'] & {repos:Repository[]}
}
