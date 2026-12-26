<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Glyph from '../components/Glyph.vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import { viewReview } from '../discovery/experiments'
import { sourceUrl } from '../market/types'
import { fact, repository, snippet } from './display'
import { paymentLabels } from './insights'
import type { OverviewData, Payment } from './types'

const props = defineProps<{data:OverviewData}>()
defineEmits<{inspect:[key:string]}>()
const filter = ref<Payment | 'all'>('all')
const source = ref('all')
const limit = ref(10)
const rows = computed(() => props.data.payment_ids.map(id => props.data.evidence[id]))
const sources = computed(() => [...new Set(rows.value.map(row => row.source))])
const topics = computed(() => new Map(props.data.groups.flatMap(t => t.ids.map(id => [id,t] as const))))
const matches = computed(() => rows.value.filter(r => (filter.value==='all' || r.payment===filter.value)
  && (source.value==='all' || source.value===r.source)))
watch([source,filter], () => { limit.value = 10 })
watch(sources, available => { if (!available.includes(source.value)) source.value = 'all' })
</script>

<template>
  <section class="surface detail-pad payments">
    <header class="between">
      <h2>费用线索 <small>{{matches.length}} / {{rows.length}} 条</small></h2>
      <select v-if="rows.length" class="field" v-model="source" aria-label="费用线索来源">
        <option value="all">全部来源</option>
        <option v-for="name in sources" :key="name">{{name}}</option>
      </select>
    </header>
    <p class="explain">归档记录区分已有支出与付费意向。模型提取的支出自述需回到原文核实。已有支出不代表愿意购买新产品。</p>
    <div v-if="rows.length" role="group" aria-label="费用依据" class="filters">
      <button :aria-pressed="filter==='all'" @click="filter='all'">全部</button>
      <button v-for="(name,key) in paymentLabels" :key="key" :aria-pressed="filter===key" @click="filter=key">
        {{name}} · {{rows.filter(r => r.payment===key && (source==='all'||r.source===source)).length}}
      </button>
    </div>
    <div v-if="!matches.length" class="state-panel">
      <h3>{{rows.length ? '没有符合筛选的费用线索' : '本期暂无费用线索'}}</h3>
      <button v-if="rows.length" class="text-btn" @click="source='all';filter='all'">清除筛选</button>
      <p v-else>可扩大领域或回看时段。没有标记也可能是资料里未提到支出。</p>
    </div>
    <article v-for="item in matches.slice(0,limit)" :key="item.fingerprint">
      <div class="tags">
        <span v-if="item.payment" class="badge" :class="item.payment==='expense' ? 'watch' : 'partial'">{{paymentLabels[item.payment]}}</span>
        <small>{{item.domain}}</small>
        <small>{{item.source}} {{repository(item.url)}} · {{item.date}}</small>
      </div>
      <button class="title" @click="viewReview(item)">{{fact(item) || item.title}}</button>
      <p v-if="item.summary">模型初筛 · {{item.summary}}</p>
      <p v-else-if="!fact(item) && snippet(item)">{{snippet(item)}}</p>
      <p v-if="item.alternative">已有方案（模型初筛） · {{item.alternative}}</p>
      <div class="actions-row">
        <a v-if="sourceUrl(item.url)" class="text-btn" :href="sourceUrl(item.url)" target="_blank" rel="noopener noreferrer">原文<Glyph name="open"/></a>
        <button class="text-btn" @click="viewReview(item)">审阅<Glyph name="right"/></button>
        <button v-if="topics.has(item.observation)" class="text-btn" @click="$emit('inspect',topics.get(item.observation)!.key)">查看关联主题<Glyph name="right"/></button>
        <SaveExperiment :title="item.title" :url="item.url" :domain="item.domain"
          :observation="item.observation" :revision="item.revision" :identity="item.identity" :fingerprint="item.fingerprint"/>
      </div>
    </article>
    <button v-if="matches.length>limit" class="btn" @click="limit+=10">加载更多 · 还有 {{matches.length-limit}} 条</button>
  </section>
</template>

<style scoped>
h2 small{margin-left:8px;font-weight:500}
.field{font-size:13px;max-width:100%}
.filters,.tags,.actions-row{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap}
.filters{margin:16px 0}
.filters button{padding:6px 10px;background:#f2f6f4;color:#4e645d;border-radius:7px;font-size:13px}
.filters button[aria-pressed=true]{background:#16644f;color:white}
.explain,p{margin:8px 0 0;color:var(--mute);font-size:13px}
article{padding:20px 0;border-top:1px solid var(--edge);overflow-wrap:anywhere}
article:last-child{padding-bottom:0}
.title{display:block;margin-top:8px;font-size:16px;text-align:left;font-weight:600;max-width:65em}
.title:hover{color:var(--green);text-decoration:underline}
.actions-row{margin-top:10px;gap:8px 18px}
.actions-row .glyph{width:13px;height:13px}
.actions-row :deep(.experiment-control){margin-left:auto}
@media(max-width:640px){
 .actions-row :deep(.experiment-control){margin-left:0}
 .filters,.tags{gap:6px}
 .filters button{font-size:12px;padding:6px 8px}
 .title{font-size:15px}
}
</style>
