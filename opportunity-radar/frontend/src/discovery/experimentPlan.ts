import type { Experiment } from './checkLinks'

// Each day records new, manually checked results. Editing a day replaces its total.
export const metrics = ['有效访谈人数', '确认损失人数', '实际试用人数', '接受试价人数', '实付订单数'] as const
export const decisions = ['继续验证', '调整方案', '停止验证'] as const
export interface ExperimentPlan {
  metric: typeof metrics[number]
  target: number
  due: string
  entries: {date:string; count:number; note:string}[]
  review?: {date:string; decision:typeof decisions[number]; note:string}
}

export function validDay(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value < '1900-01-01') return false
  const date = new Date(value+'T00:00:00Z')
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0,10) === value
}

const object = (v:unknown):v is Record<string,unknown> => !!v && typeof v==='object' && !Array.isArray(v)
const note = (v:unknown, size:number):v is string =>
  typeof v==='string' && v.length<=size && !/[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]/u.test(v)
const amount = (v:unknown) => typeof v==='number' && Number.isInteger(v) && v>=0 && v<=1000000

// Keep synchronized with backend.notebooks._plan. No wall-clock dependency on import.
export function validPlan(value:unknown): value is ExperimentPlan {
  if (!object(value) || Object.keys(value).some(k=>!['metric','target','due','entries','review'].includes(k))
    || !metrics.some(item=>item===value.metric) || !amount(value.target) || !value.target || !validDay(value.due)
    || !Array.isArray(value.entries)) return false
  let last = ''
  for (const row of value.entries) {
    if (!object(row) || Object.keys(row).length!==3 || !validDay(row.date) || row.date<=last ||
      !amount(row.count) || !note(row.note,200)) return false
    last = row.date
  }
  const review = value.review
  return review===undefined || (object(review) && Object.keys(review).length===3 &&
    validDay(review.date) && review.date>=last && decisions.some(item=>item===review.decision) &&
    note(review.note,800) && !!review.note.trim())
}

export function experimentDue(row:Experiment, day:string):boolean {
  return !!row.plan && !row.plan.review && validDay(day) && row.plan.due<=day
}
export function planStatus(row:Experiment, day:string) {
  if (!row.plan) return '未设计划'
  if (row.plan.review) return '已复盘'
  if (experimentDue(row,day)) return row.plan.due===day ? '今日复盘' : '复盘逾期'
  return '待复盘'
}

export function total(plan:ExperimentPlan) {
  return plan.entries.reduce((sum,item)=>sum+item.count,0)
}
export function completion(plan:ExperimentPlan) {
  // Truncate so just below the target never rounds up to 100%.
  const value = total(plan)*100/plan.target
  return value>0 && value<1 ? '<1%' : Math.floor(value)+'%'
}
