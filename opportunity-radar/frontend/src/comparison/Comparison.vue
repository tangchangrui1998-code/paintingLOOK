<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, onUnmounted, ref, shallowRef, watch } from 'vue'
import { api, explain } from '../api'
import { domain } from '../domains'
import { bookLocked } from '../notebooks'
import { addExperiment, sameEvidence } from '../discovery/experiments'
import Glyph from '../components/Glyph.vue'
import { related, research, suggest, type Catalog, type Mark, type Related, type Position } from './catalog'
import Matrix from './Matrix.vue'
import Picker from './Picker.vue'
import Reader from './Reader.vue'

const props = defineProps<{params: URLSearchParams; revision: number}>()
const data = shallowRef<Catalog>()
const active = ref(false)
const names = ref<string[]>([])
const anchor = ref(0)
const picker = ref(false)
const marked = shallowRef<Mark[]>([])
const info = ref('')
const error = ref('')
const loading = ref(false)
const again = ref(0)
const editor = ref<HTMLDialogElement>()
const question = ref('')
const failed = ref(false)
const locked = bookLocked('experiments')
const stale = computed(()=>loading.value || !!error.value)
const products = computed(()=>names.value.flatMap(name=>data.value?.products.filter(p=>p.name===name) || []))
const rows = computed(()=>data.value ? related(data.value,products.value) : [])
const limited = computed(()=>products.value.some(p=>p.match_total>p.matches.length))
const selection = computed(()=>JSON.stringify([domain.value,props.params.get('product'),props.params.get('observation'),props.params.get('version')]))
let loaded = ''
function close() {
  picker.value = false
  editor.value?.close()
}
onActivated(()=>active.value=true)
onDeactivated(()=>{active.value=false;close()})
onUnmounted(close)
// Returning from review can change the URL while keeping the same evidence.
// Within a domain, reconcile temporary marks against the newly loaded versions.
watch(domain,()=>{marked.value=[]})
watch([active, selection, () => props.revision, again], async ([visible,key],_,cleanup)=>{
  if (!visible) return
  const fresh = key !== loaded
  if (fresh) {
    data.value = undefined
    names.value = []
    info.value = ''
    anchor.value = 0
  }
  close()
  const request = new AbortController()
  cleanup(()=>request.abort())
  loading.value = true
  error.value = ''
  try {
    const next = await api.comparison(domain.value,request.signal,props.params.get('observation'))
    if (request.signal.aborted) return
    data.value = next
    if (fresh || !products.value.length) {
      const name = props.params.get('product')
      const id = Number(props.params.get('observation'))
      const row = next.evidence[id]
      const matches = id && row && row.fingerprint===props.params.get('version')
        ? next.products.filter(p=>p.matches.some(m=>m.id===id)) : []
      const named = next.products.find(p=>p.name===name)
      anchor.value = matches.length ? id : 0
      if (name && !named) info.value = '该竞品不在当前范围，以下是本领域的候选产品。'
      if (id && !matches.length) info.value = '当前范围的候选证据里没有找到这条原文的相同版本。以下仅作浏览，可更换产品或领域。'
      names.value = (matches.length>1 ? matches.slice(0,3) : suggest(next,named||matches[0])).map(p=>p.name)
    }
    const kept = marked.value.filter(m=>rows.value.some(r=>sameEvidence(m.item,r.item)))
    if (kept.length!==marked.value.length) info.value='部分证据已更新或不再匹配，原标注已移出，请重新核对。'
    marked.value = kept
    loaded = key
  } catch (e) {
    if (!request.signal.aborted) error.value=explain(e)
  } finally {
    if (!request.signal.aborted) loading.value=false
  }
})
function choose(next:string[]) {
  const products = data.value!.products.filter(p=>next.includes(p.name))
  const linked = related(data.value!,products)
  const keep = marked.value.filter(m=>linked.some(r=>sameEvidence(m.item,r.item)))
  if (keep.length<marked.value.length && !confirm('更换后将移出不再关联的临时标注，继续吗？')) return
  names.value=next
  marked.value=keep
  anchor.value=0
  info.value=''
  picker.value=false
}
function mark(row:Related, role?:Position) {
  if (stale.value) return
  const keep = marked.value.filter(m=>!sameEvidence(m.item,row.item))
  if (role) keep.push({item:row.item,role})
  marked.value=keep
}
function clear(item:Mark) {
  marked.value=marked.value.filter(m=>m!==item)
}
async function prepare() {
  question.value='请复现最近一次真实任务，核对已有方案在哪一步遇到限制、替代成本有多高，以及哪些情况下无需新工具。'
  failed.value=false
  await nextTick()
  editor.value?.showModal()
}
function save() {
  if (stale.value || locked.value || !question.value.trim() || !products.value.length) return
  const source=research(products.value,marked.value,question.value)
  if (!source.evidence.length || !addExperiment(source,source.title)) {
    failed.value=true
    return
  }
  marked.value=[]
  close()
}
</script>

<template>
  <section class="comparison" :aria-busy="loading">
    <div class="between">
      <div>
        <h2>竞品对照 <small v-if="data">可选 {{data.products.length}} 款</small></h2>
        <p class="intro">按本机快照比较，报价以核查日为准。替代方案来自档案，适用范围需验证。</p>
      </div>
      <div class="actions">
        <button v-if="data?.products.length" class="btn" :disabled="stale" @click="picker=true"><Glyph name="search"/>选择产品</button>
        <button v-if="products.length" class="btn primary" :disabled="stale || locked" @click="prepare"><Glyph name="plus"/>保存为实验</button>
      </div>
    </div>
    <div v-if="error" role="alert" class="notice error">{{error}} {{data?'当前展示上次读取的内容。':''}} <button class="text-btn" @click="again++">重试</button></div>
    <div v-else-if="loading" role="status">正在核对本机快照…</div>
    <p v-else-if="info" class="notice" role="status">{{info}}</p>
    <template v-if="data && products.length">
      <Matrix :products="products" :changes="data.changes"/>
      <div class="between">
        <h2>核对需求与反证</h2>
        <button class="text-btn" :disabled="loading" @click="again++"><Glyph name="sync"/>更新对照</button>
      </div>
      <p class="intro">按来源链接、仓库或产品名查找本机资料。提及产品也可能是建议或反例。标注只在本页暂存，切换领域或刷新前请保存为实验。</p>
      <p v-if="limited" class="intro">每款产品最多展示 40 条候选证据，合并重复链接后列出。</p>
      <Reader v-if="rows.length" :rows="rows" :anchor="anchor" :marked="marked" :stale="stale" @mark="mark" @reload="again++"/>
      <div v-else class="surface state-panel"><h3>暂无可关联的需求证据</h3><p>产品仍可对照。可换一款竞品，或在审阅中心核查原始资料。</p></div>
      <div v-if="marked.length" class="surface detail-pad marked">
        <div class="between"><h3>待带入实验 · {{marked.length}} 条</h3><button class="text-btn" :disabled="stale || locked" @click="prepare">核对并保存<Glyph name="right"/></button></div>
        <div v-for="m in marked" :key="m.item.fingerprint" class="marker">
          <span class="badge" :class="{partial:m.role==='反证'}">{{m.role}}</span>
          <span>{{m.item.title}} · {{m.item.date}}</span>
          <button class="text-btn" :aria-label="'移除标注 '+m.item.title" @click="clear(m)">移除</button>
        </div>
      </div>
    </template>
    <div v-else-if="data" class="surface state-panel">
      <h3>当前范围暂无竞品档案</h3>
      <button class="text-btn" v-if="domain!=='all'" @click="domain='all'">查看全部领域</button>
    </div>
    <Picker v-if="data && picker" :products="data.products" :selected="products" @apply="choose" @close="picker=false"/>
    <dialog ref="editor" class="experiment-dialog" aria-label="将对照保存为实验">
      <form @submit.prevent="save">
        <h2>将对照保存为实验</h2>
        <p>{{products.map(p=>p.name).join(' / ')}}</p>
        <p class="intro">新建一项待调查实验，保留产品来源、归档报价、替代方案及手动标注的 {{marked.length}} 条证据。未选的关联资料不会带入。</p>
        <p class="intro" v-if="new Set(products.map(p=>p.domain)).size>1">跨领域对照将归入「未分类」，可在实验中重新指定。</p>
        <label>要验证的问题<textarea v-model="question" class="field" rows="4" maxlength="800" required/></label>
        <p class="error" v-if="failed" role="alert">未能保存，请检查本机笔记与来源。</p>
        <div class="actions">
          <button type="button" class="btn" @click="close">取消</button>
          <button type="submit" class="btn primary" :disabled="!question.trim() || locked || stale">创建并查看实验</button>
        </div>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.comparison{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;overflow-wrap:anywhere}
h2 small{margin-left:5px;font-weight:400}
.intro{margin:4px 0 0;color:var(--mute);font-size:13px}
.between+.intro{margin-top:-8px}
.actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.btn{font-size:13px}
.btn .glyph,.text-btn .glyph{width:15px;height:15px}
.marker{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:12px;margin-top:12px;font-size:13px}
.experiment-dialog{width:min(480px,94vw);border:none;color:var(--ink);border-radius:14px;padding:22px;overflow-wrap:anywhere}
.experiment-dialog::backdrop{background:#132d2873}
form label{display:block;margin-top:16px;font-size:13px}
textarea{display:block;width:100%;margin:5px 0 15px;resize:vertical}
form .actions{justify-content:flex-end}
@media(max-width:540px){.btn{padding:6px 9px}.actions{margin-top:6px}}
</style>
