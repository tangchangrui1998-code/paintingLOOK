export type XianyuMetrics = {
  views?: number; wants?: number; likes?: number; comments?: number
  chats?: number; orders?: number; paid?: number; refunds?: number; revenue?: number
}
export type XianyuCheck = {
  id: number; checked_at: string; source: 'dsh' | 'user'
  metrics: XianyuMetrics; note: string
}
export type XianyuListing = {
  id: number; url: string; title: string; price: number; offer: string
  day: string; created_at: string; metrics: XianyuMetrics
  history: XianyuCheck[]; updated_at: string
}
export type XianyuFeed = { items: XianyuListing[] }
export type XianyuChange =
  | { action: 'register'; url: string; title: string; price: number; offer?: string; day?: string }
  | { action: 'metrics'; id: number; chats?: number; orders?: number; paid?: number
      refunds?: number; revenue?: number; note?: string }
  | { action: 'delete'; id: number }
