import { computed, onActivated, onDeactivated, ref, shallowRef } from 'vue'
import { api, explain } from '../api'

type Target = {id:string; post:string; target:string; answered:boolean; kind?:'post'|'comment'}
type Pick = {post:string; target:string; topic:string; context:string; draft:string; checked_at:string; domain?:string}
export type HandOff = { tracked:Target[]; invalid:number; picks:Pick[] }

// Discovery provided normalized Reddit paths but kept the original letter case.
// GitHub and Hacker News keys must stay unchanged.
export function targetKey(url:string){
  return url.startsWith('https://www.reddit.com/r/') ? url.toLowerCase() : url
}

export function useHandoff(){
  const data = shallowRef<HandOff>()
  const error = ref('')
  const now = ref(Date.now())
  let seq = 0
  let timer:number|undefined
  async function refresh(){
    const n=++seq
    now.value=Date.now()
    try {
      const fresh=await api.outreach()
      if (n!==seq) return
      data.value=fresh
      error.value=fresh.invalid ? '有跟踪记录无法读取，请先在「我的回复」核对。' : ''
    } catch(cause){ if(n===seq) error.value=explain(cause) }
  }
  onActivated(()=>{
    void refresh()
    timer=window.setInterval(refresh,60000)
    window.addEventListener('focus',refresh)
  })
  onDeactivated(()=>{
    window.clearInterval(timer)
    window.removeEventListener('focus',refresh)
    seq++
  })
  function tracked(url:string){
    const canonical = targetKey(url)
    return data.value?.tracked.find(t=>t.target===canonical) ||
      data.value?.tracked.find(t=>canonical.startsWith(t.post))
  }
  const picks=computed(()=>error.value?[]:(data.value?.picks || []).filter(x=>{
    const age=now.value-Date.parse(x.checked_at)
    return age>=0 && age<86400000
  }))
  return { data, picks, tracked, error, refresh }
}
