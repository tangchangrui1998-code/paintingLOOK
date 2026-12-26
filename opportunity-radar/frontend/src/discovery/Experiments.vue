<script setup lang="ts">
import { computed, nextTick, onActivated, ref, watch } from 'vue'
import Glyph from '../components/Glyph.vue'
import { editExperiment, scopeExperiments as experiments, exportExperiments, jumpTo, phases, sources, viewIdea, viewReview, type Experiment } from './experiments'
import { domain, domainNames } from '../domains'
import { bookLocked, saving, bookError } from '../notebooks'
import { sourceUrl } from '../market/types'
import ExperimentTracker from './ExperimentTracker.vue'
import { completion, experimentDue, planStatus } from './experimentPlan'

const props = defineProps<{ day: string }>()
const locked = bookLocked('experiments')
const storageError = bookError('experiments')
const fields = [
  ['trial', '验证动作', '谁遇到什么问题、如何试、何时停止'],
  ['feedback', '真人反馈', '近期损失、原有办法、反证与价格反馈'],
  ['channel', '推广渠道', '渠道、具体动作、触达与试用'],
  ['sales', '实际成交与复盘', '付费单数、实收金额及币种、退款、维护工时和下次决定'],
] as const
const filter = ref('')
const schedule = ref('')
const dueCount = computed(() => experiments.value.filter(row => experimentDue(row,props.day)).length)
const query = ref('')
const opened = ref<string | undefined>(experiments.value[0]?.id)
const saved = ref(false)
const records = ref<HTMLElement>()
const filtered = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  return experiments.value.filter(row => (!filter.value || filter.value === row.phase)
    && (!schedule.value || (schedule.value==='due' ? experimentDue(row,props.day)
      : schedule.value==='open' ? row.plan && !row.plan.review
      : schedule.value==='reviewed' ? !!row.plan?.review : !row.plan))
    && (!keyword || [row.name, row.plan?.metric, row.plan?.review?.decision, row.plan?.review?.note,
      ...(row.plan?.entries.map(e=>e.note) || []), ...fields.map(([key]) => row[key]), ...(row.opportunities || []).map(o => o.name),
      ...sources(row).flatMap(e => [e.title, e.url])].join(' ').toLowerCase().includes(keyword)))
})

function findSaved() {
  if (!jumpTo.value) return
  query.value = filter.value = schedule.value = ''
  opened.value = jumpTo.value
  jumpTo.value = ''
  void nextTick(() => requestAnimationFrame(() => {
    records.value?.querySelector<HTMLElement>('[aria-expanded=true]')?.scrollIntoView({block:'nearest'})
  }))
}
findSaved()
onActivated(findSaved)
function filterChanged() {
  opened.value = filtered.value[0]?.id
}
watch([query, filter, schedule, domain], filterChanged, {flush: 'sync'})

function planSaved(id: string, ok: boolean) {
  saved.value = ok
  if (ok && !filtered.value.some(row=>row.id===id)) filterChanged()
}

function assign(row:Experiment,event:Event) {
  const el=event.target as HTMLSelectElement
  saved.value=editExperiment(row.id, {domain:el.value})
  if(!saved.value) el.value=row.domain || '未分类'
  else if (domain.value !== 'all') filterChanged()
}

function setPhase(item: Experiment, event: Event) {
  const menu = event.target as HTMLSelectElement
  const phase = phases.find(value => value === menu.value)
  if (!phase) return
  saved.value = editExperiment(item.id, { phase })
  if (!saved.value) menu.value = item.phase
  if (filter.value && filter.value !== phase) filterChanged()
}
function writeNote(id: string, key: typeof fields[number][0], event: Event) {
  saved.value = editExperiment(id, { [key]: (event.target as HTMLTextAreaElement).value })
}

</script>

<template>
  <div>
    <div class="between info">
      <span>同一份证据可用于多个实验。到审阅中心或机会库补充关联。</span>
      <span v-if="saved && !storageError && !saving" class="text-btn" role="status"><Glyph name="check"/>已保存至本机</span>
    </div>
    <div v-if="storageError" role="alert" class="notice error">{{storageError}}</div>
    <div v-if="experiments.length" class="controls">
      <label class="search">
        <Glyph name="search"/>
        <input v-model="query" type="search" aria-label="搜索实验与笔记" placeholder="搜索实验与笔记"/>
      </label>
      <select v-model="filter" aria-label="实验阶段">
        <option value="">全部阶段</option>
        <option v-for="phase of phases" :key="phase">{{phase}}</option>
      </select>
      <select v-model="schedule" aria-label="复盘筛选">
        <option value="">全部计划</option>
        <option value="due">已到复盘日</option>
        <option value="open">尚未复盘</option>
        <option value="reviewed">已复盘</option>
        <option value="none">未设计划</option>
      </select>
      <small role="status">{{filtered.length}} 项实验</small>
      <button v-if="dueCount" class="badge partial" @click="query='';filter='';schedule='due'">需复盘 {{dueCount}} 项</button>
      <button class="btn export" @click="exportExperiments(day)">{{domain==='all'?'导出实验 JSON':'导出本领域实验 JSON'}}</button>
    </div>
    <section v-if="filtered.length" ref="records" aria-label="实验列表" class="surface records">
      <article v-for="row in filtered" :key="row.id">
        <h3>
          <button class="row-title" :aria-expanded="opened===row.id"
                  @click="opened = opened===row.id ? undefined : row.id">
            <Glyph name="right"/>
            <span class="badge" :class="{ready:row.phase==='有成交',research:row.phase==='验证中'}">{{row.phase}}</span>
            <span class="name">{{row.name}}</span>
            <span v-if="row.plan" class="plan">
              <small>{{row.plan.metric}} · {{completion(row.plan)}}</small>
              <span class="badge" :class="{partial:experimentDue(row,day),ready:!!row.plan.review}">
                {{planStatus(row,day)}}{{row.plan.review ? '' : ' · '+row.plan.due}}
              </span>
            </span>
          </button>
        </h3>
        <div v-if="opened===row.id" class="record">
          <div class="between" style="flex-wrap:wrap;gap:10px">
            <label class="phase">调整阶段
              <select :disabled="locked" :value="row.phase" aria-label="调整阶段" @change="setPhase(row, $event)">
                <option v-for="phase of phases" :key="phase">{{phase}}</option>
              </select>
            </label>
            <label v-if="domainNames.length" class="phase">实验领域
              <select :disabled="locked" :value="row.domain || '未分类'" aria-label="实验领域" @change="assign(row,$event)">
                <option v-for="d in domainNames" :key="d" :value="d">{{d}}</option>
              </select>
            </label>
          </div>
          <ExperimentTracker :row="row" :day="day" :locked="locked" @persisted="planSaved(row.id,$event)"/>
          <div class="trail" v-if="row.opportunities?.length || sources(row).length">
            <div v-if="row.opportunities?.length" class="trail-row">
              <small>产品机会</small>
              <button v-for="idea in row.opportunities" :key="idea.id" class="text-btn" @click="viewIdea(idea)">
                {{idea.name}}<Glyph name="right"/>
              </button>
            </div>
            <div class="trail-row" v-for="(e,index) in sources(row)" :key="index">
              <small>依据 {{index+1}}</small>
              <button v-if="e.observation" class="text-btn" @click="viewReview(e)">
                审阅 #{{e.observation}}<template v-if="e.revision"> · 第 {{e.revision}} 版</template><Glyph name="right"/>
              </button>
              <small v-else-if="e.archivedObservation">原审阅 #{{e.archivedObservation}} 待核实，可从审阅中心重新关联</small>
              <a v-if="sourceUrl(e.url)" class="text-btn" :href="sourceUrl(e.url)" target="_blank" rel="noopener noreferrer" :title="e.url">
                {{e.title || '回查来源'}}<Glyph name="open"/>
              </a>
              <span v-else>{{e.title}}</span>
            </div>
          </div>
          <div class="fields">
            <label v-for="[key, title, hint] of fields" :key="key">{{title}}
              <textarea :disabled="locked" :aria-label="title" :value="row[key] || ''" :placeholder="hint" rows="3"
                        @input="writeNote(row.id, key, $event)"></textarea>
            </label>
          </div>
        </div>
      </article>
    </section>
    <section v-else class="surface empty">
      <template v-if="experiments.length">
        <h3>没有符合筛选条件的实验</h3>
        <button class="btn" @click="query=''; filter='';schedule=''">清除筛选</button>
      </template>
      <template v-else>
        <Glyph name="verify"/>
        <h3>还没有实验记录</h3>
        <p>从收入案例、开源线索、需求或产品机会中选择一条，点击「加入实验」。</p>
        <a href="#ideas" class="btn primary">选择产品机会<Glyph name="right"/></a>
      </template>
    </section>
  </div>
</template>

<style scoped>
.info{margin-bottom:13px;font-size:13px;color:var(--mute)}
.export{margin-left:auto;font-size:13px}
article + article{border-top:1px solid var(--edge)}
.row-title{scroll-margin-top:calc(var(--bar,84px) + 12px);display:flex;align-items:center;gap:10px;padding:17px 20px;text-align:left;width:100%;font-weight:600;overflow-wrap:anywhere}
.row-title:hover{color:var(--green)}
.name{min-width:0}
.plan{display:flex;flex-wrap:wrap;align-items:center;gap:5px 12px;margin-left:auto;font-weight:400}
.row-title .glyph{color:var(--green)}
.row-title[aria-expanded=true] .glyph{transform:rotate(90deg)}
.record{padding:0 22px 24px}
.phase{display:flex;align-items:center;gap:10px;font-size:13px}
.trail{display:grid;gap:10px;margin-top:18px;padding:12px 14px;background:var(--wash);border-radius:10px}
.trail-row{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 14px;font-size:13px;overflow-wrap:anywhere}
.trail-row .text-btn{white-space:normal;min-width:0;text-align:left;overflow-wrap:anywhere}
.trail-row .glyph{height:13px;width:13px}
.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:18px}
.fields label{font-size:13px;font-weight:550}
textarea{display:block;background:#fafcfb;border-radius:9px;border:1px solid var(--edge);font-size:14px;resize:vertical;line-height:1.7;width:100%;margin-top:6px;padding:12px;font-weight:400}
textarea::placeholder{color:var(--mute)}
@media(max-width:720px){
  .fields{grid-template-columns:minmax(0,1fr)}
  .row-title{padding:14px;gap:6px;flex-wrap:wrap}
  .name{flex:1 1 0}
  .plan{flex-basis:100%;margin-left:24px}
  .record{padding:0 14px 16px}
}
</style>
