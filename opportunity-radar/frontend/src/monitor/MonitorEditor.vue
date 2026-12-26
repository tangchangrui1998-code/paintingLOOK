<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { explain } from '../api'
import Glyph from '../components/Glyph.vue'
import { domainNames } from '../domains'
import { fact } from '../overview/display'
import { queryMonitors } from './query'
import { validMonitors, type MonitorRule } from './schema'

const props = withDefaults(defineProps<{initial: MonitorRule; locked: boolean; error: string; editing?: boolean}>(), {
  editing: undefined,
})
const editing = computed(() => props.editing ?? !!props.initial.name)
const emit = defineEmits<{close: []; save: [rule: MonitorRule]}>()
const dialog = ref<HTMLDialogElement>()
const name = ref(props.initial.name)
const scope = ref(props.initial.domain)
const positive = ref(props.initial.include.join('，'))
const negative = ref(props.initial.exclude.join('，'))
const submitted = ref(false)
const retry = ref(0)
const busy = ref(false)
const failure = ref('')
const total = ref(0)
const examples = ref<{source: string; date: string; title: string}[]>([])

onMounted(() => dialog.value?.showModal())
onDeactivated(() => dialog.value?.close())
onBeforeUnmount(() => dialog.value?.close())

const key = (term: string) => term.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ')
function terms(raw: string) {
  const unique = new Map<string,string>()
  for (const value of raw.split(/[,，\r\n]/)) {
    const term = value.trim()
    if (term && !unique.has(key(term))) unique.set(key(term), term)
  }
  return [...unique.values()]
}
const include = computed(() => terms(positive.value))
const exclude = computed(() => terms(negative.value))
const controls = /[\x00-\x1f\x7f-\x9f\ud800-\udfff]/u
function problem(list: string[]) {
  if (list.length > 12) return '每组最多 12 个关键词。'
  if (list.some(term => term.length > 48)) return '每个关键词最多 48 个字符。'
  if (list.some(term => controls.test(term))) return '请移除关键词里的制表符或控制字符。'
  return ''
}
const nameError = computed(() => !name.value.trim() ? '请填写监测名称。' :
  controls.test(name.value.trim()) ? '请移除名称里的控制字符。' : '')
const includeError = computed(() => include.value.length ? problem(include.value) : '请至少输入一个关键词。')
const excludeError = computed(() => {
  const conflict = exclude.value.find(term => include.value.some(word => key(word) === key(term)))
  return problem(exclude.value) || (conflict ? '「'+conflict+'」不能同时包含和排除。' : '')
})

function rule(): MonitorRule {
  return {...props.initial, name:name.value.trim(), domain:scope.value, include:include.value, exclude:exclude.value}
}
const invalid = ref('')
async function save() {
  if (props.locked) return
  submitted.value = true
  const field = nameError.value ? 'name' : includeError.value ? 'include' : excludeError.value ? 'exclude' : ''
  if (field) {
    await nextTick()
    dialog.value?.querySelector<HTMLElement>('#monitor-' + field)?.focus()
    return
  }
  const value = rule()
  if (!validMonitors([value])) {
    invalid.value = '规则格式无效，请检查名称、领域和关键词。'
    return
  }
  emit('save', value)
}

// Exclude name edits and read receipts from the preview trigger. The watcher
// invalidates even the debounce timer when a draft becomes empty or invalid.
watch([scope, include, exclude, retry], (_, __, cleanup) => {
  examples.value = []
  failure.value = ''
  total.value = 0
  busy.value = !includeError.value && !excludeError.value
  if (!busy.value) return
  const controller = new AbortController()
  const timer = window.setTimeout(async () => {
    try {
      const data = await queryMonitors([rule()], 30, controller.signal)
      if (controller.signal.aborted) return
      const ids = data.results[0].ids
      total.value = ids.length
      examples.value = ids.slice(0, 3).map(id => {
        const item = data.evidence[id]
        return {source:item.source, date:item.date, title:fact(item) || item.title}
      })
    } catch (cause) {
      if (!controller.signal.aborted) failure.value = explain(cause)
    } finally {
      if (!controller.signal.aborted) busy.value = false
    }
  }, 280)
  cleanup(() => { window.clearTimeout(timer); controller.abort() })
}, {immediate:true})
</script>

<template>
  <dialog ref="dialog" class="monitor-editor" aria-labelledby="monitor-title" @close="emit('close')">
    <form @submit.prevent="save" @input="invalid=''" autocomplete="off" novalidate>
      <header>
        <Glyph name="radar"/>
        <h2 id="monitor-title">{{editing ? '编辑' : '新建'}}关键词监测</h2>
        <button class="icon-button" type="button" aria-label="关闭" @click="dialog?.close()"><Glyph name="close"/></button>
      </header>
      <div class="body">
        <fieldset :disabled="locked">
          <div class="identity">
            <div class="control">
              <label for="monitor-name">监测名称</label>
              <input class="field" id="monitor-name" v-model="name" autofocus required maxlength="60" spellcheck="false"
                     placeholder="例如，批量出片问题" :aria-invalid="submitted && !!nameError"
                     :aria-describedby="submitted && nameError ? 'monitor-name-error' : undefined"/>
              <small v-if="submitted && nameError" id="monitor-name-error" class="error">{{nameError}}</small>
            </div>
            <div class="control">
              <label for="monitor-domain">监测领域</label>
              <select class="field" id="monitor-domain" v-model="scope">
                <option value="all">全部领域</option>
                <option v-for="domain in domainNames" :key="domain" :value="domain">{{domain}}</option>
              </select>
            </div>
          </div>
          <div class="control">
            <div class="between"><label for="monitor-include">包含关键词</label><small>{{include.length}} / 12</small></div>
            <textarea class="field" id="monitor-include" v-model="positive" rows="3" required spellcheck="false"
                      placeholder="批量生成，batch render，漏片" aria-describedby="monitor-include-hint"
                      :aria-invalid="!!includeError && (submitted || !!positive)"/>
            <small id="monitor-include-hint" :class="{error:includeError && (submitted || positive)}">
              {{includeError && (submitted || positive) ? includeError : '匹配任意一个即可。用逗号或换行分隔，每个词最多 48 个字符。'}}
            </small>
          </div>
          <div class="control">
            <div class="between"><label for="monitor-exclude">排除关键词</label><small>选填 · {{exclude.length}} / 12</small></div>
            <textarea class="field" id="monitor-exclude" v-model="negative" rows="2" spellcheck="false"
                      placeholder="教程，tutorial" aria-describedby="monitor-exclude-hint" :aria-invalid="!!excludeError"/>
            <small id="monitor-exclude-hint" :class="{error:excludeError}">
              {{excludeError || '命中任一排除词就跳过。英文不区分大小写，重复词会自动合并。'}}
            </small>
          </div>
        </fieldset>
        <section class="preview" aria-label="近 30 天预览" :aria-busy="busy">
          <div class="between">
            <h3>近 30 天预览</h3>
            <span role="status">
              <span v-if="busy">正在匹配…</span>
              <span v-else-if="!includeError && !excludeError && !failure" class="badge watch">匹配 {{total}} 条</span>
            </span>
          </div>
          <p v-if="failure" role="alert" class="error">{{failure}} <button type="button" class="text-btn" @click="retry++">重试</button></p>
          <p v-else-if="includeError || excludeError">{{positive || submitted ? '请先检查关键词。' : '输入关键词后，这里会显示最近的匹配记录。'}}</p>
          <template v-else-if="!busy">
            <ul v-if="examples.length">
              <li v-for="(item,i) in examples" :key="i">
                <small>{{item.source}} · {{item.date}}</small>
                <b>{{item.title}}</b>
              </li>
            </ul>
            <p v-else>暂时没有匹配的线索。可以扩大领域，或保存规则等待新线索。</p>
          </template>
        </section>
      </div>
      <footer>
        <p v-if="error || invalid || locked" class="error" role="alert">{{error || invalid || '本机笔记暂不可写，请稍后再试。'}}</p>
        <div class="dialog-actions">
          <small>只筛选本机已有和后续入库的线索，不增加外部采集。</small>
          <button class="btn" type="button" @click="dialog?.close()">取消</button>
          <button class="btn primary" type="submit" :disabled="locked">保存监测</button>
        </div>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
:global(html:has(dialog.monitor-editor[open])){overflow:hidden}
dialog{--pad:22px;--limit:calc(100dvh - 32px);padding:0;width:min(830px,calc(100% - 32px));max-width:none;max-height:var(--limit);border:0;border-radius:16px;color:var(--ink);overflow:hidden;box-shadow:0 22px 80px #0c302f38}
dialog::backdrop{background:#0b262975}
form{display:grid;grid-template-rows:auto minmax(0,1fr) auto;grid-template-columns:minmax(0,1fr);max-height:var(--limit)}
header,.dialog-actions{display:flex;align-items:center;gap:10px}
header{padding:14px var(--pad);border-bottom:1px solid var(--edge)}
header>.glyph{color:var(--green);width:22px;height:22px}
.icon-button{margin-left:auto;color:var(--mute)}
.body{min-height:0;overflow:auto;overscroll-behavior:contain;padding:var(--pad);display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:var(--pad)}
fieldset,.control,.identity{display:grid;gap:6px;grid-template-columns:minmax(0,1fr);align-content:start}
fieldset{min-width:0;padding:0;margin:0;border:0;gap:16px}
.identity{grid-template-columns:minmax(0,1fr) 148px;gap:12px}
.control{min-width:0}
label{font-size:13px;font-weight:600}
.field{width:100%;font-size:14px;resize:vertical}
[aria-invalid=true]{border-color:#c4674b;outline-color:#c4674b}
.preview{background:#f1f7f4;border-radius:12px;padding:16px;overflow-wrap:anywhere}
.preview h3{font-size:14px}
.preview p,.preview [role=status]{font-size:13px;color:var(--mute)}
.preview p.error{color:#a03b2a}
ul{margin:0;padding:0;list-style:none}
li{margin-top:14px}
li+li{border-top:1px solid #d8e8df;padding-top:12px}
li b{font-size:13px;font-weight:550;margin-top:3px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
footer{border-top:1px solid var(--edge);padding:14px var(--pad)}
footer p{font-size:13px;margin:0 0 8px;overflow-wrap:anywhere}
.dialog-actions small{margin-right:auto}
@media(max-width:720px){
  dialog{--pad:16px;--limit:calc(100dvh - 20px);width:calc(100% - 20px)}
  .body{grid-template-columns:minmax(0,1fr)}
  .dialog-actions{display:grid;grid-template-columns:1fr 1.5fr;gap:8px}
  .dialog-actions small{grid-column:1/-1}
  header,footer{padding-block:10px}
}
@media(max-width:430px){.identity{grid-template-columns:minmax(0,1fr)}}
</style>
