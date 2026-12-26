<script setup lang="ts">
import { computed, onActivated, onDeactivated, onUnmounted, ref, shallowRef, watch } from 'vue'
import { api, explain, type Status } from '../api'
import { domain } from '../domains'
import Glyph from '../components/Glyph.vue'
import TopicDetail from './TopicDetail.vue'
import Digest from './Digest.vue'
import Payments from './Payments.vue'
import { changeLabel, delta, insights } from './insights'
import type { OverviewData, Topic } from './types'

const props = defineProps<{status: Status; revision: number; tab: string}>()
const days = ref(30)
const data = shallowRef<OverviewData>()
const error = ref('')
const selected = ref('')
const search = ref('')
const sort = ref('score')
const focus = ref('all')
const active = ref(false)
const loading = ref(false)
let controller: AbortController | undefined

async function load() {
  controller?.abort()
  const request = controller = new AbortController()
  loading.value = true
  error.value = ''
  try {
    const result = await api.overview(domain.value, days.value, request.signal)
    if (!request.signal.aborted) data.value = result
  } catch (cause) {
    if (!request.signal.aborted) error.value = explain(cause)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

onActivated(() => { active.value = true })
onDeactivated(() => { active.value = false; controller?.abort() })
onUnmounted(() => controller?.abort())
watch([active, domain, days, () => props.revision], ([visible, scope, period], [, oldScope, oldPeriod]) => {
  if (scope !== oldScope || period !== oldPeriod) {
    data.value = undefined
    search.value = ''
    focus.value = 'all'
    selected.value = ''
  }
  if (visible) void load()
})

const sourceCount = computed(() => Object.keys(data.value?.sources || {}).length)
const included = computed(() => new Set(data.value?.groups.flatMap(t => t.ids)).size)
const stats = computed(() => data.value ? insights(data.value) : [])
const peak = computed(() => Math.max(1, ...(data.value?.daily.map(d => d.count) || [])))
const latest = (topic: Topic) => stats.value.find(s => s.topic.key===topic.key)!.latest
const topics = computed(() => {
  const report = data.value
  if (!report) return []
  const query = search.value.trim().toLowerCase()
  const results = stats.value.filter(({topic, rows, platforms, payments}) => {
    if (focus.value==='cost' && !payments.length) return false
    if (focus.value==='multi' && platforms<2) return false
    if (focus.value==='more' && (delta(topic) ?? 0)<=0) return false
    return !query || [topic.title,topic.domain,...rows.flatMap(r => [r.title,r.excerpt.split('\n费用证据 · ')[0],r.summary,r.alternative])]
      .some(text => text?.toLowerCase().includes(query))
  })
  if (sort.value === 'recent') results.sort((a,b) => b.latest.localeCompare(a.latest))
  if (sort.value === 'volume') results.sort((a,b) => b.rows.length - a.rows.length)
  if (sort.value === 'change') results.sort((a,b) => (delta(b.topic) ?? -Infinity) - (delta(a.topic) ?? -Infinity))
  return results.map(r => r.topic)
})
function clearSearch() {
  search.value = ''
  focus.value = 'all'
}
function inspect(key:string) {
  clearSearch()
  selected.value = key
  location.hash = 'overview'
}
const topic = computed(() => topics.value.find(t => t.key === selected.value) || topics.value[0])
const references = computed(() => topic.value?.ids.map(id => data.value!.evidence[id]) || [])
const short = (day: string) => day.slice(5).replace('-', '/')
</script>

<template>
  <section class="overview-page" :aria-busy="loading">
    <div class="between range">
      <div class="date">
        <h2>{{tab==='overview' ? '需求观察' : '资料时段'}}</h2>
        <span v-if="data">{{short(data.start)}} – {{short(data.end)}}</span>
      </div>
      <div class="period" role="group" aria-label="观察时段">
        <button v-for="n in [7,30,90]" :key="n" :aria-pressed="days===n" @click="days=n">近 {{n}} 天</button>
      </div>
    </div>
    <div v-if="error" class="notice error" role="alert">
      {{error}} {{data ? '正在显示上次读取的内容。' : ''}}
      <button class="text-btn" @click="load">重试</button>
    </div>
    <div v-if="status.last_run && ['partial','error'].includes(status.last_run.status)" class="notice">
      最近一次任务未全部完成，部分资料可能缺失。<a href="#runs">查看运行记录<Glyph name="right"/></a>
    </div>
    <div v-if="data && !data.payment_ids && tab!=='overview'" class="notice error">本机服务尚未支持速报和费用线索，请重启雷达。</div>
    <Digest v-else-if="data && tab==='digest'" :data="data" :today="status.today" :stale="loading || !!error" @inspect="inspect"/>
    <Payments v-else-if="data && tab==='payments'" :data="data" @inspect="inspect"/>
    <template v-else-if="data">
      <div class="summary surface">
        <div class="metrics">
          <div>
            <span>需求线索</span>
            <strong>{{data.total}}</strong>
            <small>{{sourceCount}} 个来源</small>
          </div>
          <div>
            <span>重复主题</span>
            <strong>{{data.groups.length}}</strong>
            <small>{{included}} 条代表证据</small>
          </div>
          <div>
            <span>待审阅线索</span>
            <strong>{{data.pending}}</strong>
            <a href="#review">进入审阅中心<Glyph name="right"/></a>
          </div>
        </div>
        <figure class="chart">
          <figcaption>每日线索分布 <span>单日最高 {{data.total ? peak : 0}} 条</span></figcaption>
          <div class="bars" :style="{'--days': days}" role="img" :aria-label="'每日线索数，按原文日期统计，合计 '+data.total+' 条'">
            <div v-for="day in data.daily" :key="day.date" :title="day.date+' · '+day.count+' 条'">
              <i :class="{peak: day.count === peak}" :style="{height:(100*day.count/peak)+'%'}"/>
            </div>
          </div>
          <div class="between ticks"><span>{{short(data.start)}}</span><span>{{short(data.end)}}</span></div>
        </figure>
      </div>
      <details class="scope">
        <summary>统计范围与聚合规则</summary>
        <p>按北京时间近 {{days}} 个自然日内的资料日期统计 GitHub 议题、公开讨论和归档的需求证据。同一链接只计一次，排除暂不跟进的记录。顶部领域选择器显示全库数量。各日采样范围可能不同，柱高变化不代表市场增长。</p>
        <p v-if="data.total">来源分布　<span v-for="(count,name) in data.sources" :key="name">{{name}} {{count}} 条　</span></p>
        <p>按同一领域的中英文关键词匹配具体任务，合并重复文本和同一讨论，至少有两条代表证据才列出主题。规则可能漏掉新问题或合并相似描述。分数用于安排核查顺序，无法推断独立用户数、付费概率或市场规模。</p>
      </details>
      <section v-if="!data.groups.length" class="surface state-panel">
        <h2>{{data.total ? '暂未发现重复主题' : '所选范围暂无需求线索'}}</h2>
        <p>可以扩大时段或领域，也可以直接审阅单条线索。</p>
        <div class="empty-actions">
          <button v-if="days!==90" class="text-btn" @click="days=90">查看近 90 天</button>
          <button v-if="domain!=='all'" class="text-btn" @click="domain='all'">查看全部领域</button>
          <a href="#review">去审阅中心 →</a>
        </div>
      </section>
      <div v-else class="columns">
        <section class="surface queue">
          <div class="between heading">
            <h2>待核查主题 <small>{{topics.length}}</small></h2>
            <select v-model="sort" aria-label="主题排序">
              <option value="score">优先级</option>
              <option value="recent">最近出现</option>
              <option value="volume">证据最多</option>
              <option value="change">样本增量</option>
            </select>
          </div>
          <label class="query">
            <Glyph name="search"/>
            <input v-model="search" type="search" aria-label="搜索主题和证据" placeholder="搜索主题、原文摘录或已有方案" maxlength="120"/>
          </label>
          <div class="focus" role="group" aria-label="按核查依据筛选">
            <button v-for="(label,key) in {all:'全部',multi:'跨来源',more:'样本增加',cost:'有费用'}" :key="key"
              :aria-pressed="focus===key" @click="focus=key;selected=''">{{label}}</button>
          </div>
          <div v-if="topic" class="list">
            <button v-for="item in topics" :key="item.key" :aria-pressed="topic.key===item.key" @click="selected=item.key">
              <span class="score">{{item.score}}</span>
              <span>
                <b>{{item.title}}</b>
                <small>{{item.domain}} · {{item.ids.length}} 条证据<template v-if="sort==='recent'"> · {{short(latest(item))}}</template>
                  <template v-if="sort==='change' || focus==='more'"> · {{changeLabel(item)}}</template>
                </small>
              </span>
              <Glyph name="right"/>
            </button>
          </div>
          <select v-if="topic" class="choose field" :value="topic.key" aria-label="选择核查主题"
                  @change="selected=($event.target as HTMLSelectElement).value">
            <option v-for="item in topics" :key="item.key" :value="item.key">{{item.score}} 分 · {{item.title}}</option>
          </select>
          <p v-else class="empty-actions">没有匹配的主题 <button class="text-btn" @click="clearSearch">清除搜索</button></p>
        </section>
        <TopicDetail v-if="topic" :key="topic.key" :topic="topic" :references="references"
          :previous-start="data.previous_start" :previous-end="data.previous_end"/>
        <div v-else-if="focus==='cost'" class="surface state-panel">部分费用线索可能还没有形成重复主题。<a href="#payments">查看全部费用线索</a></div>
        <div v-else class="surface state-panel">试试更短的关键词，或切换领域。</div>
      </div>
    </template>
    <div v-else-if="!error" class="surface state-panel" role="status">正在整理本机线索…</div>
  </section>
</template>

<style scoped>
.range{margin-bottom:14px}
.date,.period,.metrics a,.heading h2,.query,.empty-actions{display:flex;align-items:center;gap:10px}
.date span{font-size:13px;color:var(--mute)}
.period{padding:3px;gap:3px;background:#e8eeeb;border-radius:9px}
.period button{color:#526761;font-size:13px;border-radius:7px;padding:5px 13px}
.period [aria-pressed=true]{color:var(--green);background:white;font-weight:600;box-shadow:0 1px 3px #143a3021}
.summary{display:grid;grid-template-columns:1.6fr minmax(0,1fr);padding:23px clamp(18px,2vw,32px);align-items:center;gap:16px}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);color:#4e645d;font-size:13px}
.metrics>div{padding-left:clamp(12px,2vw,32px);border-left:1px solid var(--edge)}
.metrics>div:first-child{padding-left:0;border:none}
.metrics strong{display:block;font-size:clamp(26px,2.5vw,36px);color:var(--ink);line-height:1.25;margin:5px 0;letter-spacing:-.04em}
.metrics a{gap:2px;font-size:12px;width:fit-content}
.metrics .glyph{width:12px;height:12px}
.metrics a:hover{text-decoration:underline}
.chart{margin:0;border-left:1px solid var(--edge);padding-left:clamp(18px,2vw,34px);min-width:0}
figcaption{display:flex;align-items:center;justify-content:space-between;font-size:13px}
figcaption span,.ticks{color:var(--mute);font-size:11px}
.bars{display:grid;grid-template-columns:repeat(var(--days),minmax(0,1fr));height:54px;border-bottom:1px solid #d8e4de;margin:8px 0 2px;background:linear-gradient(#eef2ef 1px,transparent 1px) 0 0 /100% 50%}
.bars div{display:flex;align-items:end;justify-content:center}
.bars i{display:block;min-height:1px;width:72%;max-width:28px;background:#86c8ae;border-radius:2px 2px 0 0}
.bars i.peak,.bars div:hover i{background:#15795e}
.scope{color:var(--mute);font-size:12px;margin:10px 0 18px}
.scope summary{width:fit-content;cursor:pointer}
.scope p{max-width:84em;margin:6px 0}
.columns{display:grid;grid-template-columns:clamp(290px,32%,425px) minmax(0,1fr);align-items:start;gap:18px}
.queue{padding:18px 0 10px;min-width:0;overflow:hidden}
.heading,.query{margin:0 18px 14px}
.heading h2{font-size:16px;gap:6px}
.heading small{font-size:12px;background:var(--wash);padding:1px 6px;border-radius:6px}
.heading select{border:0;color:var(--green);background:transparent;font-size:13px}
.focus{display:flex;gap:4px;flex-wrap:wrap;margin:0 16px 14px}
.focus button{padding:4px 7px;color:var(--mute);font-size:12px;border-radius:6px}
.focus button[aria-pressed=true]{color:var(--green);background:#e3f3eb;font-weight:600}
.query{padding:0 10px;gap:6px;border:1px solid #d7e0dc;border-radius:8px}
.query:focus-within{border-color:var(--green)}
.query input{width:100%;min-width:0;background:transparent;font-size:13px;border:0;outline:none;height:36px}
.query .glyph{width:16px;color:var(--mute)}
.list{max-height:clamp(390px,60vh,730px);overflow:auto;scrollbar-width:thin;scrollbar-color:#d4e3dc transparent}
.list button{display:grid;align-items:center;grid-template-columns:35px 1fr 14px;gap:12px;text-align:left;width:100%;padding:15px 17px;border-left:3px solid transparent;outline-offset:-3px}
.list button+button{border-top:1px solid #edf1ef}
.list b{display:block;font-size:14px;font-weight:550}
.list small{display:block;margin-top:4px}
.list .glyph{color:#92a39d;width:14px}
.score{border-radius:9px;height:34px;display:grid;place-items:center;background:#ecf5f0;color:var(--green);font-size:16px;font-weight:650}
.list button:hover{background:#f5f9f7}
.list [aria-pressed=true]{background:#eaf5ef;border-left-color:#188364}
.list [aria-pressed=true] .score{background:var(--green);color:white}
.list [aria-pressed=true] .glyph{color:var(--green)}
.choose{display:none}
.empty-actions{justify-content:center;flex-wrap:wrap;padding:0 12px;color:var(--mute)}
@media(max-width:1110px){
  .columns{gap:12px;grid-template-columns:275px minmax(0,1fr)}
  .list button{gap:9px;padding:13px}
  .heading,.query{margin-inline:13px}
}
@media(max-width:860px){
  .summary{grid-template-columns:1.45fr minmax(0,1fr);gap:9px;padding:16px}
  .metrics>div{padding-left:10px}
  .chart{padding-left:13px}
}
@media(max-width:790px){
  .columns{grid-template-columns:minmax(0,1fr)}
  .queue{display:grid;grid-template-columns:1fr 1fr;padding:14px;gap:10px}
  .list{display:none}
  .choose{display:block;width:100%}
  .heading{grid-column:1/-1}
  .heading,.query,.empty-actions{margin:0}
  .query{min-width:0}
}
@media(max-width:680px){
  .summary{grid-template-columns:minmax(0,1fr);gap:14px;padding:16px 14px 10px}
  .metrics{grid-template-columns:1fr 1fr 1.25fr}
  .chart{border:0;border-top:1px solid var(--edge);padding:10px 0 0}
  .bars{height:35px}
  .date span{display:none}
  .range h2{font-size:16px}
  .period button{padding:4px 9px;font-size:12px}
  .scope{margin-bottom:12px}
}
@media(max-width:510px){
  .queue{grid-template-columns:minmax(0,1fr);padding:12px}
  .metrics a,.metrics small{font-size:11px}
}
@media(max-width:360px){
  .summary{padding-inline:10px}
  .metrics>div{padding-left:6px}
  .metrics .glyph{display:none}
  .period button{padding-inline:6px}
}
</style>
