export type Lead = {url: string; title: string; excerpt: string; state?: string | null}
export type Need = {date: string; source: string; topic: string; pay: string; note: string; url: string}
export type CaseStudy = {
  name: string; area: string; title: string; amount: string; basis: string; design: string
  path: string; limits: string; test: string; urls: string[]; recorded: string
}
export type Product = {
  name: string; group: string; feature: string; price: string; alternative: string
  complaint: string; review: string; url: string; recorded: string
}
export type Change = {date: string; name: string; field: string; old: string; new: string; url: string}
export type Idea = {
  name: string; topic: string; target: string; test: string; risk: string; stop: string
  stage: string; links?: string[]
}
export interface MarketData {
  today: string
  needs: Need[]
  leads: Lead[]
  products: Product[]
  changes: Change[]
  ideas: Idea[]
  discovery: {income: CaseStudy[]}
  mirror?: boolean
}

export function options(values: string[]) {
  return Array.from(new Set(values)).sort((a, b) => a.localeCompare(b, 'zh-CN'))
}

export function within(date: string, today: string, days: number) {
  const age = (Date.parse(today) - Date.parse(date)) / 86400000
  return age >= 0 && age < days
}

export function matches(query: string, parts: string[]) {
  const text = parts.join(' ').toLowerCase()
  return query.toLowerCase().trim().split(/\s+/u).every(term => text.includes(term))
}

export function sourceUrl(value: string) {
  try {
    const url = new URL(value)
    if (url.protocol === 'https:' && !url.username && !url.password) return url.href
  } catch { /* An invalid or missing source is never rendered as an active link. */ }
}
