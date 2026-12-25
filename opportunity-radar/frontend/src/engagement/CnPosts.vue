<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, ref, watch } from 'vue'
import type { CnPublished } from './cnOutreach'
import Glyph from '../components/Glyph.vue'
import CopyText from './CopyText.vue'
import { autosave, revealTicket } from './shared'
import { domain } from '../domains'
import { api, explain } from '../api'
import {
  cnFormats, cnIssues, cnKind, cnPublishUrl, cnTopics, splitTags, validCnBook,
  type CnBook, type CnDraft, type CnFormat, type CnPlatform, type CnTopic,
} from './cnContent'
import './engagement.css'

const { records: book, warning, locked } = autosave<CnBook>(
  'radar.cn.posts.v1', { selected: '', drafts: [] }, validCnBook)
const filter = ref<'all' | CnPlatform>('all')
const list = ref<HTMLElement>()
const heading = ref<HTMLTextAreaElement>()
const confirming = ref(false)
const preview = ref(false)
const notice = ref('')
const regError = ref('')
const regUrl = ref('')
const today = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10)
const regDay = ref(today())
const published = ref<CnPublished[]>()
const syncError = ref('')
let sequence = 0
const registering = ref(false)
let noticeTimer: number | undefined

const seed = (id: string) => cnTopics.find(t => t.id === id)
const entries = computed(() => [
  ...book.value.drafts.filter(x => !seed(x.id)),
  ...cnTopics.filter(t => domain.value === 'all' || t.domain === domain.value).map(t =>
    book.value.drafts.find(d => d.id === t.id) || t),
].filter(x => (filter.value === 'all' || x.platform === filter.value)
  && (domain.value === 'all' || x.domain === domain.value)))
const current = computed<CnDraft | undefined>(() =>
  entries.value.find(d => d.id === book.value.selected) || entries.value[0])
const topic = computed<CnTopic | undefined>(() => current.value && seed(current.value.id))
const modified = (id: string) => book.value.drafts.some(d => d.id === id)
const issues = computed(() => current.value ? cnIssues(current.value) : [])
const ready = computed(() => !!current.value && issues.value.length === 0)
function registration(draft: CnDraft) {
  return draft.published && published.value?.find(row => row.url === draft.published
    && (!draft.publishedId || row.id === draft.publishedId))
}
const linked = computed(() => current.value && registration(current.value))
const readonly = computed(() => locked || registering.value || !!linked.value
  || (!!current.value?.published && !published.value))

async function loadPublished() {
  if (registering.value) return
  const request = ++sequence
  try {
    const feed = await api.cnOutreach()
    if (request !== sequence) return
    published.value = feed.published
    syncError.value = ''
  } catch (cause) {
    if (request === sequence) syncError.value = explain(cause)
  }
}
onActivated(() => {
  void loadPublished()
  window.addEventListener('focus', loadPublished)
})
onDeactivated(() => window.removeEventListener('focus', loadPublished))
const link = computed(() => current.value ? cnPublishUrl(current.value) : '')
const titleLimit = computed(() => current.value?.platform === '小红书' ? 20 : 100)
const bodyLimit = computed(() => current.value?.platform === '小红书' ? 1000 : 10000)
const tagsText = computed(() => current.value?.tags.join(' ') || '')

watch([() => current.value?.id, () => current.value?.platform, () => current.value?.format], () => {
  regUrl.value = ''
  regDay.value = today()
  confirming.value = false
  preview.value = false
  regError.value = ''
  notice.value = ''
})
revealTicket(list, current, '[aria-pressed=true]')

function select(id: string) {
  if (locked || registering.value) return
  book.value.selected = id
}
function edit(draft: CnDraft, patch: Partial<CnDraft>) {
  if (readonly.value || draft.id !== current.value?.id) return
  const index = book.value.drafts.findIndex(d => d.id === draft.id)
  const updated = { ...draft, published: undefined, publishedId: undefined, ...patch }
  if (index < 0) book.value.drafts.unshift(updated)
  else book.value.drafts[index] = updated
  book.value.selected = draft.id
  confirming.value = false
}
async function create() {
  if (locked || registering.value) return
  const platform: CnPlatform = filter.value === '小红书' ? '小红书' : '知乎'
  const draft: CnDraft = {
    id: 'cn-' + Date.now(), platform, format: platform === '知乎' ? '文章' : '笔记',
    domain: domain.value === 'all' ? '未分类' : domain.value,
    title: '', body: '', tags: [], cover: '', question: '',
  }
  book.value = { selected: draft.id, drafts: [draft, ...book.value.drafts] }
  await nextTick()
  heading.value?.focus()
}
function discard(draft: CnDraft) {
  if (readonly.value) return
  book.value.drafts = book.value.drafts.filter(d => d.id !== draft.id)
  confirming.value = false
}
function switchPlatform(value: CnPlatform) {
  const draft = current.value
  if (!draft || readonly.value || draft.platform === value) return
  edit(draft, { platform: value, format: cnFormats[value][0] as CnFormat })
}
function switchFormat(value: CnFormat) {
  const draft = current.value
  if (!draft || readonly.value || !cnFormats[draft.platform].includes(value)) return
  edit(draft, { format: value })
}
function setTags(value: string) {
  const draft = current.value
  if (draft) edit(draft, { tags: splitTags(value) })
}
function flash(message: string) {
  notice.value = message
  window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => { notice.value = '' }, 4000)
}
async function register() {
  const draft = current.value
  if (!draft || readonly.value || !ready.value || !published.value || warning.value) return
  const url = regUrl.value.trim()
  if (!url) { regError.value = '请填写发布后的永久链接。'; return }
  if (!/^https:\/\//.test(url)) { regError.value = '发布链接需要是 HTTPS 地址。'; return }
  if (published.value.some(row => row.url === url)) {
    regError.value = '这个链接已经登记，请到回帖页核对原记录。'
    return
  }
  registering.value = true
  ++sequence
  regError.value = ''
  try {
    const feed = await api.updateCnOutreach({
      action: 'register', create_only: true, platform: draft.platform, kind: cnKind(draft),
      url, title: draft.title.trim(), topic: topic.value?.label || draft.title.trim(),
      day: regDay.value,
    })
    published.value = feed.published
    const row = feed.published.find(item => item.url === url)
    if (!row) throw Error('未找到刚登记的发布链接，请刷新后核对。')
    // The global domain selector may change the visible draft while awaiting the API.
    const drafts = book.value.drafts
    const index = drafts.findIndex(d => d.id === draft.id)
    const saved = { ...(drafts[index] || draft), published: row.url, publishedId: row.id }
    if (index < 0) drafts.unshift(saved)
    else drafts[index] = saved
    if (current.value?.id === draft.id) {
      regUrl.value = ''
      flash('已登记。下一步到「讨论跟进」的国内跟踪里检查回复。')
    }
  } catch (cause) {
    if (current.value?.id === draft.id) regError.value = explain(cause)
    else syncError.value = explain(cause)
  } finally {
    registering.value = false
  }
}
</script>

<template>
  <div class="engagement cn-posts">
    <div class="eg-stack">
      <div class="between">
        <div>
          <h2>知乎 / 小红书 · 发帖草稿</h2>
          <p class="eg-caption">素材驱动、可编辑、按平台校验。分别复制标题和正文，用自己的账号发布；回来登记链接和日期。复制不等于发布。</p>
        </div>
        <button class="btn primary" :disabled="locked || registering" @click="create">＋ 新建草稿</button>
      </div>
      <p v-if="warning" class="eg-warn" role="alert">{{ warning }}</p>
      <p v-if="syncError" class="eg-warn" role="alert">{{ syncError }}
        <button class="text-btn" @click="loadPublished">刷新登记</button>
      </p>
      <div class="eg-flex cn-filters" role="group" aria-label="按平台筛选">
        <button v-for="name in (['all','知乎','小红书'] as const)" :key="name"
          class="cn-chip" :aria-pressed="filter===name" :disabled="registering" @click="filter=name">
          {{ name === 'all' ? '全部平台' : name }}
        </button>
      </div>
      <div v-if="current" class="eg-split">
        <div ref="list" class="surface eg-list post-list" aria-label="国内发帖选题与草稿">
          <button v-for="d in entries" :key="d.id" class="eg-ticket" :aria-pressed="d.id===current.id"
            :disabled="locked || registering" @click="select(d.id)">
            <span class="between">
              <span class="format">{{ d.platform }} · {{ d.format }}</span>
              <small :class="{posted:registration(d)}">{{ registration(d) ? '已登记' : modified(d.id) ? '草稿' : '推荐选题' }}</small>
            </span>
            <strong>{{ (modified(d.id) && d.title) || seed(d.id)?.label || '未命名草稿' }}</strong>
            <small>{{ d.domain }} · {{ seed(d.id) ? '素材选题' : '自由撰写' }}</small>
          </button>
          <p v-if="!entries.length" class="eg-caption cn-empty">这个筛选下还没有草稿。</p>
        </div>
        <article class="eg-panel compose">
          <div class="between">
            <h3>{{ topic?.label || '自由撰写' }}</h3>
            <a v-if="topic?.source" class="text-btn" :href="topic.source" target="_blank" rel="noopener noreferrer">查看素材 <Glyph name="open"/></a>
          </div>
          <p v-if="topic" class="eg-caption basis">{{ topic.basis }}</p>
          <div class="cn-row">
            <label>平台
              <select :value="current.platform" :disabled="readonly" @change="switchPlatform(($event.target as HTMLSelectElement).value as CnPlatform)">
                <option value="知乎">知乎</option>
                <option value="小红书">小红书</option>
              </select>
            </label>
            <label>类型
              <select :value="current.format" :disabled="readonly" @change="switchFormat(($event.target as HTMLSelectElement).value as CnFormat)">
                <option v-for="name of cnFormats[current.platform]" :key="name">{{ name }}</option>
              </select>
            </label>
            <span class="eg-caption">{{ current.domain }}</span>
          </div>
          <div v-if="current.format === '回答'" class="cn-question">
            <label for="cn-question">知乎问题链接</label>
            <input id="cn-question" :value="current.question" :disabled="readonly" placeholder="https://www.zhihu.com/question/…"
              @input="edit(current,{question:($event.target as HTMLInputElement).value})">
            <small class="eg-caption">回答需要先选定一个问题；发布时打开这个链接，再点「写回答」。</small>
          </div>
          <div class="writing" :key="current.id">
            <div class="between">
              <label for="cn-post-title">{{ current.format === '回答' ? '问题标题' : '标题' }}</label>
              <div class="eg-flex">
                <small class="eg-caption">{{ [...current.title].length }}/{{ titleLimit }}</small>
                <CopyText class="text-btn" :value="current.title">复制标题</CopyText>
              </div>
            </div>
            <textarea id="cn-post-title" ref="heading" v-if="!preview && !linked" class="title" rows="2" :disabled="readonly"
              :placeholder="current.platform === '小红书' ? '用一个具体的痛点或发现作标题（20 字内）' : '一个具体的问题或判断'"
              :value="current.title" @input="edit(current,{title:($event.target as HTMLTextAreaElement).value.replace(/[\r\n]+/g,' ')})"></textarea>
            <h2 v-else>{{ current.title }}</h2>
            <div class="between">
              <label for="cn-post-body">正文</label>
              <div class="eg-flex">
                <small class="eg-caption">{{ [...current.body].length }}/{{ bodyLimit }}</small>
                <CopyText class="text-btn" :value="current.body">复制正文</CopyText>
              </div>
            </div>
            <textarea id="cn-post-body" v-if="!preview && !linked" rows="14" :disabled="readonly"
              placeholder="把依据、做法和边界讲清楚，最后留一个能用真实经历回答的问题。"
              :value="current.body" @input="edit(current,{body:($event.target as HTMLTextAreaElement).value})"></textarea>
            <p v-else class="eg-break body-preview">{{ current.body }}</p>
            <template v-if="current.platform === '小红书'">
              <div class="between">
                <label for="cn-tags">话题标签</label>
                <CopyText class="text-btn" :value="current.tags.map(t => '#'+t).join(' ')">复制标签</CopyText>
              </div>
              <input id="cn-tags" :value="tagsText" :disabled="readonly" placeholder="用空格或逗号分隔，例如 AI视频 视频剪辑"
                @input="setTags(($event.target as HTMLInputElement).value)">
              <p v-if="current.tags.length" class="cn-tags" aria-label="话题标签预览">
                <span v-for="tag in current.tags" :key="tag">#{{ tag }}</span>
              </p>
              <label for="cn-cover">封面文字（可选）</label>
              <input id="cn-cover" :value="current.cover" :disabled="readonly" placeholder="第一张图的封面标题"
                @input="edit(current,{cover:($event.target as HTMLInputElement).value})">
            </template>
            <div class="between status">
              <small v-if="linked">已登记 · 此处保留发布时的本机草稿</small>
              <small v-else-if="!warning" role="status">{{ notice || (modified(current.id) ? '草稿已保存在当前浏览器' : '编辑后自动保存到当前浏览器') }}</small>
              <div v-if="!linked" class="eg-flex">
                <button v-if="modified(current.id) && !confirming" class="text-btn" :disabled="readonly" @click="confirming=true">{{ topic ? '恢复原稿' : '删除草稿' }}</button>
                <template v-if="confirming">
                  <button class="text-btn remove" :disabled="readonly" @click="discard(current)">{{ topic ? '确认放弃修改' : '确认删除' }}</button>
                  <button class="text-btn" @click="confirming=false">取消</button>
                </template>
                <button class="text-btn" @click="preview=!preview">{{ preview ? '继续编辑' : '预览' }}</button>
              </div>
            </div>
          </div>
          <ul v-if="issues.length" class="eg-err cn-issues" role="alert">
            <li v-for="issue in issues" :key="issue">{{ issue }}</li>
          </ul>
          <div class="between launch">
            <small v-if="linked">已登记。原发布链接见右侧；后续回复在「讨论跟进」里跟踪。</small>
            <small v-else>发帖前核对事实和平台规则。打开{{ current.platform }}不会传送草稿，也不会自动发帖。</small>
            <a v-if="linked" class="btn" :href="linked.url" target="_blank" rel="noopener noreferrer">打开已发布 <Glyph name="open"/></a>
            <a v-else-if="ready" class="btn primary" :href="link" target="_blank" rel="noopener noreferrer">去{{ current.platform }}发布 <Glyph name="open"/></a>
            <button v-else class="btn primary" disabled>去{{ current.platform }}发布 <Glyph name="open"/></button>
          </div>
          <div v-if="!linked" class="cn-register">
            <h4>发布后登记</h4>
            <p v-if="current.published && published" class="eg-caption">原登记已删除，草稿已保留，可编辑或重新登记。</p>
            <p v-else class="eg-caption">发布完把永久链接和日期登记在这里，登记后才会进入后续跟踪。</p>
            <div class="cn-register-row">
              <label>发布后的链接
                <input :value="regUrl" :disabled="readonly" placeholder="https://…" @input="regUrl=($event.target as HTMLInputElement).value; regError=''">
              </label>
              <label>发布日期
                <input type="date" :value="regDay" :disabled="readonly" @input="regDay=($event.target as HTMLInputElement).value">
              </label>
              <button class="btn" :disabled="readonly || !ready || !published || !!warning" @click="register">
                {{ registering ? '登记中…' : '登记已发布' }}
              </button>
            </div>
            <p v-if="regError" class="eg-err" role="alert">{{ regError }}</p>
          </div>
        </article>
      </div>
      <section v-else class="eg-panel eg-body">
        <h3>还没有发帖草稿</h3>
        <p>可以从近期讨论或素材里选一个题目，写下你的经验。</p>
        <a class="text-btn" href="#brief">查看今日精选 →</a>
      </section>
    </div>
  </div>
</template>

<style scoped>
.cn-filters{gap:6px}
.cn-chip{font-size:13px;padding:5px 11px;border-radius:999px;border:1px solid var(--edge);background:#fff;color:var(--mute)}
.cn-chip[aria-pressed=true]{background:#e4f2ec;color:var(--green);border-color:#b9d9cd;font-weight:600}
.post-list{top:calc(var(--bar,74px) + 55px)}
.post-list strong{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden}
.format,.posted{font-size:12px;font-weight:600;color:var(--green)}
.format{padding:2px 7px;background:#e4f2ec;border-radius:5px}
.cn-empty{padding:16px}
.compose{container:editor/inline-size;display:grid;grid-template-columns:minmax(0,1fr);gap:16px}
.compose h3{font-size:16px}
.compose .basis{margin-top:-10px}
.compose label{font-size:13px;font-weight:600}
.cn-row{display:flex;align-items:center;gap:10px 18px;flex-wrap:wrap}
.cn-row label{display:flex;align-items:center;gap:8px}
.cn-question{display:grid;gap:6px;max-width:640px}
.writing{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
.writing textarea{font-size:14px;line-height:1.6;padding:10px 12px;field-sizing:content;min-height:180px;max-height:460px}
.writing .title{font-weight:550;min-height:46px;margin-bottom:6px}
.writing .remove{color:#a43f28}
.body-preview{font-size:14px;line-height:1.7}
.cn-tags{display:flex;flex-wrap:wrap;gap:6px}
.cn-tags span{font-size:12px;background:#eef6f3;color:var(--green);border-radius:999px;padding:3px 9px}
.launch{background:var(--wash);border-radius:10px;padding:12px 14px}
.launch small{flex:1 1 220px}
.launch .btn{font-size:13px}
.compose .glyph{width:15px;height:15px}
.cn-issues{margin:0;padding-left:18px}
.cn-register{border-top:1px solid var(--edge);padding-top:14px;display:grid;gap:8px}
.cn-register h4{margin:0;font-size:14px}
.cn-register-row{display:flex;align-items:flex-end;gap:10px 12px;flex-wrap:wrap}
.cn-register-row label{display:grid;gap:4px;flex:1 1 240px}
.cn-register-row input{width:100%}
.cn-register-row .btn{flex:none}
@container editor (max-width:520px){
  .launch .btn{width:100%}
  .writing textarea{font-size:15px}
  .cn-register-row .btn{width:100%}
}
</style>
