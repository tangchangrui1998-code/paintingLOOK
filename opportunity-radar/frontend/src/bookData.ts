import { validBook, type DraftBook } from './engagement/postDrafts'
import { validate as validFollow } from './engagement/follow'
import { validExperiment, validLinks } from './discovery/checkLinks'
import { validMonitors } from './monitor/schema'

export const labels = {
  experiments:'实验记录', opportunities:'机会关联', ideas:'机会笔记', interviews:'匿名访谈',
  outreach:'交流进度', posts:'发帖草稿', replies:'回复草稿', followup:'匿名跟进',
  monitors:'需求监测',
}
export type BookKey = keyof typeof labels
export type Books = Partial<Record<BookKey, unknown>>
export const keys = Object.keys(labels) as BookKey[]
const legacy: Partial<Record<BookKey, string>> = {
  experiments:'radar.v1.experiments', ideas:'radar.v1.ideas', posts:'radar.posts.v1',
  interviews:'radar.reelpreflight.interviews.v1', outreach:'radar.reelpreflight.outreach.v1',
  replies:'radar.reply.drafts.v1', followup:'radar.reelpreflight.followup.v1',
}
export function object(x:unknown): x is Record<string,unknown> {
  return !!x && typeof x === 'object' && !Array.isArray(x)
}
const unique = (rows: {id:unknown}[]) => new Set(rows.map(x => x.id)).size === rows.length
const optional = (row:Record<string,unknown>, fields:string[], type:string) =>
  fields.every(k => row[k] === undefined || typeof row[k] === type)

export function validData(key: BookKey, value: unknown): boolean {
  switch (key) {
    case 'experiments': return Array.isArray(value) && value.every(validExperiment) && unique(value)
    case 'opportunities': return validLinks(value)
    case 'ideas': return object(value) && Object.values(value).every(x =>
      object(x) && typeof x.note==='string' && typeof x.stage==='string')
    case 'interviews': return Array.isArray(value) && value.every(x =>
      object(x) && typeof x.id==='number' && x.id>0 && Number.isSafeInteger(x.id) && typeof x.note==='string' &&
      optional(x,['qualified','trial','loss','accepted'],'boolean')) && unique(value)
    case 'outreach': return object(value) && Object.values(value).every(x =>
      object(x) && optional(x,['draft','invite','notes','stage'],'string'))
    case 'posts': return validBook(value as DraftBook)
    case 'replies': return object(value) && Object.values(value).every(v=>typeof v==='string')
    case 'followup': return Array.isArray(value) && value.every(validFollow) && unique(value)
    case 'monitors': return validMonitors(value)
  }
}

export function countRows(value:unknown) {
  return Array.isArray(value) ? value.length : object(value)
    ? (Array.isArray(value.drafts) ? value.drafts.length : Object.keys(value).length) : 0
}

function upgrade(key:BookKey, value:unknown) {
  if (key==='experiments' && Array.isArray(value)) {
    value = value.map(row => object(row) && row.id===undefined
      ? {...row, id:crypto.randomUUID?.() || crypto.getRandomValues(new Uint32Array(4)).join('-')} : row)
  }
  if (!validData(key,value)) throw Error(labels[key]+'格式有误，未恢复。')
  return value
}

/** Only known notebook keys are read. The original browser copy is never deleted or updated. */
export function browserBooks() {
  const books:Books = {}
  const skipped:string[] = []
  for (const key of keys) {
    const name=legacy[key]
    if (!name) continue
    let raw
    try { raw=localStorage.getItem(name) }
    catch { return {books:{}, skipped:['浏览器存储']} }
    if (raw===null) continue
    try { books[key]=upgrade(key,parseJSON(raw)) }
    catch { skipped.push(labels[key]) }
  }
  return {books, skipped}
}

const format = 'radar.notebooks.v1'
export function downloadBooks(books:Books, title='radar-private') {
  const data = JSON.stringify({format, savedAt:new Date().toISOString(), books})
  const el=document.createElement('a')
  el.href=URL.createObjectURL(new Blob([data],{type:'application/json'}))
  el.download=title+'-'+new Date().toISOString().slice(0,10)+'.json'
  el.click()
  window.setTimeout(()=>URL.revokeObjectURL(el.href),2000)
}

function parseJSON(raw:string):unknown {
  return JSON.parse(raw, (name,value) => {
    if (['__proto__','prototype','constructor'].includes(name)) throw Error('文件包含无效字段。')
    return value
  })
}

export function parseBackup(raw:string):Books {
  const data=parseJSON(raw)
  // Original offline experiments and anonymous-interview downloads were plain arrays.
  if (Array.isArray(data) && data.length) {
    const key=object(data[0]) && 'url' in data[0] ? 'experiments' : 'interviews'
    return {[key]:upgrade(key,data)}
  }
  if (!object(data) || data.format!==format || !object(data.books) ||
      !Object.keys(data.books).length || Object.keys(data.books).some(key=>!keys.includes(key as BookKey))) {
    throw Error('请选择雷达笔记备份、实验或访谈 JSON 文件。')
  }
  const books:Books={}
  for (const key of keys) if (key in data.books) books[key]=upgrade(key,data.books[key])
  return books
}
