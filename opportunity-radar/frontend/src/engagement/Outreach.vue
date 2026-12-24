<script setup lang="ts">
import { saving } from '../notebooks'
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { sourceUrl } from '../market/types'
import { autosave, bjTime, byChannel, groups, revealTicket, site, totals, useSnapshot, type Dataset, type Discussion } from './shared'
import Glyph from '../components/Glyph.vue'
import DraftBox from './DraftBox.vue'
import CopyText from './CopyText.vue'
import { targetKey, useHandoff } from './handoff'
import { domain, inScope, isProjectScope } from '../domains'

const props = defineProps<{data: Dataset}>()
const {snapshot} = useSnapshot(() => props.data)
const {data:handoff, picks, tracked, error:handoffError, refresh:refreshHandoff}=useHandoff()
const stages = ['待处理','准备交流','已回复','收到回应','已跳过']
type Entry = Partial<Record<'draft' | 'invite' | 'stage' | 'notes',string>>
const {records, warning, locked, storageError} = autosave<Record<string, Entry>>('outreach', {})
const items = computed(() => props.data.outreach || [])
const selected = ref('')
const list = ref<HTMLElement>()
const details = ref<HTMLElement>()
// Edit an existing mixed-case record in place. Never fork a second copy.
const aliases = computed(()=>{
  const index = new Map<string,string>()
  for (const url of Object.keys(records.value)) index.set(targetKey(url),url)
  return index
})
function recordKey(url:string) {
  const key = targetKey(url)
  return records.value[key] ? key : aliases.value.get(key) || key
}
const entryFor = (url:string):Entry => records.value[recordKey(url)] || {}
const entry = (x:Discussion) => entryFor(x.url)
function stageOf(x:Discussion) {
  const stage = entry(x).stage ?? ''
  const thread=tracked(x.url)
  if(thread) return thread.answered || stage==='收到回应' ? '收到回应' : '已回复'
  return stages.includes(stage) ? stage : stages[0]
}
const ready = computed(()=>picks.value.filter(p=>inScope(p.domain) && ![p.post,p.target].some(url=>
  ['已回复','已跳过','收到回应'].includes(entryFor(url).stage || ''))))
const pending = (x:Discussion) => stages.indexOf(stageOf(x)) < 2
const filters = reactive({term:'', period:'近 7 天', channel:'', intent:'', priority:'', stage:''})
function reset(key = '') {
  Object.assign(filters, {term:'', period: key === '今日收录' ? '今日收录' : '近 30 天', channel:'', intent:'',
    priority: key === '高优先待办' ? '高' : '', stage: key === '收到回应' ? key : key === '高优先待办' ? '待办' : ''})
  selected.value = ''
}
const high = computed(() => items.value.filter(x => x.priority === '高' && pending(x)).length)
const stats = computed(() => ({
  '今日收录':items.value.filter(x=>x.recorded===props.data.today).length,
  '高优先待办':high.value, '收到回应':items.value.filter(x=>stageOf(x)==='收到回应').length,
}))
const hits = computed(() => {
  const {term,period,channel,intent,priority,stage} = filters
  const q = term.trim().toLowerCase()
  return items.value.filter(x =>
    (period === '今日收录' ? x.recorded === props.data.today :
      Date.parse(props.data.today)-Date.parse(x.date) < parseInt(period.split(' ')[1])*86400000) &&
    (!channel || x.channel === channel) && (!intent || (!tracked(x.url) && x.action === intent)) && (!priority || x.priority === priority) &&
    (!stage || (stage==='待办' ? pending(x) : stageOf(x) === stage)) &&
    [x.note,x.community,x.topic,x.action,x.reason,x.question].join(' ').toLowerCase().includes(q))
})
const item = computed(() => hits.value.find(x => x.url === selected.value) ||
  hits.value.find(x=>pending(x)&&x.action==='可交流') || hits.value.find(pending) || hits.value[0])
const thread = computed(()=>item.value && tracked(item.value.url))
const position = computed(() => hits.value.indexOf(item.value))
watch(item, x => { if (x) selected.value = x.url }, {immediate:true})
revealTicket(list, item, '[aria-pressed=true]')
function pick(x:Discussion, paging = false) {
  if (!x) return
  selected.value = x.url
  if (paging || (list.value && list.value.scrollWidth > list.value.clientWidth)) {
    nextTick(() => details.value?.scrollIntoView({block:'start'}))
  }
}
const saved = ref(false)
function edit(field:keyof Entry, value?:string) {
  const x = item.value
  if (locked.value || !x) return
  records.value[recordKey(x.url)] = {...entry(x),[field]:value}
  saved.value = true
}
const yesterday = computed(() => new Date(Date.parse(props.data.today)-86400000).toISOString().slice(5,10))
const metrics = computed(() => {
  if (!snapshot.value || bjTime(snapshot.value.synced).slice(0,10) < props.data.today) return
  const day = new Date(Date.parse(props.data.today)-86400000).toISOString().slice(0,10)
  const rows = snapshot.value.rows.filter(r=>r.day===day)
  const tagged = rows.filter(r=>['reddit','discord','x','forum','youtube','github','friend'].includes(r.channel))
  const tracked = totals(tagged)
  return {rollup:{'渠道访问':tracked.visits, '完成演示':tracked.finished, '预约':tracked.signups, '接受 $19 试价':tracked.yes_19},
    other:totals(rows.filter(r=>!tagged.includes(r))), channels:byChannel(tagged), updated:bjTime(snapshot.value.synced).slice(5)}
})
// A tracked post may cover many comments. A reviewed draft belongs to one target only.
const checkedReply = computed(() => {
  const x = item.value
  if (!x || thread.value || x.channel !== 'Reddit' || x.action === '仅研究') return
  return ready.value.find(p => p.target === targetKey(x.url))
})
const draftTitle = computed(() => {
  if (thread.value) return '跟进状态'
  if (item.value?.action === '仅研究') return '英文访谈问题'
  if (item.value && entry(item.value).draft !== undefined) return '本机草稿 · 需核对'
  return checkedReply.value ? '英文回复 · 已核对原文' : '英文参考问题 · 需核对'
})
function invite(x: Discussion) {
  const tag = x.channel === 'Reddit' ? 'reddit' : 'forum'
  return "I’m building ReelPreflight to check a shot list against rendered files. Here’s a demo with sample filenames, no upload required. The desktop checker isn’t available yet. Would this catch the gaps in your workflow?\n"+site+'?utm_source='+tag
}
</script>
<template>
  <div class="eg-stack">
    <section class="eg-panel">
      <div class="between">
        <h2>待回复</h2>
        <div class="eg-flex">
          <a class="text-btn" href="#replies">我的回复 <Glyph name="right"/></a>
          <a class="btn primary" href="#posts"><Glyph name="note"/>写新帖</a>
        </div>
      </div>
      <p class="eg-warn" v-if="handoffError">{{handoffError}} <button class="text-btn" @click="refreshHandoff">重试</button></p>
      <p class="eg-caption" v-else-if="!handoff">正在核对跟踪记录…</p>
      <template v-else-if="ready.length">
        <p class="eg-caption">先打开目标确认上下文，再复制英文并自行发布。把你发布的评论分享链接发给 Codex 即可登记跟踪。</p>
        <div class="pick" v-for="pick in ready" :key="pick.target">
          <div class="between"><h3>{{pick.topic}}</h3><small>{{pick.domain}} · {{bjTime(pick.checked_at)}} 核对</small></div>
          <p>{{pick.context}}</p>
          <p class="eg-soft eg-break" lang="en">{{pick.draft}}</p>
          <div class="eg-flex">
            <a class="btn primary" :href="pick.target" target="_blank" rel="noopener noreferrer">{{pick.target===pick.post?'回复原帖':'回复这条评论'}} <Glyph name="open"/></a>
            <CopyText class="btn" :value="pick.draft">复制英文回复</CopyText>
          </div>
        </div>
      </template>
      <p class="eg-caption" v-else>近 24 小时没有经核实的待回复建议。已发布的评论可把分享链接发给 Codex 登记。</p>
    </section>
    <section v-if="!isProjectScope" class="eg-panel">
      <h2>{{domain}} · 寻找访谈对象</h2>
      <p class="eg-caption">先从最近的真实讨论里核对使用场景和已有办法。核实过的目标与英文回复会出现在上方。</p>
      <a href="#brief" class="text-btn">查看本领域近期讨论 →</a>
    </section>
    <template v-else>
    <section class="eg-panel ac-head">
      <div class="ac-summary">
        <div>
          <h2>ReelPreflight · 调研候选</h2>
          <p class="eg-caption">{{high?'今天先看 '+high+' 条高优先讨论，读完原帖再决定是否参与。':'暂无高优先待办。可以复查近期讨论或整理已有回应。'}}</p>
          <div class="eg-flex">
            <a class="text-btn" href="#followup">打开讨论跟进 <Glyph name="right"/></a>
          </div>
        </div>
        <div class="ac-totals">
          <button class="eg-stat" v-for="(value,key) in stats" :key="key" :aria-label="'只看'+key" @click="reset(key)">
            <span>{{key}}</span><b>{{value}}</b>
          </button>
        </div>
      </div>
      <div class="ac-results">
        <div class="between">
          <h3>昨日推广 · {{yesterday.replace('-','/')}}</h3>
          <a class="text-btn" href="#validation">查看产品验证 <Glyph name="right"/></a>
        </div>
        <div class="eg-flex ac-band" v-if="metrics">
          <div v-for="(n,key) in metrics.rollup" :key="key"><span class="eg-caption">{{key}}</span> <b>{{n}}</b></div>
          <small class="ac-muted">直接及未归因 · {{metrics.other.visits}} 访问 / {{metrics.other.signups}} 预约<br>不计入推广，可能含自测 · 更新于 {{metrics.updated}}</small>
        </div>
        <p v-else class="eg-caption">尚无覆盖昨日全天的汇总。请在产品验证中同步数据。</p>
        <details class="eg-row" v-if="metrics?.channels.length">
          <summary>查看渠道明细</summary>
          <p v-for="r in metrics.channels" :key="r.id">{{r.label}} · {{r.visits}} 访问 / {{r.finished}} 完成演示 / {{r.signups}} 预约 / {{r.yes_19}} 接受试价</p>
        </details>
      </div>
    </section>

    <div class="eg-flex ac-tools">
      <input type="search" v-model="filters.term" aria-label="搜索讨论或场景" placeholder="搜索讨论或场景">
      <select v-model="filters.period" aria-label="讨论时间"><option v-for="p in ['近 7 天','今日收录','近 14 天','近 30 天']" :key="p">{{p}}</option></select>
      <select v-model="filters.channel" aria-label="讨论平台"><option value="">所有平台</option><option v-for="s in groups(items.map(x=>x.channel))" :key="s">{{s}}</option></select>
      <select v-model="filters.intent" aria-label="参与建议"><option value="">全部建议</option><option v-for="s in ['可交流','先调研','待核实','仅研究']" :key="s">{{s}}</option></select>
      <select v-model="filters.priority" aria-label="研究优先级"><option value="">全部优先级</option><option v-for="s in ['高','中','低']" :key="s">{{s}}</option></select>
      <select v-model="filters.stage" aria-label="跟进状态"><option value="">所有状态</option><option v-for="s in ['待办',...stages]" :key="s">{{s}}</option></select>
      <small role="status">{{hits.length}} 条讨论</small>
    </div>

    <div v-if="item" class="eg-split">
      <div ref="list" class="surface eg-list ac-list" aria-label="讨论列表">
        <button v-for="x in hits" :key="x.url" class="eg-ticket ac-item" :aria-pressed="item.url===x.url" @click="pick(x)">
          <span class="between"><small>{{x.community}} · {{x.date.slice(5)}}</small><span :class="['badge',{watch:x.priority==='高'}]">{{x.priority}}优先</span></span>
          <strong>{{x.topic}}</strong>
          <span class="eg-snippet">{{x.note}}</span>
          <span class="eg-flex"><small>{{tracked(x.url)?'跟踪记录':x.action}}</small><small>{{stageOf(x)}}</small><small v-if="x.recorded===data.today" class="ok">今日收录</small></span>
        </button>
      </div>
      <article :key="item.url" class="eg-panel ac-detail" ref="details">
        <div class="between ac-pager">
          <button class="text-btn" :disabled="position<=0" @click="pick(hits[position-1], true)"><Glyph name="left"/>上一条</button>
          <small>{{position+1}} / {{hits.length}}</small>
          <button class="text-btn" :disabled="position===hits.length-1" @click="pick(hits[position+1], true)">下一条<Glyph name="right"/></button>
        </div>
        <div class="between">
          <h2>{{item.topic}}</h2><a class="text-btn" :href="sourceUrl(item.url)" target="_blank" rel="noopener noreferrer">阅读原帖 <Glyph name="open"/></a>
        </div>
        <small>{{item.community}} · 原帖 {{item.date}}{{item.recorded?' · 收录 '+item.recorded:''}} · {{item.curated?'已整理':'关键词候选'}}</small>
        <p class="eg-gap">{{item.note}}</p>
        <dl v-if="!thread" class="eg-soft eg-gap">
          <dt>推荐理由</dt><dd>{{item.reason}}</dd>
          <dt>交流切入点</dt><dd>{{item.angle}}</dd>
          <dt>{{item.action}}</dt><dd>{{item.advice}}</dd>
        </dl>
        <div v-if="thread" class="between eg-soft eg-gap">
          <span>{{thread.kind==='post'?'我的主帖':'该帖已有跟踪记录'}} · {{thread.answered?'收到回应':thread.kind==='post'?'已发帖':'已回复'}}</span>
          <a class="text-btn" :href="'#replies?thread='+thread.id">继续讨论 <Glyph name="right"/></a>
        </div>
        <div class="between ac-draft-head">
          <h3>{{draftTitle}}</h3>
          <select aria-label="当前跟进状态" :disabled="locked || !!thread" :value="stageOf(item)" @change="edit('stage',($event.target as HTMLSelectElement).value)">
            <option v-for="s in stages" :key="s">{{s}}</option>
          </select>
        </div>
        <DraftBox v-if="!thread && handoff && !handoffError" label="英文草稿" :disabled="locked"
          :initial="checkedReply?.draft ?? item.question" :value="entry(item).draft"
          @edit="edit('draft',$event)" @reset="edit('draft')"/>
        <details v-if="!thread && handoff && !handoffError && item.action==='可交流'" class="eg-row ac-invite">
          <summary>对方主动询问工具时 · 备选回复</summary>
          <p class="eg-caption">先核对社区规则。链接带渠道标记，不能归因到某位用户。</p>
          <DraftBox label="工具介绍草稿" :disabled="locked" :initial="invite(item)" :value="entry(item).invite"
            @edit="edit('invite',$event)" @reset="edit('invite')"/>
        </details>
        <details class="eg-row" :open="['收到回应','已回复'].includes(stageOf(item))">
          <summary>跟进备注 · 仅本机</summary>
          <textarea aria-label="跟进备注" :disabled="locked" rows="2" maxlength="1000" placeholder="记下原有做法、耗时或反证，不记录姓名和邮箱。"
            :value="entry(item).notes||''" @input="edit('notes', ($event.target as HTMLTextAreaElement).value)"></textarea>
        </details>
      </article>
    </div>
    <div v-else class="eg-panel eg-body ac-empty">
      <h3>当前条件下没有讨论</h3>
      <p>可以放宽到最近 30 天，或等待下一次收录。</p>
      <button class="btn" @click="reset()">查看近 30 天全部讨论</button>
    </div>
    <div class="between">
      <small role="status" :class="{error:warning}">{{warning || storageError || (saving ? '正在保存…' : saved ? '已保存到本机数据库 · 未向外发送' : '进度和草稿保存在本机数据库。请勿填写个人联系方式。')}}</small>
      <small>优先级按场景与时效判断，不能推断用户数或付费意愿。</small>
    </div>
    </template>
  </div>
</template>
<style scoped>
.eg-panel > .eg-caption{margin-top:6px}
.pick{border-top:1px solid var(--edge);padding-top:16px;margin-top:16px;display:grid;gap:10px;grid-template-columns:minmax(0,1fr)}
.pick .btn{font-size:13px}
.ac-summary{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.ac-summary p{margin:5px 0 7px}
.ac-totals{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;width:min(400px,100%)}
.ac-totals button:hover{background:#e9f5ee;color:var(--green)}
.ac-totals span{font-size:13px}
.ac-results{border-top:1px solid var(--edge);margin-top:16px;padding-top:14px}
.ac-band,.ac-results p{margin-top:7px}
.ac-band small{margin-left:auto}
.ac-tools{gap:8px}
.ac-tools input{flex:1 1 200px;width:200px}
.ac-tools select{flex:1 1 auto}
.ac-pager{border-bottom:1px solid var(--edge);margin-bottom:18px;padding-bottom:14px}
.ac-detail dl{display:grid;grid-template-columns:auto 1fr;gap:8px 14px;font-size:13px}
dt{font-weight:600}
.ac-draft-head{margin:20px 0 10px}
.eg-row{margin-top:15px}
@container engage (max-width:720px){
  .ac-totals{width:100%;gap:6px}
  .ac-totals button{padding:10px}
  .ac-totals span{font-size:12px}
  .ac-tools{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  .ac-tools input{grid-column:1/-1;width:100%}
  .ac-band small{margin-left:0}
  .ac-detail dl{grid-template-columns:1fr;gap:3px}
  .ac-detail dt:not(:first-child){margin-top:6px}
}
</style>
