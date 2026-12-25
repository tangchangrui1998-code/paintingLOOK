export type XianyuMetrics = {
  views?: number; wants?: number; likes?: number; comments?: number
  chats?: number; orders?: number; paid?: number; refunds?: number; revenue?: number
}
export type XianyuCheck = {
  id: number; checked_at: string; source: 'dsh' | 'user'
  metrics: XianyuMetrics; note: string
}
export type XianyuPrice = {
  id: number; changed_at: string; price: number; title: string; day: string; offer: string
}
export type XianyuListing = {
  id: number; url: string; title: string; price: number; offer: string
  day: string; created_at: string; metrics: XianyuMetrics
  history: XianyuCheck[]; history_count: number; price_history: XianyuPrice[]; updated_at: string
}
export type XianyuFeed = { items: XianyuListing[] }
export type XianyuChange =
  | { action: 'register'; url: string; title: string; price: number; offer?: string; day?: string }
  | { action: 'metrics'; id: number; chats?: number; orders?: number; paid?: number
      refunds?: number; revenue?: number; note?: string; expected?: Record<string, number | null> }
  | { action: 'delete'; id: number }
