export interface Topic {
  topic: string
  askers: number
  builders: number
  accounts: number
  links: { day: string; pr: boolean; number: number; title: string }[]
}

export interface Repository {
  id: number
  name: string
  day: string
  pool: string
  language: string
  intro: string
  introZh?: string
  license: string
  created: string
  stars: number
  forks: number
  stars1?: number | null
  stars7?: number | null
  forks7?: number | null
  accel?: number | null
  sample?: {
    day: string
    issues: number
    prs: number
    closed: number
    capped: boolean
    topics: Topic[]
  }
}

export interface DiscoveryData {
  today?: string
  discovery?: {
    repos?: Repository[]
    status?: { problems?: string[]; attempt?: string; sampled?: number; domain?: string }
  }
}

export const repoUrl = (name: string) => 'https://github.com/' + name
