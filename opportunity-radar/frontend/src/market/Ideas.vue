<script setup lang="ts">
import { computed, nextTick, onActivated, reactive, ref, watch } from 'vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import { byName, ideaTarget, mergeEvidence, opportunities, viewReview } from '../discovery/experiments'
import { readBook, saveBook, bookLocked, saving, bookError } from '../notebooks'
import { inScope } from '../domains'
import Toolbar from './Toolbar.vue'
import SourceLink from './SourceLink.vue'
import { type Need, type Idea } from './types'

type Progress = {stage: string; note: string}
type Notebook = Record<string, Progress>
const props = defineProps<{ideas: Idea[]; needs: Need[]; readonly: boolean}>()
const locked = bookLocked('ideas')
const storageError = bookError('ideas')
const stages = ['待调查','值得验证','准备开发','已放弃']
const library = computed(() => {
  const names = new Set(props.ideas.map(row => row.name))
  const local:Idea[] = props.readonly ? [] : opportunities.value
    .filter(o => inScope(o.domain) && !names.has(o.name))
    .map(o => ({
      name:o.name, target:o.custom ? '从审阅线索创建的本机机会' : '已关联证据的历史机会',
      stage:'待调查', topic:'', test:'', risk:'', stop:'',
    }))
  return [...local, ...props.ideas].map(item => ({
    ...item,
    evidence:mergeEvidence((item.links || []).map((url,i) => ({url, title:'依据 '+(i+1)})),
      props.readonly ? [] : byName.value.get(item.name)?.evidence || []),
  }))
})
const focus = ref('')
const grid = ref<HTMLElement>()
function reveal() {
  if (!ideaTarget.value) return
  selected.value = ''
  focus.value = ideaTarget.value
  ideaTarget.value = ''
  void nextTick(() => requestAnimationFrame(() => {
    grid.value?.querySelector<HTMLElement>('.highlight')?.scrollIntoView({block:'nearest'})
  }))
}
const progress = reactive(new Map<string, Progress>())
const dirty = new Set<string>()
const selected = ref('')
const upload = ref<HTMLInputElement>()
const message = ref('')
const failed = ref(false)
const topics = computed(() => new Set(props.needs.map(n => n.topic)))
const visible = computed(() => library.value.filter(i => !selected.value || progress.get(i.name)?.stage === selected.value))

// Keep unfamiliar stages visible until the user explicitly replaces one.
const oldStages = computed(() => new Set(library.value.map(idea =>
  progress.get(idea.name)?.stage || '').filter(s => s && !stages.includes(s))))

function valid(value: unknown): value is Progress {
  return !!value && typeof value === 'object' &&
    'note' in value && typeof value.note === 'string' &&
    'stage' in value && typeof value.stage === 'string'
}

function restore() {
  const saved = props.readonly ? {} : readBook<Notebook>('ideas', {})
  for (const idea of library.value) {
    if (dirty.has(idea.name)) continue
    const entry = saved[idea.name]
    progress.set(idea.name, valid(entry) ? entry : {stage: idea.stage, note: ''})
  }
}
watch(library, restore, {immediate:true})
onActivated(reveal)
reveal()

function persist() {
  const updates = Object.fromEntries([...dirty].map(name => [name, progress.get(name)]))
  failed.value = !saveBook('ideas', {...readBook<Notebook>('ideas', {}), ...updates})
  if (!failed.value) dirty.clear()
  message.value = failed.value ? '暂未保存，请导出进度备份。' : '已保存至本机'
}

function edit(name: string, field: keyof Progress, event: Event) {
  if (props.readonly || locked.value) return
  const entry = progress.get(name)
  if (!entry) return
  entry[field] = (event.target as HTMLSelectElement | HTMLTextAreaElement).value
  dirty.add(name)
  persist()
}

function download() {
  const notes = JSON.stringify(Object.fromEntries(progress), null, 2)
  const anchor = document.createElement('a')
  anchor.download = 'radar-notes.json'
  anchor.href = URL.createObjectURL(new Blob([notes], {type:'application/json'}))
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
}

async function importFile() {
  const file = upload.value?.files?.[0]
  if (!file || props.readonly || locked.value) return
  try {
    const saved = JSON.parse(await file.text())
    const updates: [string, Progress][] = []
    for (const {name} of library.value) {
      const entry = saved?.[name]
      if (valid(entry)) updates.push([name, {stage:entry.stage, note:entry.note}])
    }
    if (!updates.length) throw Error()
    if (!confirm('导入将覆盖 ' + updates.length + ' 项同名机会的本地进度，继续吗？')) return
    for (const [name, entry] of updates) {
      progress.set(name, entry)
      dirty.add(name)
    }
    persist()
  } catch {
    failed.value = true
    message.value = '未找到有效进度，请检查文件。'
  } finally {
    if (upload.value) upload.value.value = ''
  }
}
</script>

<template>
  <p class="mk-hint">{{readonly ? '展示日报记录的阶段。' : '阶段、笔记和关联保存在本机数据库。'}}验证方法里的数字是预设门槛。</p>
  <Toolbar :count="visible.length" unit="个机会" empty="此阶段暂无产品" @reset="selected = ''">
    <select v-model="selected" aria-label="阶段">
      <option value="">全部阶段</option>
      <option v-for="stage in stages" :key="stage">{{stage}}</option>
      <option v-for="stage in oldStages" :key="stage" :value="stage">{{stage}}（旧阶段）</option>
    </select>
    <template v-if="!readonly">
      <button class="btn" @click="download">导出进度</button>
      <button class="btn" :disabled="locked" @click="upload?.click()">导入进度</button>
      <input ref="upload" type="file" accept=".json" hidden @change="importFile">
      <small v-if="message && !storageError && !saving" role="status" :class="failed ? 'error' : 'ok'">{{message}}</small>
    </template>
  </Toolbar>
  <div v-if="visible.length" ref="grid" class="mk-grid">
    <article v-for="idea in visible" :key="idea.name" class="surface mk-card" :class="{highlight:focus===idea.name}">
      <div class="between">
        <h2>{{idea.name}}</h2>
        <span v-if="readonly" class="badge">{{idea.stage}}</span>
        <select v-else :disabled="locked" :aria-label="idea.name + ' 阶段'" :value="progress.get(idea.name)?.stage"
                @change="edit(idea.name, 'stage', $event)">
          <option v-if="!stages.includes(progress.get(idea.name)?.stage ?? '')"
                  :value="progress.get(idea.name)?.stage" disabled>{{progress.get(idea.name)?.stage || '未标记'}}（旧阶段）</option>
          <option v-for="stage in stages" :key="stage">{{stage}}</option>
        </select>
      </div>
      <p class="mk-target">{{idea.target}}</p>
      <dl v-if="idea.test || idea.risk || idea.stop" class="mk-fields">
        <dt>验证方法</dt><dd>{{idea.test}}</dd>
        <dt>反证</dt><dd>{{idea.risk}}</dd>
        <dt>停止条件</dt><dd>{{idea.stop}}</dd>
      </dl>
      <textarea v-if="!readonly" :disabled="locked" :aria-label="idea.name + ' 笔记'" rows="2" placeholder="记录访谈、报价与实验结果…"
                :value="progress.get(idea.name)?.note" @input="edit(idea.name, 'note', $event)"></textarea>
      <div class="mk-links">
        <template v-for="(e,index) in idea.evidence" :key="index">
          <button v-if="e.observation" class="text-btn" :title="e.title" @click="viewReview(e)">
            审阅 #{{e.observation}}<template v-if="e.revision"> · 第 {{e.revision}} 版</template> →
          </button>
          <template v-else>
            <small v-if="e.archivedObservation">原审阅 #{{e.archivedObservation}} 待核实</small>
            <SourceLink :url="e.url">依据 {{index + 1}}</SourceLink>
          </template>
        </template>
        <a v-if="topics.has(idea.topic)" :href="'#needs?topic=' + encodeURIComponent(idea.topic)" class="text-btn">查看相关需求</a>
        <SaveExperiment v-if="!readonly" :title="idea.name" :idea="idea.name" :evidence="idea.evidence" :note="idea.test"/>
      </div>
    </article>
  </div>
</template>

<style scoped>
.mk-card .between{align-items:center}
.highlight{border-color:#64a28d;scroll-margin-top:calc(var(--bar,84px) + 12px)}
h2{flex:1 1 200px}
.mk-card select{max-width:100%;height:32px;color:var(--green);background:#edf6f1;border-color:transparent}
.mk-card textarea{padding:10px 12px;resize:vertical;line-height:1.65;min-height:64px;background:var(--wash);margin-top:auto}
.mk-card .mk-links{margin-top:0}
.mk-tools .btn{padding:7px 12px;font-size:13px}
</style>
