<script setup lang="ts">
import { computed, nextTick, onDeactivated, ref, watch } from 'vue'
import Glyph from '../components/Glyph.vue'
import { bookLocked } from '../notebooks'
import { api } from '../api'
import { domain, inScope } from '../domains'
import type { Idea } from '../market/types'
import {
  addExperiment, byName, canAttach, experiments, matches, mergeEvidence, opportunities, rememberIdea,
  sameEvidence, viewExperiment, viewIdea, type Evidence, type Experiment, type Source,
} from './experiments'

const props = defineProps<{
  title:string; url?:string; note?:string; domain?:string; evidence?:readonly Evidence[]
  origin?:string; idea?:string; observation?:number; revision?:number; identity?:string; fingerprint?:string
}>()
const source = computed<Source>(() => ({
  title:props.title, note:props.note, domain:props.domain, idea:props.idea,
  origin:props.observation ? 'review/' + props.identity : props.origin,
  evidence:props.evidence || [{
    url:props.url || '', title:props.title, observation:props.observation, revision:props.revision,
    identity:props.identity, fingerprint:props.fingerprint,
  }],
}))
const saved = computed(() => experiments.value.filter(row => matches(row, source.value)))
const related = computed(() => !props.observation ? [] : opportunities.value.filter(idea =>
  idea.evidence.some(e => sameEvidence(e,source.value.evidence[0]))))
const dialog = ref<HTMLDialogElement>()
const show = ref(false)
const catalog = ref<Idea[]>([])
const loading = ref(false)
const error = ref('')
const mode = ref<'experiment'|'idea'|'new'>('experiment')
const ideasLocked = bookLocked('opportunities')
const experimentsLocked = bookLocked('experiments')
const locked = computed(() => experimentsLocked.value || (!!props.idea && ideasLocked.value))
const submitLocked = computed(() => mode.value === 'idea' ? ideasLocked.value : locked.value)
const name = ref('')
const target = ref('')
const candidates = computed(() => experiments.value.filter(row => canAttach(row, source.value)))
// An observation may be opened outside the global filter, e.g. via a monitor.
const ideaScope = computed(() => props.domain || domain.value)
const choices = computed(() => [...new Set([
  ...opportunities.value.filter(o => inScope(o.domain, ideaScope.value)).map(o => o.name),
  ...catalog.value.map(idea => idea.name),
])].filter(title => !related.value.some(o => o.name === title)))
const manual = computed(() => mode.value === 'new' || (mode.value === 'idea' && !target.value))

function close() { dialog.value?.close() }
onDeactivated(close)
watch(() => [props.observation, props.title, props.url, props.origin, ideaScope.value], close)
let requestId = 0
async function prepare() {
  const request = ++requestId
  catalog.value = []
  loading.value = true
  error.value = ''
  try {
    const data = await api.workspace(ideaScope.value)
    if (request === requestId && !data.mirror) catalog.value = data.ideas
  } catch {
    if (request === requestId) error.value = '暂时无法读取机会库，仍可关联已有的本机记录。'
  } finally {
    if (request === requestId) loading.value = false
  }
}
async function open() {
  show.value = true
  target.value = name.value = ''
  mode.value = props.observation ? 'idea' : candidates.value.length ? 'experiment' : 'new'
  await nextTick()
  dialog.value?.showModal()
  if (props.observation) void prepare()
}
function visit(row: Experiment) {
  close()
  viewExperiment(row)
}
function submit() {
  if (submitLocked.value) return
  const title = manual.value ? name.value.trim() : target.value
  if (!title) return
  if (mode.value === 'idea') {
    if (duplicate.value) return
    const published = catalog.value.find(item => item.name === title)
    const links = published?.links?.map((url, i) => ({url, title:'依据 ' + (i+1)})) || []
    const linked = rememberIdea(title, {...source.value, evidence:mergeEvidence(links,source.value.evidence)}, manual.value)
    if (linked) {
      close()
      viewIdea(linked)
    }
    return
  }
  const existing = mode.value === 'experiment' ? candidates.value.find(row => row.id === title) : undefined
  if (mode.value === 'experiment' && !existing) return
  if (addExperiment(source.value, title, existing)) close()
}
const duplicate = computed(() => mode.value === 'idea' && manual.value &&
  (['__proto__','constructor','prototype'].includes(name.value.trim()) ||
   byName.value.has(name.value.trim()) || catalog.value.some(item => item.name === name.value.trim())))
</script>

<template>
  <span v-if="url || observation || idea || evidence?.length" class="experiment-control">
    <button class="sc-save" type="button" :disabled="locked && !saved.length" :class="{saved:saved.length}"
            @click="saved.length ? visit(saved[0]) : addExperiment(source,title)">
      <Glyph v-if="saved.length" name="check"/>
      {{ saved.length ? '已加入实验' : '加入实验' }}
      <Glyph v-if="saved.length" name="right"/>
    </button>
    <small v-if="saved.length">{{saved.length > 1 ? saved.length + ' 项实验' : saved[0].phase}}</small>
    <button v-if="observation || experiments.length" class="text-btn" type="button" @click="open">
      {{observation ? '关联机会或实验' : '更多关联'}}
    </button>
    <button v-for="item in related" :key="item.id" type="button" class="text-btn related" @click="viewIdea(item)">
      机会 · {{item.name}}<Glyph name="right"/>
    </button>
    <Teleport v-if="show" to="body">
      <dialog ref="dialog" aria-label="关联研究资料" @close="show = false" @click.self="close">
        <form @submit.prevent="submit">
          <div class="between">
            <h2>关联研究资料</h2>
            <button type="button" class="text-btn" @click="close">取消</button>
          </div>
          <p>{{title}}</p>
          <div v-if="saved.length" class="linked">
            <small>已关联的实验</small>
            <button v-for="row in saved" :key="row.id" type="button" @click="visit(row)">
              <span class="badge">{{row.phase}}</span> {{row.name}} <Glyph name="right"/>
            </button>
          </div>
          <label>下一步
            <select v-model="mode" aria-label="选择关联操作" @change="target=name=''">
              <option v-if="observation" value="idea">加入产品机会</option>
              <option v-if="candidates.length" value="experiment">补充到已有实验</option>
              <option value="new">用这份证据另建实验</option>
            </select>
          </label>
          <template v-if="mode==='idea'">
            <small v-if="loading">正在读取产品机会…</small>
            <small v-if="error" class="error">{{error}}</small>
            <label>产品机会
              <select v-model="target" :disabled="loading">
                <option value="">新建机会卡</option>
                <option v-for="item in choices" :key="item">{{item}}</option>
              </select>
            </label>
          </template>
          <label v-if="mode==='experiment'">目标实验
            <select v-model="target" required>
              <option value="">选择已有实验</option>
              <option v-for="row in candidates" :key="row.id" :value="row.id">
                {{row.name}} · {{row.phase}} · {{row.domain || '未分类'}}
              </option>
            </select>
          </label>
          <label v-if="manual">{{mode==='idea'?'机会名称':'实验名称'}}
            <input v-model="name" maxlength="180" required placeholder="写下想验证的具体问题"/>
          </label>
          <small v-if="duplicate" class="error">名称重复或不可用，请选择已有项目或换个名称。</small>
          <small v-else>保留已有笔记和判断，关联时不会更改审阅阶段。</small>
          <button type="submit" class="btn primary" :disabled="submitLocked || duplicate || (mode==='idea' && loading) || !(manual ? name.trim() : target)">
            {{mode==='idea' ? (manual ? '创建并查看机会' : '关联并查看机会') : mode==='new' ? '创建实验' : '关联并查看实验'}}
          </button>
        </form>
      </dialog>
    </Teleport>
  </span>
</template>

<style scoped>
.experiment-control{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px 10px;max-width:100%;min-width:0}
.sc-save{display:inline-flex;align-items:center;gap:3px;white-space:nowrap;color:var(--green);font-size:13px;background:#e6f4ee;font-weight:550;border-radius:7px;padding:5px 10px}
.sc-save.saved{background:var(--wash)}
.sc-save:hover{background:#d7ede2}
.glyph{width:14px;height:14px}
.related{white-space:normal;overflow-wrap:anywhere;text-align:left;min-width:0}
dialog{box-sizing:border-box;padding:0;color:var(--ink);border:none;border-radius:16px;width:min(460px,94vw);max-height:92dvh}
dialog::backdrop{background:#122e2866}
form,.linked,label{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
form{padding:clamp(15px,4vw,24px);gap:16px;overflow-wrap:anywhere}
p{color:var(--mute);margin:0;max-height:16vh;overflow:auto}
.linked{max-height:27vh;overflow:auto}
.linked button{display:flex;gap:8px;align-items:center;text-align:left;overflow-wrap:anywhere;color:var(--green)}
label{font-size:13px;font-weight:550}
input,select{font-weight:400;padding:9px 10px;border-radius:8px;border:1px solid #ccdcd6;background:white;width:100%;min-width:0}
</style>
