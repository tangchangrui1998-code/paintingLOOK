<script setup lang="ts">
import { beginTrial } from '../domestic/trials'
import { computed, onActivated, ref, watch } from 'vue'
import Glyph from '../components/Glyph.vue'
import { editExperiment, scopeExperiments as experiments, exportExperiments, jumpTo, phases, storageError, type Experiment } from './experiments'
import { domain, domainNames } from '../domains'

defineProps<{ day: string }>()
const fields = [
  ['trial', '验证动作', '谁遇到什么问题、如何试、何时停止'],
  ['feedback', '真人反馈', '近期损失、原有办法、反证与价格反馈'],
  ['channel', '推广渠道', '渠道、具体动作、触达与试用'],
  ['sales', '实际成交与复盘', '付费单数、实收金额及币种、退款、维护工时和下次决定'],
] as const
const filter = ref('')
const query = ref('')
const opened = ref<string | undefined>(experiments.value[0]?.url)
const saved = ref(false)
const filtered = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  return experiments.value.filter(row => (!filter.value || filter.value === row.phase)
    && (!keyword || [row.name, ...fields.map(([key]) => row[key])].join(' ').toLowerCase().includes(keyword)))
})

function findSaved() {
  if (!jumpTo.value) return
  query.value = filter.value = ''
  opened.value = jumpTo.value
  jumpTo.value = ''
  saved.value = true
}
findSaved()
onActivated(findSaved)
function filterChanged() {
  opened.value = filtered.value[0]?.url
}
watch([query, filter, domain], filterChanged, {flush: 'sync'})

function assign(row:Experiment,event:Event) {
  const el=event.target as HTMLSelectElement
  saved.value=editExperiment(row.url, {domain:el.value})
  if(!saved.value) el.value=row.domain || '未分类'
  else if (domain.value !== 'all') filterChanged()
}

function setPhase(item: Experiment, event: Event) {
  const menu = event.target as HTMLSelectElement
  const phase = phases.find(value => value === menu.value)
  if (!phase) return
  saved.value = editExperiment(item.url, { phase })
  if (!saved.value) menu.value = item.phase
  if (filter.value && filter.value !== phase) filterChanged()
}
function writeNote(url: string, key: typeof fields[number][0], event: Event) {
  saved.value = editExperiment(url, { [key]: (event.target as HTMLTextAreaElement).value })
}

function viewSource(url: string) {
  try {
    const parsed = new URL(url)
    if (parsed.protocol === 'https:' && !parsed.username && !parsed.password) return parsed.href
  } catch { /* Preserve notes even when an old source link is no longer valid. */ }
}
</script>

<template>
  <div>
    <div class="between info">
      <span>实验按来源链接去重，仅保存在当前浏览器。</span>
      <span v-if="saved && !storageError" class="text-btn" role="status"><Glyph name="check"/>已保存至本机</span>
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
      <small role="status">{{filtered.length}} 项实验</small>
      <button class="btn export" @click="exportExperiments(day)">{{domain==='all'?'导出实验 JSON':'导出本领域实验 JSON'}}</button>
    </div>
    <section v-if="filtered.length" aria-label="实验列表" class="surface records">
      <article v-for="row in filtered" :key="row.url">
        <h3>
          <button class="row-title" :aria-expanded="opened===row.url"
                  @click="opened = opened===row.url ? undefined : row.url">
            <Glyph name="right"/>
            <span class="badge" :class="{ready:row.phase==='有成交',research:row.phase==='验证中'}">{{row.phase}}</span>
            <span>{{row.name}}</span>
          </button>
        </h3>
        <div v-if="opened===row.url" class="record">
          <div class="between" style="flex-wrap:wrap;gap:10px">
            <label class="phase">调整阶段
              <select :value="row.phase" aria-label="调整阶段" @change="setPhase(row, $event)">
                <option v-for="phase of phases" :key="phase">{{phase}}</option>
              </select>
            </label>
            <label v-if="domainNames.length" class="phase">实验领域
              <select :value="row.domain || '未分类'" aria-label="实验领域" @change="assign(row,$event)">
                <option v-for="d in domainNames" :key="d" :value="d">{{d}}</option>
              </select>
            </label>
            <button class="text-btn" @click="beginTrial({idea:row.name, hypothesis:row.trial, url:viewSource(row.url)})">发起国内实验 →</button>
            <a v-if="viewSource(row.url)" class="text-btn" :href="viewSource(row.url)" target="_blank" rel="noopener noreferrer">回查来源<Glyph name="open"/></a>
          </div>
          <div class="fields">
            <label v-for="[key, title, hint] of fields" :key="key">{{title}}
              <textarea :aria-label="title" :value="row[key] || ''" :placeholder="hint" rows="3"
                        @input="writeNote(row.url, key, $event)"></textarea>
            </label>
          </div>
        </div>
      </article>
    </section>
    <section v-else class="surface empty">
      <template v-if="experiments.length">
        <h3>没有符合筛选条件的实验</h3>
        <button class="btn" @click="query=''; filter=''">清除筛选</button>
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
.row-title{display:flex;align-items:center;gap:10px;padding:17px 20px;text-align:left;width:100%;font-weight:600;overflow-wrap:anywhere}
.row-title:hover{color:var(--green)}
.row-title .glyph{color:var(--green)}
.row-title[aria-expanded=true] .glyph{transform:rotate(90deg)}
.record{padding:0 22px 24px}
.phase{display:flex;align-items:center;gap:10px;font-size:13px}
.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:18px}
.fields label{font-size:13px;font-weight:550}
textarea{display:block;background:#fafcfb;border-radius:9px;border:1px solid var(--edge);font-size:14px;resize:vertical;line-height:1.7;width:100%;margin-top:6px;padding:12px;font-weight:400}
textarea::placeholder{color:var(--mute)}
@media(max-width:720px){
  .fields{grid-template-columns:minmax(0,1fr)}
  .row-title{padding:14px;gap:6px}
  .record{padding:0 14px 16px}
}
</style>
