import { postLink } from './commentLink'
import type { Thread } from './inbox'

export type Draft = {
  id:string; domain:string; community:string; title:string; body:string; published?:string
}
type Topic = Draft & {label:string; format:string; basis:string; source:string}
export type DraftBook = {selected:string; drafts:Draft[]}

// Curated writing prompts based on local experiments. The source notes stay in the workspace.
export const topics:Topic[] = [
  {
    id:'shot-list', domain:'视频与剪辑', community:'comfyui', format:'实测分享',
    label:'20 个镜头，23 个文件，怎么还会漏片？',
    basis:'来自虚构的镜头清单练习。13 个镜头可直接选用，其余需要核实，不能据此推断真实漏片率。',
    source:'/research/2026-12-23-fieldwork/index.html#test',
    title:'23 files for 20 shots. What would you check before queuing another run?',
    body:'I put together a small test batch with made-up filenames and review notes. There were 20 planned shots and 23 files. Only 13 shots had a single, approved final that met the requirements.\n\nThree things made the count misleading:\n\n- Searching for S03 also turned up S030, a different shot.\n- S16 had an approved preview but no final render.\n- S20 had two usable finals. Picking one was an editing decision.\n\nI’d check for a rename on S03, look for the final on S16, and leave S20 for the editor. I wouldn’t queue all three again.\n\nI’m exploring a small batch checker. On your last ComfyUI video batch, how did you decide which shots actually needed another run?',
  },
  {
    id:'picks', domain:'视频与剪辑', community:'aifilmmaking', format:'工具对比',
    label:'选片时，一个镜头勾了两版会怎样？',
    basis:'来自三款选片工具的本地实测。人工先标记选用版本，再检查导出结果，未测试自动选片。',
    source:'/research/2026-12-22-lab/index.html#cases',
    title:'When you keep two takes of a shot, how do you tell the editor which one to cut in?',
    body:'I tested three ways of handing off picks using 25 short synthetic clips. I chose the same 15 takes by hand in Circle Take, LetzAI and Video Swarm. All three let me get those picks out.\n\nThe interesting bit came when I went back to Circle Take and circled a second take of shot 7. The exported timeline now had 16 clips. Both takes were there.\n\nThat’s handy for comparing alternatives, but I’d want a separate check before sending the cut to someone expecting one clip per shot.\n\nHow do you keep an alternate handy without having it end up in the edit by mistake?',
  },
  {
    id:'overnight', domain:'视频与剪辑', community:'comfyui', format:'经验征集',
    label:'隔夜跑完一批视频，早上先检查什么？',
    basis:'来自第一轮访谈提纲。关注创作者上一次实际操作，也欢迎已经用脚本解决问题的人分享。',
    source:'/research/2026-12-23-fieldwork/index.html#outreach',
    title:'After an overnight ComfyUI video batch, what do you actually check?',
    body:'I’m exploring a small tool for checking batches, and I’d like to understand how people already handle this.\n\nIf you ran a batch of videos in the last month, could you walk me through the last one? When you opened the output folder, how did you decide what was ready to edit and what, if anything, needed another run?\n\nIf filenames or a script already handle that for you, I’d love to hear what makes them work. No files or screenshots needed.',
  },
]
export function communityName(raw:string) {
  const name = raw.trim().replace(/^\/?r\//i,'')
  return /^[a-zA-Z0-9_]{1,32}$/.test(name) ? name : ''
}
export function watchTopic(draft:Draft) {
  const title = Array.from(draft.title.trim().replace(/\s+/g,' '))
  return title.length>120 ? title.slice(0,119).join('')+'…' : title.join('')
}
export function compatible(draft:Draft, post:Thread) {
  return post.kind==='post' && post.domain===draft.domain &&
    !!postLink(post.post_url,communityName(draft.community)).url
}
export function validBook(book:DraftBook) {
  if (!book || typeof book.selected!=='string' || !Array.isArray(book.drafts)) return false
  return book.drafts.every(x=>x && typeof x.id==='string' && !!x.id && typeof x.domain==='string' &&
    typeof x.community==='string' && typeof x.title==='string' && typeof x.body==='string' &&
    (x.published===undefined || (typeof x.published==='string' && !!x.published &&
      postLink(x.published,communityName(x.community)).url===x.published))) &&
    new Set(book.drafts.map(x=>x.id)).size===book.drafts.length
}
