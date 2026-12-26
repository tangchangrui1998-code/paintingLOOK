import type { Reference } from './types'

export function fact(item: Reference) {
  // Ledger titles may be identical category names. Show the concrete task in
  // the list, but always pass the untouched title through the revision check.
  return item.kind === '需求证据' && item.excerpt.startsWith('事实摘要 · ')
    ? item.excerpt.split('\n')[0].slice('事实摘要 · '.length) : ''
}
export function snippet(item: Reference) {
  return fact(item) ? item.excerpt.split('\n').slice(1).join(' ').replace(/^费用证据 · 未核实付费$/, '')
    : item.excerpt.replace(/^###? [^\n]+\n/, '')
}
export function repository(url: string) {
  return /^https:\/\/github\.com\/[\w.-]+\/([\w.-]+)\/issues\/(\d+)/i.exec(url)?.slice(1).join(' #')
}
