import type { Stage } from '../api'
import type { Evidence } from '../discovery/checkLinks'

export type Payment = 'expense' | 'intent' | 'reported'

export type Reference = Evidence & {
  observation: number
  revision: number
  identity: string
  fingerprint: string
  source: string
  date: string
  kind: string
  stage: Stage
  excerpt: string
  summary: string
  domain: string
  payment: Payment | ''
  alternative: string
}

export interface Topic {
  key: string
  domain: string
  title: string
  score: number
  factors: {label: string; points: number; maximum: number; reason: string}[]
  next_step: string
  caveat: string
  ids: number[]
  previous: number | null
  domain_total: number
  previous_domain_total: number
}

export interface OverviewData {
  domain: string
  days: number
  start: string
  end: string
  previous_start: string
  previous_end: string
  total: number
  pending: number
  sources: Record<string, number>
  daily: {date: string; count: number}[]
  groups: Topic[]
  payment_ids: number[]
  evidence: Record<number, Reference>
}
