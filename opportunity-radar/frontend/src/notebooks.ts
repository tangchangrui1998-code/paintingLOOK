import { computed, reactive, readonly, ref } from 'vue'
import { ApiError, post } from './api'
import { browserBooks, keys, labels, object, validData, type BookKey, type Books } from './bookData'
import { hasUnsavedReviews } from './useReviews'
export type { BookKey } from './bookData'

type Entries = Partial<Record<BookKey, {revision:number; value:unknown}>>
const cache:Books = {}
const versions:Partial<Record<BookKey,number>> = {}
const pending = new Set<BookKey>()
let inFlight:Books={}
const recoveryKey='radar.pending.notebooks.v1'
export const interrupted = ref<Books>()
const failure = ref('')
const blocked = reactive(new Map<BookKey, {message:string; conflict:boolean}>())
export const hasConflict = computed(()=>[...blocked.values()].some(e=>e.conflict))
export const canRetry = computed(()=>[...blocked.values()].some(e=>!e.conflict))
const writing = ref(false)
export const restoring = ref(false)
export const restored = ref(false)
const ready = ref(false)
const dirty = ref(false)
export const migrationNotice = ref('')
export const storageError = computed(()=>failure.value || [...blocked].map(([key,err])=>labels[key]+' · '+err.message).join(' '))
export const bookLocked = (key:BookKey) => computed(()=>locked.value || blocked.has(key))
export const bookError = (key:BookKey) => computed(()=>failure.value || blocked.get(key)?.message || '')
export const locked = computed(()=>!ready.value || !!failure.value || restoring.value)
export const saving = computed(()=>writing.value || restoring.value)
export const unsaved = readonly(dirty)

export async function fetchBooks(action:'read'|'previous'='read'):Promise<Books> {
  const {entries}=await post<{entries:Entries}>('notebooks',{action})
  if (!object(entries) || Object.keys(entries).some(k=>!keys.includes(k as BookKey))) throw Error()
  const result:Books={}
  for (const key of keys) {
    const entry=entries[key]
    if (entry===undefined) continue
    if (!entry || !Number.isSafeInteger(entry.revision) || entry.revision<0 || !validData(key,entry.value)) {
      throw Error(labels[key]+'内容无法识别。')
    }
    result[key]=entry.value
  }
  if (action==='read' && !ready.value) {
    for (const key of keys) versions[key]=entries[key]?.revision ?? 0
  }
  return result
}

async function write(action:'save'|'restore', values: Books) {
  const changes:Entries={}
  for (const key of keys) if (key in values) {
    if (!validData(key,values[key])) throw Error('invalid')
    changes[key]={revision:versions[key] ?? 0, value:values[key]}
  }
  const {revisions}=await post<{revisions:Record<BookKey,number>}>('notebooks',{action,changes})
  for (const key of keys) if (changes[key] && revisions[key]!==changes[key].revision+1) throw Error()
  Object.assign(versions,revisions)
}

function describe(error:unknown) {
  if (error instanceof ApiError) {
    if (error.status===409) return '其他窗口已修改同类记录，未覆盖新版本。请先保留改动再刷新。'
    if (error.status===404) return '当前服务不支持本机笔记，请重启雷达后刷新。'
    if (error.status===400 || error.status===413) return '记录未通过格式或大小检查，未写入数据库。'
  }
  return '无法确认本机笔记读写结果，请检查雷达服务。'
}

// A forced refresh can interrupt a request after the user has typed more text.
// Keep only that tab's outstanding changes, only when the document actually goes away.
window.addEventListener('pagehide',()=>{
  if (!writing.value || !dirty.value || interrupted.value) return
  const values={...inFlight,...pendingBooks()}
  try { sessionStorage.setItem(recoveryKey,JSON.stringify({versions,values,inFlight})) }
  catch { /* Storage may be disabled. The beforeunload warning still applies. */ }
})
export function clearInterrupted() {
  try { sessionStorage.removeItem(recoveryKey) } catch { /* Storage may be disabled. */ }
  interrupted.value=undefined
}
async function recoverPending() {
  let raw
  try { raw=sessionStorage.getItem(recoveryKey) } catch { return }
  if (!raw) return
  const prior=JSON.parse(raw)
  if (!object(prior?.values) || !object(prior.versions) || !object(prior.inFlight)) throw Error()
  const changes:Books={}
  let stale=false
  for (const key of keys) {
    if (!(key in prior.values)) continue
    if (!validData(key,prior.values[key])) throw Error()
    const current=JSON.stringify(cache[key])
    if (current===JSON.stringify(prior.values[key])) continue
    if (versions[key]!==prior.versions[key] && !(versions[key]===prior.versions[key]+1 &&
        current===JSON.stringify(prior.inFlight[key]))) stale=true
    changes[key]=prior.values[key]
  }
  if (Object.keys(changes).length) {
    interrupted.value=changes
    if (stale || prior.keep === true) return
    try { await write('save',changes) }
    catch { return } // A concurrent writer may have won during reload. Offer export.
    Object.assign(cache,changes)
    migrationNotice.value='已找回上次刷新时未保存的笔记。'
  }
  clearInterrupted()
}

export async function loadNotebooks() {
  try {
    Object.assign(cache, await fetchBooks())
    await recoverPending()
    const {books, skipped}=browserBooks()
    const migrate:Books={}
    // Never let a stale browser snapshot overwrite a database entry, even an empty one.
    for (const key of keys) if (key in books && !(key in cache) && !(key in (interrupted.value || {}))) migrate[key]=books[key]
    const count=Object.keys(migrate).length
    if (count) {
      await write('save',migrate)
      Object.assign(cache,migrate)
      migrationNotice.value+='已将 '+count+' 类浏览器记录迁入本机数据库，原副本已保留。'
    }
    if (skipped.length) migrationNotice.value+='未能读取'+skipped.join('、')+'，原数据未改动。'
    ready.value=true
  } catch (err) {
    failure.value=describe(err)+' 笔记编辑已暂停。'
  }
}

const clone = <T>(data:T):T => JSON.parse(JSON.stringify(data))
export function readBook<T>(key:BookKey,fallback:T):T {
  return clone((cache[key] ?? fallback) as T)
}

// Linked opportunities and experiments share a transaction. Independent editors
// should keep saving even when another tab holds a newer copy of one book.
function group(key:BookKey):BookKey[] {
  return key==='opportunities' || key==='experiments' ? ['opportunities','experiments'] : [key]
}
async function flush() {
  while (pending.size) {
    const first=[...pending].find(key=>!blocked.has(key))
    if (!first) break
    const batch:Books={}
    for (const key of group(first)) {
      if (!blocked.has(key) && pending.delete(key)) batch[key]=cache[key]
    }
    inFlight=batch
    try { await write('save',batch) }
    catch (err) {
      const problem={message:describe(err),conflict:err instanceof ApiError && err.status===409}
      for (const key of group(first)) {
        if (key in batch) pending.add(key)
        if (pending.has(key) && !blocked.has(key)) blocked.set(key,problem)
      }
    }
    inFlight={}
  }
  dirty.value=!!pending.size
  writing.value=false
}

function schedule() {
  dirty.value=true
  if (!writing.value) {
    writing.value=true
    queueMicrotask(flush)
  }
}

export function saveBook(key:BookKey,value:unknown) {
  if (locked.value || blocked.has(key)) return false
  const next=clone(value)
  if (!validData(key,next)) return false
  cache[key]=next
  pending.add(key)
  schedule()
  return true
}

export function pendingBooks() {
  return Object.fromEntries([...pending].map(k=>[k,cache[k]])) as Books
}

export function retrySave() {
  if (locked.value || writing.value || !canRetry.value) return
  for (const [key,error] of blocked) if (!error.conflict) blocked.delete(key)
  schedule()
}

export function reloadWithChanges() {
  if (locked.value || saving.value || !hasConflict.value) return
  if (hasUnsavedReviews()) throw Error('请先处理未保存的审阅草稿。')
  if (interrupted.value) throw Error('请先处理上次中断的改动，避免覆盖暂存。')
  // Never silently reapply a stale book after loading another tab's version.
  try {
    sessionStorage.setItem(recoveryKey, JSON.stringify({versions,values:pendingBooks(),inFlight:{},keep:true}))
  } catch {
    throw Error('本标签页无法暂存。请导出未保存的类别后手动刷新。')
  }
  dirty.value=false
  location.reload()
}

export function restoreBlocker() {
  if (hasUnsavedReviews()) return '请先回审阅中心处理未保存的审阅草稿，再恢复笔记。'
  if (interrupted.value) return '请先处理上次中断的改动，再恢复笔记。'
  if (locked.value || saving.value || pending.size) return '请先处理未保存的笔记。'
  return ''
}

export async function restoreBooks(values:Books) {
  const reason=restoreBlocker()
  if (reason) throw Error(reason)
  restoring.value=true
  try { await write('restore',values) }
  catch (err) {
    restoring.value=false
    throw Error(describe(err))
  }
  // All KeepAlive editors must read the committed version, even if navigation
  // is delayed or blocked. The status dialog remains visible until reload.
  restored.value=true
  location.reload()
}

window.addEventListener('beforeunload',event=>{
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue=true
})
