<script setup lang="ts">
import { beginTrial } from '../domestic/trials'
import { computed, onActivated, reactive, ref, watch } from 'vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import Toolbar from './Toolbar.vue'
import SourceLink from './SourceLink.vue'
import { type Need, type Idea } from './types'

type Progress = {stage: string; note: string}
type Notebook = Record<string, Progress>
const props = defineProps<{ideas: Idea[]; needs: Need[]; readonly: boolean}>()
const stages = ['待调查','值得验证','准备开发','已放弃']
const storageKey = 'radar.v1.ideas'
const progress = reactive(new Map<string, Progress>())
const dirty = new Set<string>()
const selected = ref('')
const upload = ref<HTMLInputElement>()
const message = ref('')
const failed = ref(false)
const topics = computed(() => new Set(props.needs.map(n => n.topic)))
const visible = computed(() => props.ideas.filter(i => !selected.value || progress.get(i.name)?.stage === selected.value))

function valid(value: unknown): value is Progress {
  return !!value && typeof value === 'object' &&
    'note' in value && typeof value.note === 'string' &&
    'stage' in value && typeof value.stage === 'string' && stages.includes(value.stage)
}

function notebook(): Notebook {
  const raw: unknown = JSON.parse(localStorage.getItem(storageKey) || '{}')
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw Error()
  return raw as Notebook
}

function restore() {
  let saved: Notebook = {}
  if (!props.readonly) {
    try { saved = notebook() }
    catch {
      failed.value = true
      message.value = '无法读取当前浏览器进度。编辑后请导出备份。'
    }
  }
  for (const idea of props.ideas) {
    if (dirty.has(idea.name)) continue
    const entry = saved[idea.name]
    progress.set(idea.name, valid(entry) ? entry : {stage: idea.stage, note: ''})
  }
}
watch(() => props.ideas, restore, {immediate:true})
onActivated(restore)

function persist() {
  try {
    // Keep records outside the current dataset, including changes from other tabs.
    const saved = notebook()
    const updates = Object.fromEntries([...dirty].map(name => [name, progress.get(name)]))
    localStorage.setItem(storageKey, JSON.stringify({...saved, ...updates}))
    dirty.clear()
    failed.value = false
    message.value = '已保存至本机'
  } catch {
    failed.value = true
    message.value = '暂未写入本机，请导出进度备份。'
  }
}

function edit(name: string, field: keyof Progress, event: Event) {
  if (props.readonly) return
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
  if (!file || props.readonly) return
  try {
    const saved = JSON.parse(await file.text())
    const updates: [string, Progress][] = []
    for (const {name} of props.ideas) {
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
  <p class="mk-hint">{{readonly ? '展示日报记录的阶段。' : '阶段和笔记仅保存在当前浏览器，换设备前请导出。'}}验证方法里的数字是预设门槛。</p>
  <Toolbar :count="visible.length" unit="个机会" empty="此阶段暂无产品" @reset="selected = ''">
    <select v-model="selected" aria-label="阶段">
      <option value="">全部阶段</option>
      <option v-for="stage in stages" :key="stage">{{stage}}</option>
    </select>
    <template v-if="!readonly">
      <button class="btn" @click="download">导出进度</button>
      <button class="btn" @click="upload?.click()">导入进度</button>
      <input ref="upload" type="file" accept=".json" hidden @change="importFile">
      <small v-if="message" role="status" :class="failed ? 'error' : 'ok'">{{message}}</small>
    </template>
  </Toolbar>
  <div v-if="visible.length" class="mk-grid">
    <article v-for="idea in visible" :key="idea.name" class="surface mk-card">
      <div class="between">
        <h2>{{idea.name}}</h2>
        <span v-if="readonly" class="badge">{{idea.stage}}</span>
        <select v-else :aria-label="idea.name + ' 阶段'" :value="progress.get(idea.name)?.stage"
                @change="edit(idea.name, 'stage', $event)">
          <option v-for="stage in stages" :key="stage">{{stage}}</option>
        </select>
      </div>
      <p class="mk-target">{{idea.target}}</p>
      <dl class="mk-fields">
        <dt>验证方法</dt><dd>{{idea.test}}</dd>
        <dt>反证</dt><dd>{{idea.risk}}</dd>
        <dt>停止条件</dt><dd>{{idea.stop}}</dd>
      </dl>
      <textarea v-if="!readonly" :aria-label="idea.name + ' 笔记'" rows="2" placeholder="记录访谈、报价与实验结果…"
                :value="progress.get(idea.name)?.note" @input="edit(idea.name, 'note', $event)"></textarea>
      <div class="mk-links">
        <SourceLink v-for="(url, index) in idea.links" :key="url" :url="url">依据 {{index + 1}}</SourceLink>
        <a v-if="topics.has(idea.topic)" :href="'#needs?topic=' + encodeURIComponent(idea.topic)" class="text-btn">查看相关需求</a>
        <button v-if="!readonly" class="text-btn" @click="beginTrial({idea:idea.name, hypothesis:idea.test, stop_rule:idea.stop, url:idea.links?.[0]})">发起国内实验 →</button>
        <SaveExperiment v-if="!readonly" :title="idea.name" :url="idea.links?.[0]" :note="idea.test"/>
      </div>
    </article>
  </div>
</template>

<style scoped>
.mk-card .between{align-items:center}
h2{flex:1 1 200px}
.mk-card select{height:32px;color:var(--green);background:#edf6f1;border-color:transparent}
.mk-card textarea{padding:10px 12px;resize:vertical;line-height:1.65;min-height:64px;background:var(--wash);margin-top:auto}
.mk-card .mk-links{margin-top:0}
.mk-tools .btn{padding:7px 12px;font-size:13px}
</style>
