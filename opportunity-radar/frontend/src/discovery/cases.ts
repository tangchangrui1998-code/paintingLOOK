import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { api, explain } from '../api'
import { inScope } from '../domains'

export type CaseAction = 'flag' | 'unflag' | 'request' | 'cancel'
type Study = { date:string; product:string; design:string; distribution:string; monetization:string;
  limits:string; test:string; urls:string[] }
export type RepoCase = { id:number; name:string; intro:string; day:string; flagged:boolean; domain?:string;
  requested:string; study:Study|null }
export type CaseFeed = {items:RepoCase[]}

// Unlike browser-only experiment notes, these flags must be visible to the local daily review.
const items = shallowRef<RepoCase[]>([])
const scoped = computed(()=>items.value.filter(item=>inScope(item.domain)))
const byId = computed(()=>new Map(items.value.map(item=>[item.id,item])))
const error = ref('')
const ready = ref(false)
const busy = ref(0)
let version = 0

async function refresh(){
  if (busy.value) return
  const call = ++version
  try {
    const data = await api.repoCases()
    if (call !== version) return
    items.value = data.items
    ready.value = true
    error.value = ''
  } catch (cause) { if (call === version) error.value = explain(cause) }
}
export async function changeCase(id:number, action:CaseAction){
  if (busy.value) return
  busy.value = id
  version++
  try {
    items.value = (await api.updateCase(id,action)).items
    ready.value = true
    error.value = ''
  } catch (cause) { error.value = explain(cause) }
  finally { busy.value=0 }
}
export function useCases(){
  let active=false
  function enter(){
    if(active) return
    active=true
    void refresh()
    window.addEventListener('focus',refresh)
  }
  function leave(){
    active=false
    window.removeEventListener('focus',refresh)
  }
  onMounted(enter)
  onActivated(enter)
  onDeactivated(leave)
  onUnmounted(leave)
  return { items:scoped, byId, ready, error, busy, refresh }
}
export const caseBusy = busy
export const caseIndex = byId
