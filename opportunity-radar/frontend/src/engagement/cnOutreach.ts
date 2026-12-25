export type CnPlatform = '知乎' | '小红书'
export type CnKind = '文章' | '回答' | '笔记' | '评论'

export type CnTarget = {
  platform: CnPlatform; target: string; post: string; topic: string; context: string
  draft: string; checked_at: string; domain: string; replied: boolean
}
export type CnPublished = {
  id: number; platform: CnPlatform; kind: CnKind; url: string
  title: string; topic: string; source_target: string; day: string; created_at: string
}
export type CnFeed = { targets: CnTarget[]; published: CnPublished[] }
export type CnRegister = {
  action: 'register'; create_only?: boolean; platform: CnPlatform; kind: CnKind; url: string
  title: string; topic?: string; source_target?: string; day?: string
}
export type CnDelete = { action: 'delete'; id: number }

export type CnReply = {
  id: number; author: string; text: string; posted_at: string; url: string
  draft: string; unread: boolean; replied: boolean; first_seen: string
}
export type CnCheck = {
  checked_at: string; status: 'ok' | 'partial' | 'unavailable'
  metrics: Record<string, number>; note: string
}
export type CnTracked = CnPublished & {
  replies: CnReply[]; checks: CnCheck[]; unread: number
}
export type CnTracking = { items: CnTracked[]; unread: number }
export type CnRead = { action: 'read'; id?: number; published_id?: number; through_id?: number }
