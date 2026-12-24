import type { Thread } from './inbox'

// Match backend.watches.permalink locally. Only a deliberate click opens a share link.
export function commentLink(input:string, threads:Thread[], current?:Thread) {
  const raw = input.trim()
  const invalid = (error:string, share='') => ({error, share, url:''})
  if (!raw) return invalid('请粘贴你发布的评论链接。')
  const host = /^https:\/\/(?:(?:www|old|m)\.)?reddit\.com(?=\/)/i
  if (!host.test(raw) || raw.length>2048 || /[\s\\\x00-\x1f<>]/.test(raw))
    return invalid('请使用 https://www.reddit.com 开头的评论永久链接。')
  const path = raw.split(/[?#]/,1)[0].replace(host,'')
  if (/^\/r\/[a-zA-Z0-9_]{1,32}\/s\/[a-zA-Z0-9]+\/?$/.test(path))
    return invalid('这是分享短链。打开后，复制地址栏里的评论链接粘贴回来。', 'https://www.reddit.com'+path)
  const match = /^\/r\/([a-zA-Z0-9_]{1,32})\/comments\/([a-zA-Z0-9]{1,32})\/[\p{L}\p{N}_-]+\/([a-zA-Z0-9]{1,32})\/?$/u.exec(path)
  if (!match) return invalid('缺少评论编号。请打开你自己的评论，复制完整地址。')
  const post = ('https://www.reddit.com/r/'+match[1]+'/comments/'+match[2]+'/').toLowerCase()
  const url = post+'comment/'+match[3].toLowerCase()+'/'
  if (current && current.post_url!==post) return invalid('这条评论来自其他帖子，请粘贴当前帖子下的追问。')
  if (threads.some(t=>t.comment_url===url || t.mine.some(m=>m.url===url)))
    return invalid('这条评论已经登记过了，无需重复添加。')
  if (current && (current.parent_url===url || current.replies.some(r=>r.url===url)))
    return invalid('这是对方的评论，请粘贴你自己的追问链接。')
  return {url, error:'', share:''}
}
