export const dshPlatforms = ['小红书', '知乎', '闲鱼'] as const
export const dshIntervals = [1, 3, 6, 12, 24, 48] as const
type Platform = typeof dshPlatforms[number]
type Trigger = 'manual' | 'schedule'

export type DshConfig = {
  enabled: boolean
  hours: typeof dshIntervals[number]
  platforms: Platform[]
  queries: string[]
  per_platform: number
}
type Check = { id: number; platform: Platform; url: string; checked_at: string | null }
type Sheet = { id: number; created_at: string; trigger: Trigger }
export type DshFeed = {
  config: DshConfig
  version: number
  next_at: string | null
  pending: (Sheet & {
    search: { platform: Platform; query: string; limit: number }[]
    cn_check: Check[]
    xianyu_check: Check[]
  }) | null
  recent: (Sheet & { finished_at: string; outcome: 'done' | 'skip' })[]
}
