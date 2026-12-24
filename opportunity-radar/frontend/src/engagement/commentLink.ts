import type { Thread } from './inbox'

const invalid = (error:string, share='') => ({error, share, url:''})

// Only deliberate clicks on allowlisted Reddit links can leave the workspace.
function redditPath(input:string, kind:string) {
  const raw = input.trim()
  if (!raw) return invalid('请粘贴你发布的'+kind+'链接。')
  const host = /^https:\/\/(?:(?:www|old|m)\.)?reddit\.com(?=\/)/i
  if (!host.test(raw) || raw.length>2048 || /[\s\\\x00-\x1f<>]/.test(raw))
    return invalid('请使用 https://www.reddit.com 开头的'+kind+'永久链接。')
  const path = raw.split(/[?#]/,1)[0].replace(host,'')
  if (/^\/r\/[a-zA-Z0-9_]{1,32}\/s\/[a-zA-Z0-9]+\/?$/.test(path))
    return invalid('这是分享短链。打开后，复制地址栏里的'+kind+'链接粘贴回来。', 'https://www.reddit.com'+path)
  return path
}

export function postLink(input:string, community:string) {
  const path = redditPath(input,'主帖')
  if (typeof path!=='string') return path
  const m = /^\/r\/([a-zA-Z0-9_]{1,32})\/comments\/([a-zA-Z0-9]{1,32})(?:\/([\p{L}\p{N}_-]+))?\/?$/u.exec(path)
  if (!m || m[3]?.toLowerCase()==='comment') return invalid('请复制主帖地址，不要使用单条评论的链接。')
  if (m[1].toLowerCase()!==community.toLowerCase()) return invalid('链接来自 r/'+m[1]+'，请核对发帖社区。')
  return {url:('https://www.reddit.com/r/'+m[1]+'/comments/'+m[2]+'/').toLowerCase(), error:'', share:''}
}

// Match backend.watches.permalink locally.
export function commentLink(input:string, threads:Thread[], current?:Thread) {
  const path = redditPath(input,'评论')
  if (typeof path!=='string') return path
  const match = /^\/r\/([a-zA-Z0-9_]{1,32})\/comments\/([a-zA-Z0-9]{1,32})\/[\p{L}\p{N}_-]+\/([a-zA-Z0-9]{1,32})\/?$/u.exec(path)
  if (!match) return invalid('缺少评论编号。请打开你自己的评论，复制完整地址。')
  const post = ('https://www.reddit.com/r/'+match[1]+'/comments/'+match[2]+'/').toLowerCase()
  const url = post+'comment/'+match[3].toLowerCase()+'/'
  if (current && current.post_url!==post) return invalid('这条评论来自其他帖子，请粘贴当前帖子下的追问。')
  if (!current && threads.some(t=>t.kind==='post' && t.post_url===post))
    return invalid('主帖已在跟踪中，请打开原记录，选择「记录我的追问」。')
  if (threads.some(t=>t.comment_url===url || t.mine.some(m=>m.url===url)))
    return invalid('这条评论已经登记过了，无需重复添加。')
  if (current && (current.parent_url===url || current.replies.some(r=>r.url===url)))
    return invalid('这是对方的评论，请粘贴你自己的追问链接。')
  return {url, error:'', share:''}
}
