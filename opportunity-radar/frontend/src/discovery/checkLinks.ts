// Shared by the notebook importer and the workbench. Keep this module free of storage side effects.
import { validPlan, type ExperimentPlan } from './experimentPlan'

export const phases = ['待调查', '验证中', '准备开发', '开发中', '推广中', '有成交', '已搁置'] as const

export interface Evidence {
  url: string
  title: string
  observation?: number
  archivedObservation?: number
  identity?: string
  fingerprint?: string
  revision?: number
}
export type Reference = {id: string; name: string}
export interface Opportunity extends Reference {
  domain?: string
  custom?: boolean
  evidence: readonly Evidence[]
}
export interface Experiment extends Reference {
  url: string
  plan?: ExperimentPlan
  domain?: string
  phase: typeof phases[number]
  trial?: string
  feedback?: string
  channel?: string
  sales?: string
  origin?: string
  evidence?: readonly Evidence[]
  opportunities?: readonly Reference[]
}

function object(value: unknown): value is Record<string,unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}
const text = (value: unknown) => typeof value === 'string'
const optionalText = (value: unknown) => value === undefined || text(value)
const positive = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value > 0
const reference = (value: unknown) => object(value) && typeof value.id === 'string' &&
  /^[a-zA-Z0-9_-]{1,160}$/.test(value.id) && text(value.name)
function evidence(value: unknown) {
  return Array.isArray(value) && value.every(item => object(item) && text(item.url) && text(item.title) &&
    optionalText(item.identity) && optionalText(item.fingerprint) &&
    [item.observation,item.archivedObservation,item.revision].every(n => n===undefined || positive(n)))
}
export function validLinks(value: unknown): boolean {
  return object(value) && Object.entries(value).every(([id,item]) => object(item) && reference(item) &&
    item.id === id && optionalText(item.domain) && (item.custom === undefined || typeof item.custom === 'boolean')
    && evidence(item.evidence))
}
export function validExperiment(value: unknown): boolean {
  return object(value) && reference(value) && text(value.url) && phases.some(stage => value.phase === stage) &&
    (value.plan === undefined || validPlan(value.plan)) &&
    [value.trial, value.feedback, value.channel, value.sales, value.domain, value.origin].every(optionalText) &&
    (value.evidence === undefined || evidence(value.evidence)) &&
    (value.opportunities === undefined || (Array.isArray(value.opportunities) && value.opportunities.every(reference) &&
      new Set(value.opportunities.map(o => o.id)).size === value.opportunities.length))
}
