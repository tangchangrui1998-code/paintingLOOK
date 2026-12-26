<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { api, explain, type Observation } from '../api'
import InlineTranslation from '../components/InlineTranslation.vue'
import { sameEvidence, viewReview } from '../discovery/experiments'
import SourceLink from '../market/SourceLink.vue'
import { fact } from '../overview/display'
import { paymentLabels } from '../overview/insights'
import type { Mark, Position, Related } from './catalog'

const props = defineProps<{rows:Related[]; anchor:number; marked:Mark[]; stale:boolean}>()
const emit = defineEmits<{mark:[row:Related, role?:Position]; reload:[]}>()
const picked = ref(props.anchor)
const query = ref('')
const retry = ref(0)
const record = shallowRef<Observation>()
const error = ref('')
const outdated = ref(false)
const roles:Position[] = ['支持','反证','待核实']
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  return props.rows.filter(({item,reasons})=> !term || [item.title,item.excerpt,item.summary,item.alternative,
    item.source,...reasons.map(r=>r.name)].some(text=>text?.toLowerCase().includes(term)))
})
const active = computed(() => filtered.value.find(r=>r.item.observation===picked.value) || filtered.value[0])
const current = computed(() => active.value?.item)
const role = computed(() => props.marked.find(m=>m.item.fingerprint===current.value?.fingerprint)?.role)
const summary = computed(() => {
  const full = record.value
  if (!full) return ''
  if (current.value.summary) return current.value.summary
  const intro = full.intro_zh?.trim()
  if (intro && full.intro_source!=='待补充' && intro!==full.title && !full.excerpt.includes(intro)) return intro
  return ''
})
watch(() => props.anchor, id=>{picked.value=id;query.value=''})
watch([current,retry],async ([item],_,cleanup)=>{
  error.value = ''
  outdated.value = false
  record.value = undefined
  if (!item) return
  const request = new AbortController()
  cleanup(()=>request.abort())
  try {
    const full = await api.observation(item.observation, request.signal)
    if (request.signal.aborted) return
    if (!sameEvidence(item,{...full,observation:full.id}) || full.reviews.user?.stage==='ignored') {
      outdated.value = true
      return
    }
    record.value = full
  } catch (e) {
    if (!request.signal.aborted) error.value = explain(e)
  }
},{immediate:true})
</script>

<template>
  <section class="reader surface" aria-label="关联证据对读">
    <div class="queue">
      <div class="between"><h3>关联证据 · {{rows.length}}</h3><small>已选 {{marked.length}} 条</small></div>
      <input type="search" class="field" aria-label="搜索关联证据" v-model="query" placeholder="搜索产品、标题或摘录"/>
      <div v-if="current" class="items">
        <button v-for="{item} of filtered" :key="item.observation" :aria-pressed="current.observation===item.observation" @click="picked=item.observation">
          <small>{{item.source}} · {{item.date}} <b>{{marked.find(m=>m.item.fingerprint===item.fingerprint)?.role}}</b></small>
          <span>{{fact(item)||item.title}}</span>
        </button>
      </div>
      <select v-if="current" class="field mobile" aria-label="选择关联证据" :value="current.observation"
        @change="picked=Number(($event.target as HTMLSelectElement).value)">
        <option v-for="{item} of filtered" :key="item.observation" :value="item.observation">
          {{item.date}} · {{fact(item)||item.title}}
        </option>
      </select>
      <button v-else class="text-btn" @click="query=''">没有匹配，清除搜索</button>
    </div>
    <div v-if="current" class="reading">
      <div class="between">
        <div class="tags">
          <span class="badge watch" v-for="match in active.reasons" :key="match.name">{{match.name}} · {{match.reason}}</span>
          <span class="badge partial" v-if="current.payment">{{paymentLabels[current.payment]}}</span>
        </div>
        <div class="links">
          <SourceLink :url="current.url">原文</SourceLink>
          <button type="button" class="text-btn" @click="viewReview(current)">进入审阅</button>
        </div>
      </div>
      <p v-if="outdated" role="alert" class="error">这条证据已更新或不再跟进，需重新核对。 <button class="text-btn" @click="emit('reload')">更新对照</button></p>
      <p v-else-if="error" role="alert" class="error">{{error}} <button class="text-btn" @click="retry++">重试读取</button></p>
      <template v-else-if="record">
        <div class="text-pair">
          <section>
            <small>{{current.kind==='需求证据'?'归档事实摘要':'原文摘录'}} · {{current.source}} · {{current.date}}</small>
            <h3>{{record.title}}</h3>
            <p dir="auto">{{record.excerpt || '未收录正文，请核对原文。'}}</p>
            <InlineTranslation v-if="current.kind!=='需求证据'" :item="record"/>
          </section>
          <section>
            <small v-if="summary || current.kind!=='需求证据'">{{current.summary?'模型初筛摘要':'中文参考'}}</small>
            <p v-if="summary || current.kind!=='需求证据'">{{summary || '没有额外的中文摘要。'}}</p>
            <small>{{current.alternative?'已有做法 · 模型初筛':'已有做法'}}</small>
            <p>{{current.alternative || '未记录，需核实目前如何完成这项工作。'}}</p>
            <small>核查反例</small>
            <p>现有方案在哪些情况下已经够用？遇到的问题能否通过设置或新版功能解决？</p>
          </section>
        </div>
        <div class="classify" role="group" aria-label="标注证据">
          <span>对你的假设</span>
          <button v-for="value of roles" :key="value" :disabled="stale" :aria-pressed="role===value"
                  @click="emit('mark',active,role===value?undefined:value)">{{value}}</button>
        </div>
      </template>
      <p v-else role="status">正在读取本机原文…</p>
    </div>
  </section>
</template>

<style scoped>
.reader{display:grid;grid-template-columns:minmax(230px,28%) minmax(0,1fr);overflow:hidden}
.queue,.reading{min-width:0;padding:18px}
.queue{border-right:1px solid var(--edge)}
.field{display:block;width:100%;font-size:13px;margin:12px 0}
.items{margin-inline:-18px;max-height:410px;overflow:auto;scrollbar-width:thin}
.items button{display:block;width:100%;text-align:left;padding:11px 16px;border-left:3px solid transparent}
.items span{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-weight:550;margin-top:4px}
.items button:hover{background:var(--wash)}
.items button[aria-pressed=true]{background:#eaf5ef;border-left-color:var(--green)}
.items b{color:var(--green)}
.tags,.links,.classify{display:flex;align-items:center;flex-wrap:wrap;gap:6px 12px}
.tags .badge{white-space:normal}
.text-pair{display:grid;grid-template-columns:1.4fr 1fr;gap:18px;margin:18px 0}
.text-pair section{min-width:0;overflow:auto;max-height:380px;scrollbar-width:thin}
.text-pair section+section{background:var(--wash);border-radius:10px;padding:14px;font-size:13px}
.text-pair h3{margin-top:6px}
.text-pair p{margin:6px 0 12px;line-height:1.7;white-space:pre-wrap}
.text-pair p:last-child{margin-bottom:0}
.classify{color:#4e645d;font-size:13px;border-top:1px solid var(--edge);padding-top:14px}
.classify button{padding:5px 10px;border:1px solid var(--edge);border-radius:7px}
.classify [aria-pressed=true]{background:var(--green);border-color:var(--green);color:#fff}
.mobile{display:none}
@media(max-width:1080px){.text-pair{grid-template-columns:minmax(0,1fr)}}
@media(max-width:760px){
  .reader{display:block}.queue{border:none;border-bottom:1px solid var(--edge)}
  .items{display:none}.mobile{display:block;margin-bottom:0}
  .classify{gap:5px}.classify button{padding:5px 8px}
}
</style>
