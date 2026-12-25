<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import CopyText from './CopyText.vue'
import { api, explain, localTime } from '../api'
import type { CnRead, CnReply, CnTracked, CnTracking } from './cnOutreach'
import './engagement.css'

const data = ref<CnTracking>()
const loading = ref(true)
const error = ref('')
const busy = ref<number | 'all' | 'item'>()
const filter = ref<'all' | 'unread' | '知乎' | '小红书'>('all')
const selected = ref(0)
const notice = ref('')
const statLabel: Record<string, string> = { ok: '已核查', partial: '只查到部分内容', unavailable: '暂时无法核实' }
const metricLabel: Record<string, string> = { likes: '赞', collects: '藏', comments: '评', views: '浏览', shares: '转', wants: '想要' }

let sequence = 0
async function load() {
  if (busy.value !== undefined) return
  const request = ++sequence
  loading.value = true
  error.value = ''
  try {
    const result = await api.cnTracking()
    if (request === sequence) data.value = result
  } catch (cause) {
    if (request === sequence) error.value = explain(cause)
  } finally {
    if (request === sequence) loading.value = false
  }
}
onActivated(() => {
  void load()
  window.addEventListener('focus', load)
})
onDeactivated(() => window.removeEventListener('focus', load))

const shown = computed(() => (data.value?.items || []).filter(item =>
  filter.value === 'all' ? true
    : filter.value === 'unread' ? item.unread > 0
      : item.platform === filter.value)
  .slice().sort((a, b) => Number(b.unread > 0) - Number(a.unread > 0) || b.id - a.id))
const current = computed<CnTracked | undefined>(() =>
  shown.value.find(item => item.id === selected.value) || shown.value[0])
const last = (item: CnTracked) => item.checks[0]
const timeOf = (value: string) => Number.isNaN(Date.parse(value)) ? (value || '—') : localTime(value)
const metricText = (metrics: Record<string, number>) => Object.entries(metricLabel)
  .filter(([key]) => metrics[key] !== undefined)
  .map(([key, label]) => label + ' ' + metrics[key]).join(' · ')

function choose(id: number) {
  selected.value = id
  notice.value = ''
  void nextTick(() => document.querySelector<HTMLElement>('.cn-track-detail')?.scrollIntoView({ block: 'nearest' }))
}
function tell(message: string) {
  notice.value = message
  window.setTimeout(() => { if (notice.value === message) notice.value = '' }, 2600)
}
async function apply(change: CnRead, message: string) {
  ++sequence
  loading.value = false
  error.value = ''
  if (!change.id && data.value) {
    // Only mark replies from this snapshot, even if another check just completed.
    change.through_id = data.value.items.reduce((id, item) => Math.max(id, item.replies[0]?.id || 0), 0)
  }
  try {
    data.value = await api.readCnReplies(change)
    tell(message)
    // The application header (status) and reply badge listen for the same focus refresh.
    window.dispatchEvent(new Event('focus'))
  } catch (cause) {
    error.value = explain(cause)
  }
}
async function readOne(reply: CnReply) {
  if (busy.value !== undefined) return
  busy.value = reply.id
  try { await apply({ action: 'read', id: reply.id }, '已标为已读') }
  finally { busy.value = undefined }
}
async function readItem(item: CnTracked) {
  if (busy.value !== undefined) return
  busy.value = 'item'
  try { await apply({ action: 'read', published_id: item.id }, '本讨论全部标为已读') }
  finally { busy.value = undefined }
}
async function readAll() {
  if (busy.value !== undefined) return
  busy.value = 'all'
  try { await apply({ action: 'read' }, '全部标为已读') }
  finally { busy.value = undefined }
}
</script>

<template>
  <div class="engagement cn-tracking">
    <div class="eg-stack">
      <div class="between">
        <div>
          <h2>{{ data?.unread ? data.unread + ' 条未读回复' : '暂无未读回复' }}
            <small>{{ shown.length }} 条内容 · 按未读优先</small></h2>
          <p class="eg-caption">DSH 打开你登记过的知乎 / 小红书页面，把新回复写回本机。这里只保存、提醒和起草追问；发布仍由你自己完成。</p>
        </div>
        <div class="eg-flex">
          <button class="text-btn" :disabled="loading || busy !== undefined" @click="load"><Glyph name="sync" :class="{spin:loading}"/>刷新</button>
          <button v-if="data?.unread" class="btn" :disabled="busy !== undefined" @click="readAll">全部标为已读</button>
        </div>
      </div>
      <div class="eg-flex" role="group" aria-label="筛选国内跟踪">
        <button v-for="name in (['all','unread','知乎','小红书'] as const)" :key="name"
          class="cn-chip" :aria-pressed="filter===name" @click="filter=name">
          {{ name === 'all' ? '全部' : name === 'unread' ? '有未读' : name }}
        </button>
      </div>
      <p v-if="error" class="eg-warn" role="alert">{{ error }} <button class="text-btn" @click="load">重试</button></p>
      <p v-if="loading && !data" class="eg-caption">正在读取国内跟踪记录…</p>
      <template v-else-if="data">
        <div v-if="notice" class="eg-soft" role="status">{{ notice }}</div>
        <div v-if="!data.items.length" class="eg-panel eg-body">
          <h3>还没有已登记的知乎 / 小红书内容</h3>
          <p>先在<a href="#cn-posts">国内获客 · 发帖</a>或<a href="#cn-replies">回帖</a>里发布并登记链接，之后 DSH 的回复核查会出现在这里。</p>
        </div>
        <div v-else-if="!current" class="eg-panel eg-body">
          <h3>这个筛选下没有内容</h3>
          <button class="text-btn" @click="filter='all'">查看全部</button>
        </div>
        <div v-else class="eg-split">
          <div class="surface eg-list" aria-label="国内跟踪内容">
            <button v-for="item in shown" :key="item.id" class="eg-ticket" :aria-pressed="item.id===current.id" @click="choose(item.id)">
              <span class="between">
                <small>{{ item.platform }} · {{ item.kind }} · {{ item.day }}</small>
                <b v-if="item.unread" class="reply-badge">{{ item.unread }}</b>
              </span>
              <strong>{{ item.title || item.topic }}</strong>
              <span class="between">
                <small>{{ item.replies.length }} 条回复</small>
                <small :class="{muted: !last(item)}">{{ last(item) ? statLabel[last(item).status] + ' · ' + localTime(last(item).checked_at) : '尚未核查' }}</small>
              </span>
            </button>
          </div>
          <article class="eg-panel cn-track-detail" :key="current.id">
            <div class="between">
              <div class="eg-flex">
                <span class="badge watch">{{ current.platform }} · {{ current.kind }}</span>
                <small>登记于 {{ current.day }}</small>
              </div>
              <a class="text-btn" :href="'#cn-experiments?published=' + current.id">关联实验</a>
              <a class="btn" :href="current.url" target="_blank" rel="noopener noreferrer">打开我的发布 <Glyph name="open"/></a>
            </div>
            <h2 class="eg-gap">{{ current.title || current.topic }}</h2>
            <p v-if="current.source_target" class="eg-caption">回复对象：<a class="text-btn" :href="current.source_target" target="_blank" rel="noopener noreferrer">打开原帖 <Glyph name="open"/></a></p>
            <div class="eg-soft last-check">
              <div>
                <b v-if="last(current)">{{ statLabel[last(current).status] }} · {{ localTime(last(current).checked_at) }}</b>
                <b v-else>还没有核查过</b>
                <p v-if="last(current)?.note">{{ last(current).note }}</p>
                <p v-else-if="!last(current)">让 DSH 读这篇帖子的评论区后，用 <code>radar.py cn-check --file …</code> 写回。</p>
                <p v-if="last(current) && metricText(last(current).metrics)" class="metrics">{{ metricText(last(current).metrics) }}</p>
                <p v-if="['partial','unavailable'].includes(last(current)?.status || '')">这次没有读完，历史回复仍保留；可稍后再核对。</p>
              </div>
              <div class="eg-flex" v-if="current.unread">
                <button class="btn" :disabled="busy !== undefined" @click="readItem(current)">本讨论全部标为已读</button>
              </div>
            </div>
            <div class="between eg-gap">
              <h3>回复记录</h3>
              <small class="eg-caption">{{ current.replies.length }} 条 · 未读 {{ current.unread }}</small>
            </div>
            <p v-if="!current.replies.length" class="eg-caption">还没有看到回复。DSH 下次核查会写进来。</p>
            <section v-for="reply in current.replies" :key="reply.id" class="event" :class="{unseen: reply.unread}">
              <div class="between">
                <div class="eg-flex">
                  <b v-if="reply.author">{{ reply.author }}</b>
                  <small v-if="reply.posted_at">{{ timeOf(reply.posted_at) }}</small>
                  <span v-if="reply.unread" class="badge fresh">未读</span>
                </div>
                <button v-if="reply.unread" class="text-btn" :disabled="busy !== undefined" @click="readOne(reply)">标为已读</button>
              </div>
              <p class="reply-text">{{ reply.text }}</p>
              <div class="eg-flex">
                <a v-if="reply.url" class="text-btn" :href="reply.url" target="_blank" rel="noopener noreferrer">查看这条回复 <Glyph name="open"/></a>
                <span v-if="!reply.url" class="eg-caption">首次发现 {{ localTime(reply.first_seen) }}</span>
              </div>
              <div v-if="reply.draft" class="draft-box">
                <div class="between"><small class="eg-caption">中文追问草稿 · 需核对</small><CopyText class="text-btn" :value="reply.draft">复制追问草稿</CopyText></div>
                <p class="eg-break">{{ reply.draft }}</p>
              </div>
            </section>
            <details v-if="current.checks.length" class="eg-row">
              <summary>核查记录 · {{ current.checks.length }} 次</summary>
              <div v-for="(check, index) in current.checks" :key="index" class="log">
                <small>{{ localTime(check.checked_at) }} · {{ statLabel[check.status] }}<template v-if="metricText(check.metrics)"> · {{ metricText(check.metrics) }}</template></small>
                <p v-if="check.note">{{ check.note }}</p>
              </div>
            </details>
          </article>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.cn-chip{font-size:13px;padding:5px 11px;border-radius:999px;border:1px solid var(--edge);background:#fff;color:var(--mute)}
.cn-chip[aria-pressed=true]{background:#e4f2ec;color:var(--green);border-color:#b9d9cd;font-weight:600}
.heading h2 small,.cn-track-detail h2 small{font-size:12px;font-weight:400;color:var(--mute);margin-left:10px}
.eg-list{top:calc(var(--bar,74px) + 16px)}
.cn-track-detail{display:grid;gap:8px;min-width:0}
.cn-track-detail h2{font-size:20px;line-height:1.45}
.last-check{font-size:13px;display:flex;gap:12px;align-items:flex-start;flex-wrap:wrap}
.last-check>div:first-child{flex:1 1 240px}
.last-check p{font-size:12px;margin-top:5px}
.last-check .metrics{margin-top:8px;color:var(--green);font-weight:600}
.cn-track-detail .badge.watch{background:#e4f2ec;color:var(--green)}
.event{padding:15px 0;border-top:1px solid var(--edge);font-size:13px;display:grid;gap:7px}
.event.unseen{background:linear-gradient(90deg,#eef8f4,transparent);padding-left:10px;margin-left:-10px;border-radius:8px}
.event .reply-text{font-size:14px;line-height:1.7;white-space:pre-wrap}
.draft-box{background:#edf6f2;border-radius:10px;padding:10px 13px;display:grid;gap:6px}
.draft-box p{font-size:14px;line-height:1.65}
.log{padding:8px 0;border-top:1px solid var(--edge)}
.log p{font-size:12px;margin-top:4px}
.eg-row{margin-top:10px}
.muted{opacity:.7}
.glyph{width:14px;height:14px}
</style>
