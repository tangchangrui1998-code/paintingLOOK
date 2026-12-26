<script setup lang="ts">
import { computed, nextTick, onActivated, ref, watch } from 'vue'
import { explain } from '../api'
import Glyph from '../components/Glyph.vue'
import { autosave, bjTime, revealTicket, useNotice } from './shared'
import { checkLabel, checkLabels, lastCheck as last, recordedReplies, unreadCount as count, type Change, type Check, type ReplyInbox, type Thread } from './inbox'
import ReplyEditor from './ReplyEditor.vue'
import DraftBox from './DraftBox.vue'

const props = defineProps<{inbox:ReplyInbox; target?:string|null}>()
const {data, unread, busy, loading, refresh, change, error} = props.inbox
const {notice, flash} = useNotice()
const {records:drafts, warning, locked} = autosave<Record<string,string>>('replies', {})
const editor = ref<InstanceType<typeof ReplyEditor>>()
const selected = ref('')
const filter = ref<'all'|'unread'|'pending'|'active'|'ended'>('all')
const list = ref<HTMLElement>()
const query = ref('')
const scope = ref('')
const failure = ref('')
const kinds = {direct:'直接回复',nested:'后续讨论',unknown:'收到回复'}
const closed = (t:Thread)=>['locked','deleted'].includes(last(t)?.status)
const state = (t:Thread)=>closed(t) ? checkLabel(t) : t.paused?'已暂停':t.active?'跟踪中':'已到期'
const incomplete = (t:Thread)=>['partial','unavailable'].includes(last(t)?.status)
const pending = (t:Thread)=>t.active && (!last(t) || incomplete(t))
const time = (stamp:string)=>stamp.length>10 ? bjTime(stamp) : stamp
const source = (kind:Check['source'])=>kind==='manual'?'手动检查':'复核'
function summary(c:Check) {
  if (c.summary && c.summary_at && (c.summary_at!==c.checked_at || (c.summary_source && c.summary_source!==c.source))) {
    return time(c.summary_at)+' '+source(c.summary_source || c.source)+'摘要 · '+c.summary
  }
  return c.summary
}
const community = (t:Thread)=>'r/'+t.post_url.split('/')[4]
const matchesSearch = (t:Thread)=>(t.topic+' '+community(t)).toLowerCase().includes(query.value.trim().toLowerCase())
const threads = computed(() => data.value?.threads || [])
const active = computed(() => threads.value.filter(t=>t.active).length)
const pendingCount = computed(()=>threads.value.filter(pending).length)
const headline = computed(()=>{
  if (unread.value) return unread.value+' 条未读回复'
  if (error.value || data.value?.invalid) return '本机记录不完整'
  if (pendingCount.value) return pendingCount.value+' 条讨论待核实'
  return threads.value.length ? '本机暂无未读回复' : '跟踪公开讨论'
})
const shown = computed(() => threads.value.filter(t => (!scope.value || t.domain===scope.value) && (
  filter.value==='all' || (filter.value==='active' && t.active) ||
  (filter.value==='pending' && pending(t)) ||
  (filter.value==='ended' && !t.active) || (filter.value==='unread' && count(t))
) && matchesSearch(t))
.sort((a,b)=>Number(!!count(b))-Number(!!count(a)) || Number(b.active)-Number(a.active) ||
  (last(b)?.checked_at||b.posted_day_bjt).localeCompare(last(a)?.checked_at||a.posted_day_bjt)))
const current = computed(()=>shown.value.find(t=>t.id===selected.value) || shown.value[0])
const timeline = computed(()=>{
  const t=current.value
  if (!t) return []
  return [
    ...t.replies.map(reply=>({url:reply.url, date:reply.posted_at||reply.detected, reply, note:''})),
    ...t.mine.map(m=>({url:m.url, date:m.day, reply:null, note:m.note})),
  ].sort((a,b)=>b.date.localeCompare(a.date))
})
revealTicket(list,current,'[aria-current=true]')
function reset(id=''){
  scope.value=''
  query.value=''
  filter.value='all'
  selected.value=id
  failure.value=''
}
function openTarget(){
  if (props.target) reset(props.target)
  else if (unread.value && !shown.value.some(count)) reset()
}
onActivated(openTarget)
watch(()=>props.target,openTarget)
function saved(id:string){
  const item = threads.value.find(t=>t.id===id)
  if (item) {
    if (scope.value && scope.value!==item.domain) scope.value=''
    if (!matchesSearch(item)) query.value=''
    if (!shown.value.includes(item)) filter.value='all'
    selected.value=id
  }
  failure.value=''
  flash(item && !item.active ? '已保存到本机，当前不纳入每日核查。' : '已保存到本机')
}
async function act(action:Change){
  if (busy.value) return
  failure.value=''
  const id=current.value?.id
  if(id) selected.value=id
  try {
    const next = await change(action)
    const item = next.threads.find(t=>t.id===id)
    if(action.action==='check' && item) flash(checkLabel(item))
    else if(action.action==='read') flash('已标为已读')
    else flash('跟踪设置已更新')
    await nextTick()
    if(!shown.value.length) reset(id)
  } catch(cause) {failure.value=explain(cause)}
}
</script>
<template>
  <div class="engagement">
    <div class="eg-stack">
      <div v-if="error" class="eg-warn between" role="alert">
        <span>读取跟踪记录失败。{{data?'保留上次内容。':''}}{{error}}</span>
        <button class="text-btn" @click="refresh">重新读取</button>
      </div>
      <div v-if="data?.invalid" class="eg-warn" role="alert">{{data.invalid}} 份跟踪记录无法读取，当前列表和未读数可能不完整。</div>
      <div class="surface state-panel" v-if="!data && !error">正在读取本机跟踪记录…</div>
      <template v-if="data">
        <div class="between heading">
          <div>
            <h2>{{headline}}<small>{{active}} 条讨论跟踪中<span v-if="unread && pendingCount"> · {{pendingCount}} 条待核实</span></small></h2>
            <p class="eg-caption">「刷新记录」只读本机，每分钟自动刷新。「检查 Reddit」匿名查询当前讨论并保存结果。</p>
            <details class="eg-caption">
              <summary>定时核查与浏览器复核</summary>
              <p>每日 09:00（北京时间）为计划核查时间，需本机 Codex 定时任务启用、电脑运行且联网。匿名查询受限时，Codex 可在浏览器中复核。实际结果见下方检查记录。</p>
            </details>
          </div>
          <div class="eg-flex">
            <button class="text-btn" :disabled="!!busy || loading" @click="refresh"><Glyph name="sync"/>刷新记录</button>
            <a class="text-btn" href="#posts"><Glyph name="note"/>登记主帖</a>
            <button class="btn primary" :disabled="!!busy" @click="editor?.open('add')">＋ 跟踪新讨论</button>
          </div>
        </div>
        <div v-if="threads.length" class="eg-flex controls">
          <input v-model="query" type="search" aria-label="搜索跟踪讨论" placeholder="搜索主题或社区">
          <select v-model="scope" aria-label="筛选讨论领域">
            <option value="">全部领域</option>
            <option v-for="d in new Set(threads.map(t=>t.domain).filter(Boolean))" :key="d" :value="d">{{d}}</option>
          </select>
          <select v-model="filter" aria-label="筛选跟踪状态">
            <option value="all">全部讨论</option>
            <option value="unread">有未读回复</option>
            <option value="pending">待核实</option>
            <option value="active">跟踪中</option>
            <option value="ended">已暂停或结束</option>
          </select>
          <small role="status">{{shown.length}} 条讨论</small>
        </div>
        <div v-if="failure" class="notice error" role="alert">{{failure}}</div>
        <div v-if="warning" class="eg-warn" role="alert">{{warning}}</div>
        <div v-if="notice" class="eg-soft" role="status">{{notice}}</div>
        <div class="eg-split" v-if="current">
          <div class="surface eg-list" aria-label="我的讨论" ref="list">
            <button v-for="t in shown" :key="t.id" class="eg-ticket" :aria-current="current.id===t.id"
              @click="selected=t.id;failure=''">
              <span class="between"><small>{{community(t)}}{{t.kind==='post'?' · 我的主帖':''}}</small><b v-if="count(t)" class="reply-badge">{{count(t)}}</b></span>
              <strong>{{t.topic}}</strong><small>{{t.domain}}</small>
              <span class="between">
                <span class="badge" :class="{watch:t.active}">{{state(t)}}</span>
                <small v-if="recordedReplies(t)">{{recordedReplies(t)}}</small>
              </span>
              <small :class="{pending:pending(t)}">{{checkLabel(t)}}<template v-if="last(t)"> · {{last(t).day}}</template></small>
            </button>
          </div>
          <article class="eg-panel" :key="current.id">
            <div class="between">
              <div class="eg-flex"><span class="badge" :class="{watch:current.active}">{{state(current)}}</span><small>{{community(current)}} · 跟踪至 {{current.until}}</small></div>
              <div class="eg-flex" v-if="!closed(current)">
                <button v-if="current.active || (current.paused && current.until>=data.today)" class="text-btn"
                  :disabled="!!busy" @click="act({action:'pause',id:current.id,paused:!current.paused})">{{current.paused?'恢复跟踪':'暂停跟踪'}}</button>
                <button class="text-btn" :disabled="!!busy" @click="editor?.open('extend', current)">调整期限</button>
              </div>
            </div>
            <h2 class="eg-gap">{{current.topic}}</h2>
            <div class="eg-flex links">
              <a class="btn primary" :href="current.comment_url" target="_blank" rel="noopener noreferrer">{{current.kind==='post'?'我的主帖':'我的评论'}} <Glyph name="open"/></a>
              <a v-if="current.parent_url" :href="current.parent_url" target="_blank" rel="noopener noreferrer">上级评论</a>
              <a v-if="current.kind!=='post'" :href="current.post_url" target="_blank" rel="noopener noreferrer">原帖</a>
              <button class="text-btn" :disabled="!!busy" @click="editor?.open('continue', current)">＋ 记录我的追问</button>
            </div>
            <div class="between last-check" :class="incomplete(current) ? 'eg-warn' : 'eg-soft'">
              <div>
                <b v-if="last(current)">{{checkLabel(current)}} · {{source(last(current).source)}} · {{time(last(current).checked_at || last(current).day)}}</b>
                <b v-else>尚未核查<span v-if="current.verified_at"> · 首次核对 {{time(current.verified_at)}}</span></b>
                <p v-if="incomplete(current)">
                  {{last(current).status==='partial'?'仅核实了部分内容，可能还有其他回复。':'本次未能确认是否有新回复。'}}
                  <template v-if="current.replies.length">已保留 {{current.replies.length}} 条已记录的回复。</template>
                  <a :href="current.comment_url" target="_blank" rel="noopener noreferrer">在浏览器中核对 ↗</a>
                </p>
                <p v-else-if="last(current)?.status==='ok' && !current.replies.length">截至本次核查，未发现回复。</p>
                <p v-else-if="!last(current)">{{current.baseline || '等待首次核查，登记链接不会触发联网。'}}</p>
                <p v-if="last(current)?.summary">{{summary(last(current))}}</p>
                <p v-if="!current.checks.length && current.visibility">{{current.visibility}}</p>
              </div>
              <button v-if="current.active" class="btn" :disabled="!!busy"
                title="匿名查询 Reddit 公开接口，核实的回复和检查状态会保存在本机"
                @click="act({action:'check',id:current.id})"><Glyph name="sync" :class="{spin:busy==='check'}"/>{{busy==='check'?'正在检查…':'检查 Reddit'}}</button>
            </div>
            <div class="between eg-gap">
              <h3>讨论记录</h3>
              <button class="text-btn" v-if="count(current)" :disabled="!!busy"
                @click="act({action:'read',id:current.id,keys:current.replies.filter(r=>r.unread).map(r=>r.key)})">本讨论全部标为已读</button>
            </div>
            <small>按时间倒序。草稿保存在本机数据库，需自行到 Reddit 发布。</small>
            <section v-for="{reply,url,date,note} in timeline" class="event" :class="{unseen:reply?.unread}" :key="url">
              <div class="between">
                <div class="eg-flex">
                  <b>{{reply?kinds[reply.kind]:'我已追问'}}</b><small>{{time(date)}}</small>
                  <span v-if="reply?.unread" class="badge fresh">未读</span>
                </div>
                <button v-if="reply?.unread" class="text-btn" :disabled="!!busy"
                  @click="act({action:'read',id:current.id,keys:[reply.key]})">标为已读</button>
              </div>
              <p v-if="reply">{{reply.summary || '已发现回复，等待核实内容。可先查看原文。'}}</p>
              <p v-else-if="note">{{note}}</p>
              <p v-if="reply?.impact" class="eg-caption">对判断的影响 · {{reply.impact}}</p>
              <a class="text-btn" :href="url" target="_blank" rel="noopener noreferrer">{{reply?'查看回复并继续讨论':'查看我的追问'}} <Glyph name="open"/></a>
              <details v-if="reply">
                <summary>{{reply.draft?'查看建议与编辑英文追问':'写英文追问'}}</summary>
                <DraftBox label="英文追问草稿" :value="drafts[reply.key]" :initial="reply.draft" :disabled="locked"
                  @edit="drafts[reply.key]=$event" @reset="delete drafts[reply.key]"/>
              </details>
            </section>
            <section class="event">
              <div class="eg-flex"><b>{{current.kind==='post'?'我已发帖':'我已回复'}}</b><small>{{current.posted_day_bjt}}</small></div>
              <p v-if="current.baseline && current.checks.length">{{current.baseline}}</p>
              <a class="text-btn" :href="current.comment_url" target="_blank" rel="noopener noreferrer">{{current.kind==='post'?'查看我的主帖':'查看最初评论'}} <Glyph name="open"/></a>
            </section>
            <details class="eg-row" v-if="current.checks.length">
              <summary>检查记录 · {{current.checks.length}} 天</summary>
              <div v-for="c in current.checks" :key="c.day" class="log">
                <small>{{time(c.checked_at || c.day)}} · {{source(c.source)}} · {{checkLabels[c.status]}}</small>
                <p v-if="c.summary">{{summary(c)}}</p>
              </div>
            </details>
          </article>
        </div>
        <section v-else class="eg-panel eg-body">
          <h3>{{threads.length?'没有匹配的讨论':'还没有跟踪的讨论'}}</h3>
          <button v-if="threads.length" class="text-btn eg-gap" @click="reset()">清除筛选</button>
          <p v-else>在 Reddit 发布评论后，用「跟踪新讨论」登记评论。发布主帖请前往<a href="#posts">主动发帖</a>。</p>
        </section>
      </template>
      <ReplyEditor ref="editor" :inbox="inbox" :scope="scope" @saved="saved"/>
    </div>
  </div>
</template>
<style scoped>
.heading h2 small{margin-left:14px;font-weight:400}
.heading p,.event p,.log{margin-top:6px}
.heading details{margin-top:6px;max-width:48em}
.heading summary,.last-check a{color:var(--green)}
.last-check a{text-decoration:underline;text-underline-offset:2px}
.eg-ticket .pending{color:#834e11}
.heading .btn,.last-check .btn,.links{font-size:13px}
.heading .glyph,.links .glyph,.last-check .glyph,.event .glyph{width:15px;height:15px}
.controls input{width:min(100%,280px)}
.eg-list{top:calc(var(--bar) + 55px)}
.links{margin:14px 0 20px;gap:12px 19px}
.last-check{font-size:13px;gap:12px}
.last-check>div{flex:1 1 235px}
.last-check p{font-size:12px;margin-top:5px}
.event{position:relative;padding:15px 4px 14px 21px;font-size:13px}
.event::before{position:absolute;content:'';left:4px;top:22px;bottom:-23px;width:1px;background:var(--edge)}
.event:last-of-type::before{display:none}
.event::after{position:absolute;content:'';left:0;top:21px;background:#9bb4ab;border-radius:50%;width:9px;height:9px}
.event.unseen::after{background:#d44637}
.fresh{color:#aa3929;background:#feebe6}
.event a{margin-top:7px}
.event details{margin-top:10px}
.log{font-size:13px}
@container engage (max-width:420px){
  .controls input{flex:1 1 145px}
  .heading h2 small{display:block;margin:5px 0}
  .links{gap:10px 15px}
}
</style>
