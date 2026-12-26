import { sourceUrl } from '../market/types'
import type { OverviewData, Payment, Topic } from './types'

export const paymentLabels: Record<Payment,string> = {
  expense:'已有支出', intent:'愿考虑付费', reported:'自述支出待核实',
}

export function delta(topic: Topic) {
  return topic.previous == null ? null : topic.ids.length - topic.previous
}

export function changeLabel(topic: Topic) {
  const n = delta(topic)
  return n === null ? '上期无样本' : n === 0 ? '与上期持平' : '比上期'+(n > 0 ? '多 ' : '少 ')+Math.abs(n)+' 条'
}

export function insights(data: OverviewData) {
  return data.groups.map(topic => {
    const rows = topic.ids.map(id => data.evidence[id])
    const payments = rows.filter(r => r.payment)
    const platforms = new Set(rows.map(r => r.source)).size
    const latest = rows.reduce((last,r) => last > r.date ? last : r.date, '')
    return {topic, rows, payments, platforms, latest}
  })
}

// Pick a small, deterministic mix of independent reasons to investigate.
// Keep the original priority order for ties within each group.
export function shortlist(data: OverviewData) {
  const all = insights(data)
  const picked = new Set<string>()
  const result: (typeof all[number] & {reason:string})[] = []
  function take(list: typeof all, reason: string) {
    const item = list.find(r => !picked.has(r.topic.key))
    if (!item) return
    picked.add(item.topic.key)
    result.push({...item, reason})
  }
  take(all.filter(s => s.payments.length), '有费用线索')
  take(all.filter(s => s.platforms > 1), '跨来源出现')
  take(all.filter(s => (delta(s.topic) ?? 0) > 0)
    .sort((a,b) => delta(b.topic)! - delta(a.topic)!), '样本增加')
  for (const item of all) {
    if (result.length >= 5) break
    if (!result.some(x => x.topic.domain === item.topic.domain)) take([item], '领域优先')
  }
  for (const item of all) {
    if (result.length >= 5) break
    take([item], '核查优先级')
  }
  return result
}

// Only use public source links and the fixed topic vocabulary. Never serialize
// the Vue state, free text, experiments or private monitors into a report.
export function exportDigest(data: OverviewData) {
  const label = data.domain === 'all' ? '全部领域' : data.domain
  const lines = [
    '商机速报 · '+label, data.start+' 至 '+data.end+'（北京时间）',
    '对照期 '+data.previous_start+' 至 '+data.previous_end,
    data.total+' 条需求线索，'+data.groups.length+' 个重复主题，'+data.payment_ids.length+' 条费用线索。',
    '仅为本机收录样本，采集范围会影响数量。费用线索需核实，不能当作成交。',
  ]
  for (const [index,item] of shortlist(data).entries()) {
    const {topic, platforms, rows, payments, reason} = item
    lines.push('', (index+1)+'. '+topic.title+' · '+topic.domain+' · '+reason,
      topic.score+' 分，'+rows.length+' 条代表证据，'+platforms+' 个来源，'+changeLabel(topic)+'。',
      '该领域本期 '+topic.domain_total+' 条样本，上期 '+(topic.previous == null ? '无样本' : topic.previous_domain_total+' 条')+'。',
      '建议追问　'+topic.next_step, '注意　'+topic.caveat)
    const links = new Set<string>()
    for (const row of [...payments, ...rows]) {
      const url = sourceUrl(row.url)
      if (!url || links.has(url)) continue
      links.add(url)
      lines.push(row.date+(row.payment ? ' · '+paymentLabels[row.payment] : '')+'　'+url)
      if (links.size === 3) break
    }
  }
  if (data.payment_ids.length) {
    lines.push('', '最近费用线索（最多五条，含未成组线索）')
    for (const id of data.payment_ids.slice(0,5)) {
      const row = data.evidence[id]
      const url = sourceUrl(row.url)
      if (url && row.payment) lines.push(row.date+' · '+paymentLabels[row.payment]+'　'+url)
    }
  }
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(new Blob([lines.join('\n')+'\n'],{type:'text/plain;charset=utf-8'}))
  anchor.download = '商机速报-'+label+'-'+data.end+'-'+data.days+'天.txt'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
}
