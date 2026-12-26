import { post } from '../api'
import type { Reference } from '../overview/types'
import type { MonitorRule } from './schema'

export type Match = Reference & {domain: string; cost: boolean}
export interface MatchReport {
  start: string
  end: string
  previous_start: string
  previous_end: string
  results: {
    id: string; ids: number[]; previous: number; previous_available: boolean
    missing?: boolean; hits?: Record<number, string[]>
  }[]
  evidence: Record<number, Match>
}

export function criteria({id,domain,topic,include,exclude}: MonitorRule) {
  return {id,domain,topic,include,exclude}
}

// Send only what the local matcher needs. Names and read histories stay in the notebook.
export function queryMonitors(rules: MonitorRule[], days: number, signal: AbortSignal) {
  return post<MatchReport>('monitor', {days, rules: rules.map(criteria)}, signal)
}
