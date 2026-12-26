<script setup lang="ts">
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import { scopeExperiments as experiments } from '../discovery/experiments'
import { bjTime } from '../engagement/shared'
import { sourceUrl } from '../market/types'
import type { WorkspaceData } from '../workspace'
const props = defineProps<{data: WorkspaceData; tab:string; params: URLSearchParams}>()
// The workspace snapshot can stay open overnight. Age out old posts even between collections.
const now = ref(Date.now())
let timer: number | undefined
function tick() { now.value = Date.now() }
function resume() {
  if (timer !== undefined) return
  tick()
  timer = window.setInterval(tick, 60000)
  window.addEventListener('focus', tick)
}
function pause() {
  window.clearInterval(timer)
  timer = undefined
  window.removeEventListener('focus', tick)
}
onMounted(resume)
onActivated(resume)
onDeactivated(pause)
onUnmounted(pause)

const day = 86400000
const today = computed(() => bjTime(new Date(now.value).toISOString()).slice(0,10))
const reports = computed(() => props.data.reviews.filter(r => r.date <= today.value))
const report = computed(() => reports.value.find(r => r.date === props.params.get('date')) || reports.value[0])
const recent = computed(() => {
  const end = Math.min(now.value, Date.parse(props.data.clock))
  return props.data.leads.filter(item => {
    if (!/T\d\d:\d\d.*(?:Z|[+-]\d\d:\d\d)$/.test(item.published)) return false
    const published = Date.parse(item.published)
    return published <= end && published > now.value - day
  })
})
const discussions = computed(() => {
  const buckets = new Map<string, {source:string; title:string; published:string; url:string; count:number}>()
  const seen = new Set<string>()
  for (const row of recent.value) {
    // Product launches and date-only research notes aren't timestamped community discussions.
    if (row.state === 'closed') continue
    if (!['GitHub','Hacker News'].includes(row.source) && !props.data.forum_sources?.includes(row.source)) continue
    const url = sourceUrl(row.url)
    const title = row.title.trim()
    if (!url || !title || seen.has(url)) continue
    seen.add(url)
    const key = row.source + '/' + title.toLowerCase()
    const previous = buckets.get(key)
    if (previous && Date.parse(previous.published) >= Date.parse(row.published)) previous.count++
    else buckets.set(key, {source:row.source, title, url, published:row.published, count:(previous?.count || 0)+1})
  }
  return [...buckets.values()].sort((a,b) => b.count-a.count || Date.parse(b.published)-Date.parse(a.published)).slice(0,3)
})
const collection = computed(() => {
  const warnings:string[] = []
  let latest = 0
  for (const row of props.data.sources) {
    const time = Date.parse(row.started)
    if (!row.ok) {
      const last = Date.parse(row.last_success || '')
      if (row.last_success && Number.isFinite(last) && last <= now.value) {
        latest = Math.max(latest, last)
        warnings.push(row.source + ' 采集失败，上次成功 ' + bjTime(row.last_success))
      } else warnings.push(row.source + ' 采集失败')
    } else if (!Number.isFinite(time) || time > now.value) warnings.push(row.source + ' 时间异常')
    else {
      latest = Math.max(latest,time)
      if (now.value - time >= day) warnings.push(row.source + ' 超过 24 小时未更新')
      else if (row.detail?.includes('截断')) warnings.push(row.source + ' 采样可能截断')
    }
  }
  if (!props.data.sources.length) warnings.push('当前范围暂无已标注领域的采集记录')
  return {latest:latest ? bjTime(new Date(latest).toISOString()) : '', warning:warnings.join(' · ')}
})
const groups = computed(() => props.data.discovery.repos.flatMap(r => r.sample?.topics || []).length)
const latest = computed(() => props.data.discovery.income[0])
function changeDay(event: Event) {
  location.hash = 'brief?date=' + (event.target as HTMLSelectElement).value
}
</script>
<template>
  <div class="daily">
    <section class="lead">
      <svg class="radar" viewBox="0 0 340 280" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="beam" x1="0" x2=".45" y1="1" y2="0">
            <stop stop-color="#80f8d0" stop-opacity="0"/><stop offset="1" stop-color="#80f8d0" stop-opacity=".42"/>
          </linearGradient>
        </defs>
        <g transform="translate(180 140)" stroke="#9eefd4" stroke-width=".9">
          <circle v-for="r in [34,67,100,133,166]" :key="r" :r="r" opacity=".24"/>
          <circle r="118" stroke-dasharray="1 6" stroke-width="3" opacity=".36"/>
          <path opacity=".33" stroke-dasharray="3 6" d="M0 -140V140 M-179 0H160 M-110 -110L110 110 M110 -110L-110 110"/>
          <path d="M0 0L127 -84A152 152 0 0 1 145 45Z" fill="url(#beam)" stroke="none"/>
          <path d="M0 0L127 -84" opacity=".9"/>
          <g v-for="(dot,i) in [[0,0],[72,-48],[-17,-65],[-77,32],[33,87],[103,28]]" :key="i">
            <circle :cx="dot[0]" :cy="dot[1]" r="8" opacity=".32"/>
            <circle :cx="dot[0]" :cy="dot[1]" r="3.5" fill="#acffdd"/>
          </g>
        </g>
      </svg>
      <div class="edition">
        <Glyph name="radar"/>独立产品观察
        <select v-if="report" aria-label="报告日期" :value="report.date" @change="changeDay">
          <option v-for="row in reports" :key="row.date">{{row.date}}</option>
        </select>
        <span class="badge partial" v-if="report && report.date!==today">{{reports[0].date===today?'历史研判':'今日研判待更新'}}</span>
      </div>
      <h2>{{report?.decision || '暂无已核实的研判'}}</h2>
      <div class="figures">
        <span><b>{{report?.items.length || 0}}</b>本期研判</span>
        <a href="#raw"><b>{{recent.length}}</b>近 24 小时记录</a>
        <a href="#needs"><b>{{data.needs.length}}</b>需求证据</a>
        <a href="#products"><b>{{data.products.length}}</b>跟踪竞品</a>
      </div>
    </section>
    <section class="surface pulse" aria-label="近 24 小时讨论">
      <div class="between">
        <strong>近 24 小时讨论</strong>
        <small>北京时间<span v-if="collection.latest"> · 最近成功采集 {{collection.latest}}</span> · 读取 {{data.generated}}</small>
      </div>
      <a v-if="collection.warning" href="#raw" class="warning">{{collection.warning}} · 查看采集详情 →</a>
      <a v-for="item of discussions" :key="item.url" :href="item.url" class="discussion" target="_blank" rel="noopener noreferrer">
        <small>{{item.source}} · 发布于 <time :datetime="item.published">{{bjTime(item.published).slice(5)}}</time></small>
        <span>{{item.title}}</span>
        <span class="badge" v-if="item.count>1">同标题 {{item.count}} 条</span>
        <Glyph name="open"/>
      </a>
      <small v-if="!discussions.length">当前采样未收录近 24 小时发布的开放议题或评论。</small>
    </section>
    <details v-if="report?.coverage" class="scope" :key="report.date">
      <summary>采样范围与限制</summary>
      <p>{{report.coverage}}</p>
    </details>
    <section class="findings" v-if="report?.items.length">
      <article v-for="(item,i) in report.items" :key="item.topic" class="surface">
        <div class="between">
          <span class="number">研判 {{String(i+1).padStart(2,'0')}}</span>
          <span class="badge" :class="{ready:item.verdict==='验证',research:item.verdict==='观察'}">{{item.verdict}}</span>
        </div>
        <h3>{{item.topic}}</h3>
        <p>{{item.problem}}</p>
        <dl>
          <dt>现有方案</dt><dd>{{item.alternative}}</dd>
          <dt>付费证据</dt><dd>{{item.payment}}</dd>
          <dt>下一步</dt><dd>{{item.next}}</dd>
        </dl>
        <div class="references">
          <a v-for="[label,url] in item.links" :key="url" :href="url" target="_blank" rel="noopener noreferrer">{{label}}<Glyph name="open"/></a>
          <SaveExperiment :title="item.topic" :note="item.next" :origin="'daily/'+report.date+'/'+item.topic"
                          :evidence="item.links.map(([title,url]) => ({title,url}))"/>
        </div>
      </article>
    </section>
    <div v-else class="state-panel surface">本期没有新增研判。<a href="#raw">查看原始记录 →</a></div>
    <section class="next" aria-label="继续研究">
      <a class="surface" href="#income"><Glyph name="chart"/><span>赚钱案例<b>{{latest?.name || '查看案例拆解'}}</b></span><Glyph name="right"/></a>
      <a class="surface" :href="groups?'#signals':'#repos'"><Glyph name="code"/><span>开源发现<b>{{data.discovery.repos.length}} 个仓库 · {{groups}} 组讨论</b></span><Glyph name="right"/></a>
      <a class="surface" href="#experiments"><Glyph name="verify"/><span>实验记录<b>{{experiments.length}} 项本机实验</b></span><Glyph name="right"/></a>
    </section>
  </div>
</template>
<style scoped>
.daily{overflow-wrap:anywhere}
.lead{position:relative;isolation:isolate;overflow:hidden;border-radius:16px;color:white;background:linear-gradient(118deg,#0f3b35 25%,#165549 78%,#196854);padding:clamp(20px,2.4vw,36px)}
.radar{position:absolute;right:-1%;top:50%;transform:translateY(-50%);height:120%;max-width:37%;z-index:-1}
.edition,.figures,.references,.references a,.next a{display:flex;align-items:center;gap:8px}
.edition{font-size:13px;color:#c6e9d8;font-weight:550;letter-spacing:.03em;flex-wrap:wrap}
select{margin-left:6px;padding:5px 8px;background:#ffffff13;color:#ecfff6;border:1px solid #ffffff3d;border-radius:7px;font-size:12px;font-weight:400}
option{color:var(--ink)}
h2{max-width:min(73%,880px);font-size:clamp(21px,1.98vw,29px);line-height:1.5;font-weight:610;margin:17px 0 23px;letter-spacing:.005em;text-wrap:pretty}
.figures{gap:0;color:#c1dcd1;font-size:12px}
.figures>*{color:inherit;min-width:99px;padding-right:24px}
.figures>*+*{border-left:1px solid #ffffff30;padding-left:24px}
.figures b{display:block;color:#f3fff9;font-size:23px;line-height:1.25;margin-bottom:4px}
.figures a:hover b{color:#96f4cd}
.pulse{padding:14px 18px;margin:16px 0;font-size:13px}
.pulse strong{font-size:15px}
.pulse>small,.warning{display:block;margin-top:8px}
.warning{color:#925312}
.discussion{display:flex;gap:8px 14px;align-items:center;padding-top:9px;border-top:1px solid var(--edge);margin-top:9px}
.discussion small{flex:0 0 219px}
.discussion span:first-of-type{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.discussion svg{width:14px;margin-left:auto}
.discussion:hover,.warning:hover{text-decoration:underline}
@media(max-width:840px){
  .discussion{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px}
  .discussion span:first-of-type{grid-column:1}
  .discussion .badge{grid-area:1/2}
  .discussion svg{grid-area:2/2}
}
.scope{margin:12px 3px 20px;font-size:13px;color:var(--mute)}
.scope p{line-height:1.85}
summary{cursor:pointer;width:fit-content}
.findings,.next{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(305px,100%),1fr));gap:16px}
.findings article{display:flex;min-width:0;flex-direction:column;padding:clamp(18px,1.75vw,26px)}
.number{font-weight:600;color:#3e7969;font-size:12px;letter-spacing:.12em}
h3{margin-top:12px;font-size:18px;line-height:1.5}
article p{margin:10px 0 15px;color:#39544c;line-height:1.78}
dl{border-top:1px solid var(--edge);margin:0 0 22px;padding-top:16px;display:grid;grid-template-columns:4.2em 1fr;align-content:start;gap:12px;font-size:13px;line-height:1.7}
dt{color:var(--mute)}
dd{margin:0}
dd:last-child{color:var(--green);font-weight:550}
.references{margin-top:auto;flex-wrap:wrap;gap:8px 14px;font-size:13px}
.references a{gap:2px}
.references svg{width:14px}
.references :deep(.experiment-control){margin-left:auto}
.next{margin-top:18px}
.next a{gap:13px;padding:15px 18px;color:var(--mute);font-size:12px;transition:border-color .15s}
.next a:hover{border-color:#aac5ba}
.next a svg:first-child{color:var(--green);padding:9px;background:#edf6f1;height:38px;width:38px;border-radius:10px}
.next a svg:last-child{margin-left:auto}
.next b{display:block;margin-top:3px;font-size:14px;color:var(--ink)}
@media(max-width:760px){.figures{justify-content:space-between}.figures>*{padding:0;min-width:0}.figures>*+*{padding-left:10px}.figures b{font-size:19px}.figures{font-size:11px}.radar{opacity:.39;max-width:49%}h2{max-width:100%}}
@media(max-width:430px){.figures{display:grid;grid-template-columns:1fr 1fr;row-gap:15px}.figures>*:nth-child(3){border:0;padding:0}.lead{padding:18px}h2{font-size:19px}.radar{opacity:.22;max-width:75%}}
</style>
