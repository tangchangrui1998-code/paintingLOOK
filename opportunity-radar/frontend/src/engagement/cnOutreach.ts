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
  action: 'register'; platform: CnPlatform; kind: CnKind; url: string
  title: string; topic?: string; source_target?: string; day?: string
}
export type CnDelete = { action: 'delete'; id: number }
