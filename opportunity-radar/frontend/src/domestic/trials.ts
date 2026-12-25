import { shallowRef } from 'vue'

export const goalNames = { replies:'独立回复', chats:'私信', orders:'拍下', paid:'付款', revenue:'实收（元）' }
export type Goal = keyof typeof goalNames
export const metricNames = {
  posts:'发布登记', replies:'独立回复', views:'浏览', wants:'想要',
  chats:'私信', orders:'拍下', paid:'付款', refunds:'退款', revenue:'实收（元）',
}
type Counts = Partial<Record<keyof typeof metricNames, number>>
type Publication = { id:number; url:string; title:string; platform:string; kind:string; day:string }
type Listing = { id:number; title:string; price:number; price_id:number; first_round:boolean; trial_id:number|null }
export type TrialSeed = {
  idea:string; hypothesis?:string; stop_rule?:string; url?:string; observation?:number; revision?:number
}
export type Trial = TrialSeed & {
  id:number; idea_id:number; version:number; goal:Goal; target:number
  opened_at:string; closed_at:string|null; decision:string|null; conclusion:string|null
  totals:Counts; posts:(Publication & {replies:number})[]
  rounds:{id:number; title:string; price:number; url:string; opened_at:string; closed_at:string|null
    delta:Counts; baseline:Counts; include_history:number}[]
}
export type TrialFeed = {
  items:Trial[]; selected?:number; listings:Listing[]
  published:(Publication & {trial_id:number|null})[]
}

// The link and any original query parameters stay out of browser history.
export const trialSeed = shallowRef<TrialSeed>()
export function beginTrial(seed:TrialSeed) {
  trialSeed.value = seed
  location.hash = 'cn-experiments'
}
