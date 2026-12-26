import type { Evidence } from '../discovery/checkLinks'
import type { Product, Change } from '../market/types'
import { sourceUrl } from '../market/types'
import type { Reference } from '../overview/types'

export type Candidate = Product & {
  domain: string
  reference?: Reference
  match_total: number
  matches: {id: number; reason: string}[]
}
export type History = Change & {old_date: string; old_url: string}
export interface Catalog {
  today: string
  products: Candidate[]
  changes: History[]
  evidence: Record<number,Reference>
}
export type Related = {item: Reference; reasons: {name:string; reason:string}[]}
export type Position = '支持'|'反证'|'待核实'
export type Mark = {item:Reference; role:Position}

export function related(data:Catalog, products:Candidate[]) {
  const results = new Map<number,Related>()
  for (const product of products) {
    for (const {id,reason} of product.matches) {
      if (!results.has(id)) results.set(id,{item:data.evidence[id],reasons:[]})
      results.get(id)!.reasons.push({name:product.name,reason})
    }
  }
  return [...results.values()].sort((a,b) =>
    b.reasons.length-a.reasons.length || Number(!!b.item.payment)-Number(!!a.item.payment) ||
    b.item.date.localeCompare(a.item.date) || b.item.observation-a.item.observation)
}

// Prefer a named alternative. Otherwise suggest a product from the same
// category. This choice is for comparison only, never a claim of equivalence.
export function suggest(data:Catalog, anchor?:Candidate) {
  const other = data.products.filter(p => p !== anchor)
  const first = anchor || other.find(p => p.review && p.matches.length) || other.find(p => p.matches.length) || other[0]
  if (!first) return []
  const peers = other.filter(p => p !== first)
  const alternative = peers.find(p => first.alternative.toLowerCase() === p.name.toLowerCase() ||
    first.alternative.toLowerCase().startsWith(p.name.toLowerCase()+' '))
  const second = alternative || peers.find(p => p.group === first.group && p.review) || peers.find(p => p.group === first.group)
  return second ? [first,second] : [first]
}

function reference({title,url,observation,revision,identity,fingerprint}:Reference): Evidence {
  return {title,url,observation,revision,identity,fingerprint}
}
export function research(products:Candidate[], marked:Mark[], question:string) {
  const evidence:Evidence[] = []
  const lines = [question.trim(), '', '竞品档案（历史报价需重新核查）']
  for (const p of products) {
    if (sourceUrl(p.url)) evidence.push(p.reference ? reference(p.reference) : {title:p.name,url:p.url})
    if (p.review && sourceUrl(p.review)) evidence.push({title:p.name+' · 用户反馈',url:p.review})
    lines.push([p.name,p.recorded,p.price || '无报价','替代方案 '+(p.alternative || '待核实')].join(' · '))
  }
  if (marked.length) lines.push('', '证据判断（手动标注）')
  for (const {item,role} of marked) {
    evidence.push(reference(item))
    lines.push('【'+role+'】'+item.title+' · '+item.date+'　'+item.url)
  }
  const domains = new Set(products.map(p=>p.domain))
  return {title:products.map(p=>p.name).join(' / ')+' · 竞品对照',
    domain:domains.size===1 ? products[0].domain : '未分类', evidence, note:lines.join('\n')}
}
