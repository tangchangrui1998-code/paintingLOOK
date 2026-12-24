<script setup lang="ts">
import { computed, nextTick, onUnmounted, reactive, ref, watch } from 'vue'
import { aiLabels, api, explain, stages, type Filters, type Observation, type Results, type Status } from '../api'
import { useReviews } from '../useReviews'
import { domain } from '../domains'
import { reviewTarget, sameEvidence, type Evidence } from '../discovery/experiments'
import EvidencePanel from './EvidencePanel.vue'
import InlineTranslation from './InlineTranslation.vue'
import Glyph from './Glyph.vue'

const props = defineProps<{ status?: Status; refresh: number }>()
const emit = defineEmits<{ saved: []; classified: [] }>()
const tabs = { all: '全部', ...stages }
const filters = reactive<Filters>({stage: 'all', ai: 'all', q: '', source: 'all', domain: domain.value, page: 1, size: 30})
const results = ref<Results>({total: 0, items: [], sources: []})
const counts = computed(() => results.value.stage_counts || (domain.value === 'all' ? props.status?.counts : undefined))
watch(domain, value => {
  filters.domain = value
  pinned.value = undefined
  detail.value = false
  results.value = {total:0,items:[],sources:results.value.sources}
  loading.value = true
})
const pages = computed(() => Math.max(1, Math.ceil(results.value.total / filters.size)))
const selected = ref<number>()
const pinned = ref<Observation>()
const active = computed(() => pinned.value || results.value.items.find(item => item.id === selected.value))
const position = computed(() => results.value.items.findIndex(item => item.id === selected.value))
const list = ref<HTMLElement>()
const detail = ref(false)
const error = ref('')
const loading = ref(true)
const { drafts, errors, saving, edit, save } = useReviews(onSaved, refreshDraft)
const hiddenDrafts = computed(() => [...drafts.keys()].filter(id =>
  id !== active.value?.id && !results.value.items.some(item => item.id === id)))
const saved = ref('')
let timer: number | undefined
let toastTimer: number | undefined
let controller: AbortController | undefined

function reset() {
  filters.q = ''
  filters.ai = filters.stage = filters.source = 'all'
  domain.value = 'all'
}

function showReady() {
  backToList()
  filters.q = ''
  filters.stage = filters.source = 'all'
  filters.page = 1
  filters.ai = 'ready'
}
defineExpose({showReady})

async function load(resetScroll = false) {
  controller?.abort()
  controller = new AbortController()
  const {signal} = controller
  loading.value = true
  error.value = ''
  try {
    const next = await api.observations({...filters, q: filters.q.trim()}, signal)
    if (signal.aborted) return
    results.value = next
    if (filters.page > pages.value) {
      filters.page = pages.value
      return
    }
    if (resetScroll || !active.value) {
      pinned.value = undefined
      selected.value = next.items[0]?.id
      detail.value = false
      if (resetScroll) list.value?.scrollTo(0, 0)
    }
  } catch (cause) {
    if (!signal.aborted) error.value = explain(cause)
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

watch(() => [filters.stage, filters.ai, filters.source, filters.q, filters.domain], (now, old) => {
  filters.page = 1
  controller?.abort()
  window.clearTimeout(timer)
  timer = window.setTimeout(() => load(true), now[3] !== old[3] ? 220 : 0)
})
watch(() => filters.page, () => {
  window.clearTimeout(timer)
  void load(true)
})
watch(() => props.refresh, () => load(), { immediate: true })

function onSaved(updated: Observation) {
  if (pinned.value?.id === updated.id) backToList()
  const index = results.value.items.findIndex(item => item.id === updated.id)
  if (index >= 0) results.value.items[index] = updated
  window.clearTimeout(toastTimer)
  saved.value = '已保存 · ' + stages[updated.reviews.user?.stage || 'pending']
  toastTimer = window.setTimeout(() => { saved.value = '' }, 2800)
  emit('saved')
  void load()
}

async function refreshDraft(id: number, open = false, expected?: Evidence) {
  try {
    const latest = await api.observation(id)
    if (expected && !sameEvidence(expected,{...latest,observation:latest.id})) {
      error.value = '这份证据与本机原文版本不一致，未打开关联。请回到来源核对原文。'
      return
    }
    const index = results.value.items.findIndex(item => item.id === id)
    if (index >= 0) results.value.items[index] = latest
    if (open || pinned.value?.id === id) {
      pinned.value = index < 0 ? latest : undefined
      selected.value = id
      detail.value = true
    }
  } catch (cause) {
    errors.set(id, '未能读取新版，草稿仍保留。' + explain(cause))
    if (open) error.value = explain(cause)
  }
}

// Return to the specific evidence even when the current list has different filters.
watch([reviewTarget, loading], ([expected, busy]) => {
  if (!expected?.observation || busy) return
  reviewTarget.value = undefined
  void refreshDraft(expected.observation, true, expected)
}, {immediate:true, flush:'post'})

const classifying = ref(0)
const classError = ref('')
async function classify(item:Observation, target:string) {
  if (classifying.value || saving.has(item.id)) return
  classifying.value = item.id
  classError.value = ''
  try {
    const updated = await api.classify(item, target)
    if (pinned.value?.id === item.id) pinned.value = updated
    window.clearTimeout(toastTimer)
    saved.value = (target ? '已归入' : '已恢复自动分类 · ') + updated.domain
    toastTimer = window.setTimeout(() => { saved.value = '' }, 2800)
    emit('classified')
    await load()
  } catch (cause) {
    classError.value = explain(cause)
    if (pinned.value?.id === item.id) await refreshDraft(item.id)
    await load()
  } finally {
    classifying.value = 0
  }
}

function select(id: number) {
  pinned.value = undefined
  selected.value = id
  detail.value = true
  saved.value = ''
  void nextTick(() => {
    const row = list.value?.querySelector<HTMLElement>('[aria-current="true"]')
    if (list.value && row) {
      const {top,bottom}=row.getBoundingClientRect(), bounds=list.value.getBoundingClientRect()
      if (top<bounds.top) list.value.scrollTop += top - bounds.top
      else if (bottom>bounds.bottom) list.value.scrollTop += bottom - bounds.bottom
    }
    window.scrollTo(0,0)
  })
}

function backToList() {
  if (pinned.value) selected.value = results.value.items[0]?.id
  pinned.value = undefined
  detail.value = false
}

onUnmounted(() => {
  window.clearTimeout(toastTimer)
  controller?.abort()
  window.clearTimeout(timer)
})
</script>

<template>
  <div class="board" :class="{ detail }">
    <div class="toolbar">
      <div class="tabs" role="group" aria-label="我的审阅进度">
        <button v-for="(label, key) in tabs" :key="key" :aria-pressed="filters.stage === key"
                @click="filters.stage=key">{{label}}
          <small v-if="counts">{{counts[key === 'all' ? 'total' : key].toLocaleString()}}</small>
        </button>
      </div>
      <div class="filters">
        <label class="search">
          <Glyph name="search"/>
          <input v-model="filters.q" type="search" placeholder="搜索线索" aria-label="搜索线索" maxlength="200"/>
        </label>
        <select v-model="filters.source" aria-label="数据来源">
          <option value="all">全部来源</option>
          <option v-for="source in results.sources" :key="source" :value="source">{{source}}</option>
        </select>
        <select v-model="filters.ai" aria-label="初筛状态">
          <option value="all">全部初筛状态</option>
          <option v-for="(label, key) in aiLabels" :key="key" :value="key">{{label}}</option>
        </select>
      </div>
    </div>
    <div v-if="error" class="notice error" role="alert">{{error}}<button class="text-btn" @click="load()">重新加载</button></div>
    <div v-if="classError" class="notice error" role="alert">{{classError}}<button class="text-btn" @click="classError=''">关闭</button></div>
    <div v-if="hiddenDrafts.length" class="notice">
      另有 {{hiddenDrafts.length}} 份草稿不在当前列表
      <button class="text-btn" @click="refreshDraft(hiddenDrafts[0], true)">找回草稿</button>
    </div>
    <div v-if="active" class="panes">
      <section class="surface queue" aria-label="线索列表" :aria-busy="loading">
        <div class="between pager">
          <strong>{{loading ? '读取中…' : results.total.toLocaleString() + ' 条线索'}}</strong>
          <div>
            <button class="icon-button" aria-label="上一页" :disabled="loading || filters.page === 1" @click="filters.page--"><Glyph name="left"/></button>
            {{filters.page}} / {{pages}}
            <button class="icon-button" aria-label="下一页" :disabled="loading || filters.page >= pages" @click="filters.page++"><Glyph name="right"/></button>
          </div>
        </div>
        <div ref="list" class="list">
          <div v-for="item in results.items" :key="item.id" class="entry" :class="{current:item.id === selected}">
            <button class="observation" :aria-current="item.id === selected" @click="select(item.id)">
              <span class="between"><b>{{item.source}}</b><time>{{item.date}}</time></span>
              <span class="title">{{item.title}}</span>
              <span v-if="item.intro_zh && item.intro_zh!==item.title" class="intro" :title="item.intro_zh">
                <small v-if="item.intro_source && item.intro_source!=='待补充'">{{item.intro_source}} · </small>{{item.intro_zh}}
              </span>
            </button>
            <div class="meta">
              <span :class="['badge', item.reviews.user?.stage || 'pending']">
                {{ stages[item.reviews.user?.stage || 'pending'] }}
              </span>
              <span :title="item.kind">{{item.domain || item.kind}}</span>
              <span v-if="errors.has(item.id)" class="error">保存失败</span>
              <span v-else-if="drafts.has(item.id)" class="draft">{{saving.has(item.id) ? '保存中…' : '草稿'}}</span>
              <span v-else-if="item.ai_status === 'ready'" class="ok"><Glyph name="magic"/>已初筛</span>
              <span v-else-if="item.ai_status === 'failed'" class="error">初筛失败</span>
              <InlineTranslation :item="item" compact/>
            </div>
          </div>
        </div>
      </section>
      <div class="selected">
        <div class="detail-nav" :class="{pinned}">
          <button :class="['text-btn', {back: !pinned}]" @click="backToList"><Glyph name="left"/>返回列表</button>
          <template v-if="!pinned">
            <button class="text-btn" :disabled="position<1" @click="select(results.items[position-1].id)">上一条</button>
            <small>{{position+1}} / {{results.items.length}}</small>
            <button class="text-btn" :disabled="position>=results.items.length-1" @click="select(results.items[position+1].id)">下一条</button>
          </template>
        </div>
        <EvidencePanel :key="active.id" :item="active" :draft="drafts.get(active.id)" :error="errors.get(active.id)"
          :saving="saving.has(active.id)" :classifying="!!classifying" @classify="classify" @save="save" @draft="edit"/>
      </div>
    </div>
    <section v-else-if="!error" class="empty surface">
      <Glyph name="inbox"/>
      <h2>{{ loading ? '读取线索中…' : status?.counts.total === 0 ? '暂无数据，点击上方按钮采集新线索' : '没有符合条件的线索' }}</h2>
      <button v-if="!loading && status?.counts.total" class="text-btn" @click="reset">清除筛选</button>
    </section>
    <div v-if="saved" class="toast" role="status"><Glyph name="check"/>{{saved}}<button aria-label="关闭提示" class="icon-button" @click="saved=''"><Glyph name="close"/></button></div>
  </div>
</template>

<style scoped>
.toolbar,.tabs,.filters,.search,.pager > div,.meta,.meta .ok,.toast{display:flex;align-items:center}
.toolbar{justify-content:space-between;flex-wrap:wrap;gap:12px;margin:16px 0}
.tabs{gap:6px;flex-wrap:wrap}
.tabs button{border-radius:8px;padding:7px 10px;font-size:13px;color:#4d625c}
.tabs button:hover{background:#e4eeeb}
.tabs button[aria-pressed=true]{color:white;background:#164b40}
.tabs small{margin-left:5px;font-size:12px;color:inherit;opacity:.8}
.filters{min-width:0;gap:8px}
.search,select{height:36px;border:1px solid #d6dfdc;border-radius:8px;background:white;padding:0 10px;min-width:0;font-size:13px}
.search{gap:8px;color:var(--mute)}
.search:focus-within{outline:2px solid #56a895}
.search input{border:0;outline:none;width:154px;min-width:0;background:none;color:var(--ink)}
select{max-width:154px}
.panes{display:grid;grid-template-columns:minmax(300px,34%) minmax(0,1fr);gap:18px;align-items:start}
.queue{overflow:hidden;position:sticky;top:calc(var(--bar) + 14px);min-width:0}
.pager{padding:10px 12px 10px 18px}
.pager > div{color:var(--mute);font-size:12px;gap:6px}
.list{max-height:clamp(275px,100dvh - 296px,1100px);overflow-y:auto;overscroll-behavior:contain;border-top:1px solid var(--edge);scrollbar-width:thin;scrollbar-color:#ccdcd5 transparent}
.entry{position:relative;padding:14px 18px;border-bottom:1px solid var(--edge);overflow-wrap:anywhere}
.entry:last-child{border-bottom:0}
.entry:hover{background:#f6faf9}
.entry.current{background:#edf7f2;box-shadow:inset 3px 0 var(--green)}
.observation{display:grid;gap:7px;width:100%;text-align:left;margin-bottom:7px}
.observation::after{content:'';position:absolute;inset:0}
.observation:focus-visible{outline-offset:-3px}
.observation .between{font-size:12px;color:var(--green)}
time{color:var(--mute);white-space:nowrap}
.title{font-size:15px;line-height:1.42;font-weight:550;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.intro{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:13px;line-height:1.5;color:#536960}
.meta{gap:8px;flex-wrap:wrap;font-size:12px;color:var(--mute)}
.meta .ok,.meta .draft,.meta .error{margin-left:auto;gap:3px}
.meta .glyph{width:14px;height:14px}
.detail-nav{display:none;align-items:center;justify-content:flex-end;gap:12px;margin:0 0 12px}
.detail-nav.pinned{display:flex}
.detail-nav button:first-child{margin-right:auto}
.empty{padding:70px 16px;text-align:center;color:var(--mute)}
.empty h2{margin:10px 0 15px;font-size:15px}
.empty .glyph{width:30px;height:30px}
.toast{position:fixed;bottom:24px;right:24px;background:#143c34;color:white;box-shadow:0 6px 18px #143c3422;padding:8px 10px 8px 16px;gap:12px;border-radius:10px}
@media(min-width:741px) and (max-width:1240px){
  .list{max-height:clamp(270px,100dvh - 342px,1100px)}
}
@media(min-width:741px) and (max-width:920px){
  .panes{grid-template-columns:minmax(242px,36%) minmax(0,1fr);gap:12px}
  .entry,.pager{padding-inline:12px}
}
@media(max-width:740px){
  .panes{display:block}
  .queue{position:static}
  .list{max-height:max(380px,100dvh - 360px)}
  .filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));width:100%;gap:6px}
  .search{grid-column:1/-1}
  select{max-width:100%;width:100%;padding-inline:5px}
  .search input{flex:1}
  .toolbar{margin-top:12px;gap:8px}
  .tabs{gap:2px}
  .tabs button{padding:6px 8px}
  .detail .queue,.detail .toolbar,.board:not(.detail) .selected{display:none}
  .detail-nav{display:flex}
  .detail-nav button{min-height:34px}
  .toast{bottom:12px;right:12px}
}
@media(max-width:380px){
  .filters{grid-template-columns:repeat(2,minmax(0,1fr))}
  .search{padding-inline:6px;gap:4px}
  .search input{width:100%}
}
@media(max-width:580px){
  .tabs{display:grid;grid-template-columns:1fr 1.2fr .9fr 1.35fr 1.35fr;width:100%}
  .tabs button{font-size:12px;padding:5px 0}
  .tabs small{display:block;margin:2px 0 0;font-size:11px}
}
</style>
