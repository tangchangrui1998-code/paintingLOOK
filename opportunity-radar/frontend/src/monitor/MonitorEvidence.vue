<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { stages } from '../api'
import Glyph from '../components/Glyph.vue'
import { viewReview } from '../discovery/experiments'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import { sourceUrl } from '../market/types'
import { fact, repository, snippet } from '../overview/display'
import { setRead, locked, type MonitorFeed } from './rules'
import { maxSeen } from './schema'
import type { Match } from './query'

const props = defineProps<{entry: MonitorFeed['list'][number]; preview: boolean; stale: boolean}>()
const scope = ref<'all' | 'new' | 'cost'>('all')
const source = ref('all')
const sources = computed(() => [...new Set(props.entry.rows.map(r => r.source))])
const limit = ref(8)
const error = ref('')
const disabled = computed(() => locked.value || props.stale)
const fresh = (item: Match) => !props.entry.seen.has(item.fingerprint)
const filtered = computed(() => props.entry.rows.filter(item =>
  (source.value === 'all' || item.source === source.value)
  && (scope.value === 'all' || (scope.value === 'new' ? fresh(item) : item.cost))))
const unseen = computed(() => filtered.value.filter(fresh))
watch([source, scope], () => { limit.value = 8; error.value = '' })
watch(sources, names => { if (!names.includes(source.value)) source.value = 'all' })

function mark(rows: Match[], read: boolean) {
  if (props.preview || disabled.value) return
  error.value = setRead(props.entry.rule.id, rows.map(r => r.fingerprint), read)
}
</script>

<template>
  <section class="results" aria-label="监测结果">
    <div class="between filters">
      <div class="tabs" role="group" aria-label="筛选匹配线索">
        <button :aria-pressed="scope==='all'" @click="scope='all'">全部</button>
        <button v-if="!preview" :aria-pressed="scope==='new'" @click="scope='new'">未读</button>
        <button :aria-pressed="scope==='cost'" @click="scope='cost'">费用线索</button>
      </div>
      <select v-model="source" aria-label="监测来源">
        <option value="all">全部来源</option>
        <option v-for="name in sources" :key="name">{{name}}</option>
      </select>
    </div>
    <div class="between caption">
      <small>{{filtered.length}} 条匹配 · 按资料日期排序</small>
      <button v-if="!preview && unseen.length" class="text-btn" :disabled="disabled" @click="mark(unseen,true)">将筛选结果标为已读（{{unseen.length}}）</button>
    </div>
    <p v-if="error" class="error" role="alert">{{error}}</p>
    <small v-if="!preview && entry.seen.size>=maxSeen">已读记录已达 {{maxSeen}} 条上限。继续标记时会移出最早标记的版本。</small>
    <div v-if="!filtered.length" class="state-panel">
      <h3>{{entry.rows.length ? scope==='new' ? '当前筛选没有未读证据' : '没有符合筛选的结果' : '本期暂无匹配'}}</h3>
      <button v-if="scope!=='all' || source!=='all'" class="text-btn" @click="scope='all';source='all'">清除筛选</button>
      <p v-else>试试更长的时段，或等下一次采集完成。</p>
    </div>
    <article v-for="item in filtered.slice(0,limit)" :key="item.fingerprint">
      <div class="between">
        <div class="meta">
          <span v-if="!preview && fresh(item)" class="dot" role="img" aria-label="未读证据"></span>
          <b>{{item.source}}<template v-if="repository(item.url)"> · {{repository(item.url)}}</template></b>
          <small>{{item.date}}</small>
          <span v-if="item.cost" class="badge partial">费用待核实</span>
          <span v-if="item.stage!=='pending'" class="badge" :class="item.stage">{{stages[item.stage]}}</span>
        </div>
        <button v-if="!preview" class="text-btn mark" :disabled="disabled" @click="mark([item],fresh(item))">
          {{fresh(item) ? '标为已读' : '标为未读'}}
        </button>
      </div>
      <button class="title" @click="viewReview(item)">{{fact(item) || item.title}}</button>
      <p v-if="item.summary">模型初筛 · {{item.summary}}</p>
      <p v-else-if="snippet(item)">{{snippet(item)}}</p>
      <small v-if="entry.match?.hits?.[item.observation]?.length" class="hits">
        命中 {{entry.match.hits[item.observation].join('、')}}
      </small>
      <div class="links">
        <a v-if="sourceUrl(item.url)" :href="sourceUrl(item.url)" target="_blank" rel="noopener noreferrer" class="text-btn">原文<Glyph name="open"/></a>
        <button class="text-btn" @click="viewReview(item)">审阅<Glyph name="right"/></button>
        <SaveExperiment :title="item.title" :url="item.url" :domain="item.domain"
          :observation="item.observation" :revision="item.revision" :identity="item.identity" :fingerprint="item.fingerprint"/>
      </div>
    </article>
    <button v-if="filtered.length>limit" class="btn more" @click="limit+=8">查看更多 · 还有 {{filtered.length-limit}} 条</button>
  </section>
</template>

<style scoped>
.filters{border-bottom:1px solid var(--edge);gap:6px}
.tabs,.links,.meta{display:flex;align-items:center;flex-wrap:wrap}
.tabs{gap:18px}
.tabs button{padding:8px 0 11px;border-bottom:2px solid transparent;color:var(--mute)}
.tabs [aria-pressed=true]{color:var(--green);border-color:var(--green);font-weight:600}
select{max-width:100%;background:white;color:var(--green);border:none;font-size:13px;padding:6px 0}
.caption{padding-top:12px;font-size:12px}
.caption .text-btn{font-size:12px}
article{padding:18px 0;overflow-wrap:anywhere}
article+article{border-top:1px solid var(--edge)}
article:last-child{padding-bottom:0}
.meta{color:#44605a;font-size:12px;gap:5px 9px}
.dot{margin:0}
.title{display:block;max-width:100%;font-weight:600;text-align:left;font-size:15px;line-height:1.5;margin-top:7px}
.title:hover{color:var(--green);text-decoration:underline}
.mark{font-size:12px;color:var(--mute)}
article p{margin:5px 0 0;font-size:13px;color:#536962;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.hits{display:block;margin-top:6px;color:var(--green)}
.links{gap:6px 16px;margin-top:10px}
.links .glyph{width:14px;height:14px}
.links :deep(.experiment-control){margin-left:auto}
.more{margin:6px auto 0;display:flex}
@media(max-width:580px){
  .tabs{gap:12px;font-size:13px}
  .links :deep(.experiment-control){margin-left:0}
  .caption{align-items:start}
  .title{font-size:14px}
}
@media(max-width:365px){.tabs{gap:9px}select{font-size:12px}}
</style>
