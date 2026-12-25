<script setup lang="ts">
import { computed, onActivated, reactive, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import CopyText from './CopyText.vue'
import { api, explain, localTime } from '../api'
import type { CnFeed, CnKind, CnPlatform, CnPublished, CnTarget } from './cnOutreach'
import './engagement.css'

const feed = ref<CnFeed>()
const loading = ref(true)
const error = ref('')
const filter = ref<'all' | CnPlatform>('all')
const replyUrl = reactive<Record<string, string>>({})
const replyDay = reactive<Record<string, string>>({})
const replyKind = reactive<Record<string, CnKind>>({})
const status = reactive<Record<string, string>>({})
const saving = ref('')
let sequence = 0
const today = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10)

async function load() {
  if (saving.value) return
  const request = ++sequence
  loading.value = true
  error.value = ''
  try {
    const result = await api.cnOutreach()
    if (request !== sequence) return
    feed.value = result
    for (const target of feed.value.targets) {
      if (!replyDay[target.target]) replyDay[target.target] = today
      if (!replyKind[target.target]) replyKind[target.target] = '评论'
    }
  } catch (cause) {
    if (request === sequence) error.value = explain(cause)
  } finally {
    if (request === sequence) loading.value = false
  }
}
onActivated(load)

const targets = computed(() => (feed.value?.targets || [])
  .filter(t => filter.value === 'all' || t.platform === filter.value))
const open = computed(() => targets.value.filter(t => !t.replied))
const replied = computed(() => targets.value.filter(t => t.replied))
const published = computed(() => feed.value?.published || [])
const replies = computed(() => published.value.filter(p => p.kind === '评论'))
const posts = computed(() => published.value.filter(p => p.kind !== '评论'))

function setStatus(target: CnTarget, value: string) {
  status[target.target] = value
}
async function submit(target: CnTarget) {
  if (saving.value || loading.value) return
  const url = (replyUrl[target.target] || '').trim()
  if (!url) {
    setStatus(target, '请填写你发布后的永久链接。')
    return
  }
  if (!/^https:\/\//.test(url)) {
    setStatus(target, '链接需要是 HTTPS 地址。')
    return
  }
  if (published.value.some(row => row.url === url)) {
    setStatus(target, '此链接已登记，请核对原记录。')
    return
  }
  saving.value = target.target
  setStatus(target, '')
  try {
    feed.value = await api.updateCnOutreach({
      action: 'register', create_only: true, platform: target.platform, kind: replyKind[target.target] || '评论',
      url, title: target.topic, topic: target.topic, source_target: target.target,
      day: replyDay[target.target] || today,
    })
    replyUrl[target.target] = ''
    setStatus(target, '已登记，接下来到「讨论跟进」里核对回复。')
  } catch (cause) {
    setStatus(target, explain(cause))
  } finally {
    saving.value = ''
  }
}
async function remove(post: CnPublished) {
  if (saving.value || loading.value) return
  if (!window.confirm(`删除这条已登记记录？\n${post.title}\n本机将停止跟踪，删除核查记录、回复和追问草稿。进行中的实验需先解除关联。平台内容和已结束实验的结果会保留。`)) return
  saving.value = 'delete'
  error.value = ''
  try {
    feed.value = await api.updateCnOutreach({ action: 'delete', id: post.id })
    window.dispatchEvent(new Event('focus'))
  } catch (cause) {
    error.value = explain(cause)
  } finally {
    saving.value = ''
  }
}
</script>

<template>
  <div class="engagement cn-replies">
    <div class="eg-stack">
      <div class="between">
        <div>
          <h2>知乎 / 小红书 · 回帖</h2>
          <p class="eg-caption">DSH 读过原文后，给出针对这条讨论的中文回帖草稿。先打开原文核对上下文，再自己发布并登记你发出的那条回复。草稿里不留外链、微信或二维码。</p>
        </div>
        <div class="eg-flex">
          <button v-for="name in (['all','知乎','小红书'] as const)" :key="name"
            class="cn-chip" :aria-pressed="filter===name" @click="filter=name">
            {{ name === 'all' ? '全部平台' : name }}
          </button>
          <button class="text-btn" :disabled="loading || !!saving" @click="load">刷新</button>
        </div>
      </div>
      <p v-if="error" class="eg-warn" role="alert">{{ error }} <button class="text-btn" @click="load">重试</button></p>
      <p v-if="loading && !feed" class="eg-caption">正在读取回帖目标…</p>
      <template v-else-if="feed">
        <section class="eg-panel">
          <div class="between"><h2>待回帖</h2><small class="eg-caption">{{ open.length }} 条待处理 · {{ replied.length }} 条已登记</small></div>
          <p v-if="!open.length" class="eg-caption cn-empty">
            没有待回帖的目标。让 DSH 读完一条讨论后，用 <code>radar.py cn-targets --file …</code> 导入目标、原话和中文草稿。
          </p>
          <article v-for="t in open" :key="t.target" class="cn-target">
            <div class="between">
              <h3>{{ t.topic }}</h3>
              <small class="eg-caption">{{ t.platform }} · {{ localTime(t.checked_at) }} 核对</small>
            </div>
            <p class="eg-caption">对方原话 / 上下文</p>
            <blockquote class="eg-soft eg-break">{{ t.context }}</blockquote>
            <div class="between">
              <p class="eg-caption">中文回帖草稿 · 需核对</p>
              <CopyText class="text-btn" :value="t.draft">复制回帖草稿</CopyText>
            </div>
            <p class="eg-break draft">{{ t.draft }}</p>
            <div class="eg-flex">
              <a class="btn primary" :href="t.target" target="_blank" rel="noopener noreferrer">打开原文 <Glyph name="open"/></a>
              <a v-if="t.post && t.post !== t.target" class="btn" :href="t.post" target="_blank" rel="noopener noreferrer">打开原帖 <Glyph name="open"/></a>
            </div>
            <div class="cn-register-row">
              <label v-if="t.platform === '知乎'">我发出的类型
                <select :disabled="saving === t.target" :value="replyKind[t.target]" @change="replyKind[t.target]=($event.target as HTMLSelectElement).value as CnKind">
                  <option value="评论">评论</option>
                  <option value="回答">回答</option>
                </select>
              </label>
              <label>发布后的链接
                <input :disabled="saving === t.target" :value="replyUrl[t.target] || ''" placeholder="https://…"
                  @input="replyUrl[t.target]=($event.target as HTMLInputElement).value; setStatus(t,'')">
              </label>
              <label>发布日期
                <input type="date" :disabled="saving === t.target" :value="replyDay[t.target] || today" @input="replyDay[t.target]=($event.target as HTMLInputElement).value">
              </label>
              <button class="btn" :disabled="loading || !!saving" @click="submit(t)">
                {{ saving === t.target ? '登记中…' : '登记我的回复' }}
              </button>
            </div>
            <p v-if="status[t.target]" class="eg-err" role="alert">{{ status[t.target] }}</p>
          </article>
        </section>
        <section v-if="replied.length" class="eg-panel">
          <h2>已登记的回帖目标</h2>
          <ul class="cn-published">
            <li v-for="t in replied" :key="t.target">
              <span class="eg-kicker">{{ t.platform }}</span>
              <span>{{ t.topic }}</span>
              <a class="text-btn" :href="t.target" target="_blank" rel="noopener noreferrer">原文 <Glyph name="open"/></a>
            </li>
          </ul>
        </section>
        <section class="eg-panel">
          <div class="between"><h2>我的发帖与回复 · 已登记</h2><small class="eg-caption">{{ posts.length }} 条发帖 · {{ replies.length }} 条回复</small></div>
          <p v-if="!published.length" class="eg-caption cn-empty">还没有登记。先在「发帖」或上面的回帖里发布并登记链接。</p>
          <ul v-else class="cn-published">
            <li v-for="p in published" :key="p.id">
              <span class="eg-kicker">{{ p.platform }} · {{ p.kind }} · {{ p.day }}</span>
              <span>{{ p.title || p.topic }}</span>
              <a class="text-btn" :href="p.url" target="_blank" rel="noopener noreferrer">打开 <Glyph name="open"/></a>
              <a class="text-btn" :href="'#cn-experiments?published=' + p.id">关联实验</a>
              <button class="text-btn remove" :disabled="loading || !!saving" @click="remove(p)">删除</button>
            </li>
          </ul>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped>
.cn-chip{font-size:13px;padding:5px 11px;border-radius:999px;border:1px solid var(--edge);background:#fff;color:var(--mute)}
.cn-chip[aria-pressed=true]{background:#e4f2ec;color:var(--green);border-color:#b9d9cd;font-weight:600}
.cn-empty{padding:6px 0 2px}
.cn-target{display:grid;gap:10px;border-top:1px solid var(--edge);padding:16px 0}
.cn-target:first-of-type{margin-top:10px}
.cn-target h3{font-size:16px}
.cn-target blockquote{margin:0;padding:12px 14px}
.cn-target .draft{font-size:15px;line-height:1.75;background:white;border-left:3px solid #9fcdbb;padding:2px 0 2px 12px}
.cn-register-row{display:flex;align-items:flex-end;gap:10px 12px;flex-wrap:wrap;border-top:1px dashed var(--edge);padding-top:12px}
.cn-register-row label{display:grid;gap:4px;flex:1 1 220px;font-size:13px;font-weight:600}
.cn-register-row input,.cn-register-row select{width:100%}
.cn-register-row .btn{flex:none}
.cn-published{list-style:none;padding:0;margin:12px 0 0;display:grid;gap:0}
.cn-published li{display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap;padding:10px 0;border-top:1px solid var(--edge)}
.cn-published .eg-kicker{flex:none}
.cn-published span:not(.eg-kicker){flex:1 1 220px}
.cn-published .remove{color:#a43f28}
.cn-target .glyph,.cn-published .glyph{width:14px;height:14px}
@media (max-width:640px){
  .cn-register-row .btn{width:100%}
}
</style>
