<script setup lang="ts">
import { computed, nextTick, onActivated, onMounted, reactive, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import { api, ApiError, explain, localTime } from '../api'
import type { XianyuChange, XianyuFeed, XianyuListing, XianyuMetrics } from './xianyu'
import './engagement.css'

const manual = [
  {key:'chats', label:'私信'}, {key:'orders', label:'拍下'}, {key:'paid', label:'付款'},
  {key:'refunds', label:'退款'}, {key:'revenue', label:'实收（元）'},
] as const
type ManualKey = typeof manual[number]['key']
type Fill = Partial<Record<ManualKey, { raw: string; expected: number | null }>> & {note?: string}
const data = ref<XianyuFeed>()
const loading = ref(false)
const error = ref('')
const notice = ref('')
const adding = ref(false)
const formError = ref('')
const saving = ref('')
const fills = reactive<Record<number, Fill>>({})
const fillErrors = reactive<Record<number, string>>({})
const registration = ref<HTMLFormElement>()
const newDraft = () => ({ url: '', title: '', price: '', offer: '', day: new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10) })
const draft = reactive(newDraft())
const existing = computed(() => data.value?.items.find(item => item.url === draft.url.trim()))
const changingOffer = computed(() => existing.value && (existing.value.price !== Number(draft.price) || existing.value.offer !== draft.offer.trim()))
const funnel: { key: keyof XianyuMetrics; label: string }[] = [
  { key: 'views', label: '浏览' }, { key: 'wants', label: '想要' }, { key: 'chats', label: '私信' },
  { key: 'orders', label: '拍下' }, { key: 'paid', label: '付款' }, { key: 'revenue', label: '实收（元）' },
]
const second: { key: keyof XianyuMetrics; label: string }[] = [
  { key: 'likes', label: '超赞' }, { key: 'comments', label: '留言' }, { key: 'refunds', label: '退款' },
]

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    data.value = await api.xianyu()
  } catch (cause) {
    error.value = explain(cause)
  } finally {
    loading.value = false
  }
}
onMounted(load)
onActivated(() => { if (!saving.value) void load() })

async function editOffer(item: XianyuListing) {
  formError.value = ''
  Object.assign(draft, {url:item.url, title:item.title, price:String(item.price), day:item.day, offer:item.offer})
  adding.value = true
  await nextTick()
  registration.value?.scrollIntoView({block:'center'})
  registration.value?.querySelector<HTMLInputElement>('input[type=number]')?.focus()
}

function tell(message: string) {
  notice.value = message
  window.setTimeout(() => { if (notice.value === message) notice.value = '' }, 3200)
}
function value(metrics: XianyuMetrics, key: keyof XianyuMetrics) {
  return metrics[key] === undefined ? '—' : metrics[key]
}
function historyText(item: XianyuListing, metrics: XianyuMetrics) {
  return item.history.length && metrics
    ? [...funnel, ...second].filter(f => metrics[f.key] !== undefined).map(f => f.label + ' ' + metrics[f.key]).join(' · ')
    : ''
}
// Keep only local edits. A refresh or a save on another card updates untouched
// fields without changing the original value used to guard the edited fields.
function setFill(item: XianyuListing, key: ManualKey, raw: string) {
  const fill = fills[item.id] ??= {}
  delete fillErrors[item.id]
  if (raw === String(item.metrics[key] ?? '')) delete fill[key]
  else fill[key] = {raw, expected: fill[key] ? fill[key].expected : item.metrics[key] ?? null}
}
function setNote(id: number, note: string) {
  const fill = fills[id] ??= {}
  fill.note = note
}
function discard(id: number) {
  delete fills[id]
  delete fillErrors[id]
}
async function saveMetrics(item: XianyuListing) {
  if (saving.value || loading.value) return
  const fill = fills[item.id] || {}
  const expected: Record<string, number | null> = {}
  const payload: XianyuChange = { action: 'metrics', id: item.id, expected }
  for (const {key} of manual) {
    const edit = fill[key]
    if (!edit?.raw.trim()) continue
    const number = Number(edit.raw)
    if (!Number.isFinite(number) || number < 0) { fillErrors[item.id] = '回填数字需为非负数值。'; return }
    if (key !== 'revenue' && !Number.isInteger(number)) { fillErrors[item.id] = '私信、拍下、付款、退款需要填整数。'; return }
    payload[key] = number
    expected[key] = edit.expected
  }
  if (fill.note?.trim()) payload.note = fill.note.trim()
  if (!Object.keys(expected).length) {
    // A note alone may confirm one already-reported value.
    const confirmed = manual.find(({key}) => item.metrics[key] !== undefined && !fill[key])
    if (!payload.note || !confirmed) { fillErrors[item.id] = '请填写至少一项有变化的数字。'; return }
    payload[confirmed.key] = expected[confirmed.key] = item.metrics[confirmed.key]!
  }
  saving.value = 'metrics-' + item.id
  delete fillErrors[item.id]
  try {
    data.value = await api.updateXianyu(payload)
    discard(item.id)
    tell('已保存回填。')
  } catch (cause) {
    fillErrors[item.id] = explain(cause)
    if (cause instanceof ApiError && cause.status === 409) await load()
  } finally {
    saving.value = ''
  }
}
async function register() {
  if (saving.value || loading.value) return
  formError.value = ''
  const price = Number(draft.price)
  if (!draft.url.trim() || !draft.title.trim()) { formError.value = '请填宝贝链接和标题。'; return }
  if (!Number.isFinite(price) || price < 0) { formError.value = '价格需为非负数字。'; return }
  if (changingOffer.value && !window.confirm('修改价格或交付内容会结束这件宝贝正在进行的试价。确认更新登记？')) return
  const changed = changingOffer.value
  saving.value = 'register'
  try {
    data.value = await api.updateXianyu({
      action: 'register', url: draft.url.trim(), title: draft.title.trim(), price,
      offer: draft.offer.trim(), day: draft.day,
    })
    Object.assign(draft, newDraft())
    adding.value = false
    tell(changed ? '已更新登记。请在实验页开始新一轮试价。' : '已登记试价宝贝。让 DSH 读宝贝页后用 xianyu-check 写回公开数字。')
  } catch (cause) {
    formError.value = explain(cause)
  } finally {
    saving.value = ''
  }
}
async function remove(item: XianyuListing) {
  if (saving.value || loading.value) return
  if (!window.confirm(`删除试价登记？\n${item.title}\n将结束试价并删除本机登记及明细，保留实验结果。闲鱼上的宝贝不受影响。`)) return
  saving.value = 'delete-' + item.id
  try {
    data.value = await api.updateXianyu({ action: 'delete', id: item.id })
    discard(item.id)
    tell('已删除本机登记。')
  } catch (cause) {
    error.value = explain(cause)
  } finally {
    saving.value = ''
  }
}
</script>

<template>
  <div class="engagement xianyu-validation">
    <div class="eg-stack">
      <div class="between">
        <div>
          <h2>闲鱼试价验证</h2>
          <p class="eg-caption">用一个真实可交付的服务或试用挂在闲鱼上试价。公开数字（浏览 / 想要 / 超赞 / 留言）由 DSH 读宝贝页写回；私信、拍下、付款、退款、实收由你自己回填。</p>
        </div>
        <button class="btn primary" :disabled="!!saving" @click="adding = !adding">{{ adding ? '收起' : '＋ 登记试价宝贝' }}</button>
      </div>
      <form v-if="adding" ref="registration" class="eg-panel xy-form" @submit.prevent="register">
        <h3>{{ existing ? '修改试价登记' : '登记试价宝贝' }}</h3>
        <p v-if="changingOffer" class="eg-warn">修改价格或交付内容会结束当前轮次。更新后可在实验页开始下一轮试价。</p>
        <div class="xy-grid">
          <label>宝贝链接<input v-model="draft.url" placeholder="https://www.goofish.com/item?id=…" required></label>
          <label>标题<input v-model="draft.title" maxlength="300" placeholder="你上架的试价服务 / 试用" required></label>
          <label>价格（元）<input v-model="draft.price" type="number" min="0" step="0.01" placeholder="19.9" required></label>
          <label>上架日期<input v-model="draft.day" type="date"></label>
        </div>
        <label>试价说明 / 交付内容<input v-model="draft.offer" maxlength="500" placeholder="19.9 元能得到什么、多久交付、改几次"></label>
        <p v-if="formError" class="eg-err" role="alert">{{ formError }}</p>
        <div class="eg-flex"><button class="btn primary" :disabled="!!saving || loading" type="submit">{{ saving === 'register' ? '保存中…' : existing ? '更新登记' : '登记' }}</button></div>
      </form>
      <p v-if="error" class="eg-warn" role="alert">{{ error }} <button class="text-btn" :disabled="!!saving || loading" @click="load">重试</button></p>
      <p v-if="notice" class="eg-soft" role="status">{{ notice }}</p>
      <p v-if="loading && !data" class="eg-caption">正在读取闲鱼验证记录…</p>
      <template v-else-if="data">
        <div v-if="!data.items.length" class="eg-panel eg-body">
          <h3>还没有闲鱼试价登记</h3>
          <p>先在闲鱼上架一个真实可交付的试价宝贝，再点右上角登记。DSH 读宝贝页后运行 <code>radar.py xianyu-check --file …</code> 写回公开数字。</p>
        </div>
        <article v-for="item in data.items" :key="item.id" class="eg-panel xy-card">
          <div class="between">
            <div>
              <h3>{{ item.title }}</h3>
              <p class="eg-caption">¥{{ item.price }} · {{ item.day }} 上架 · 更新 {{ localTime(item.updated_at) }}</p>
            </div>
            <div class="eg-flex">
              <a class="btn" :href="item.url" target="_blank" rel="noopener noreferrer">打开闲鱼 <Glyph name="open"/></a>
              <a class="btn" :href="'#cn-experiments?listing=' + item.id">分轮试价</a>
              <button class="text-btn" :disabled="adding || !!saving" @click="editOffer(item)">修改登记</button>
              <button class="text-btn remove" :disabled="!!saving || loading" @click="remove(item)">删除</button>
            </div>
          </div>
          <p v-if="item.offer" class="eg-soft">{{ item.offer }}</p>
          <details v-if="item.price_history.length > 1" class="xy-history">
            <summary>价格与交付记录 · {{ item.price_history.length }} 条</summary>
            <div v-for="entry in item.price_history" :key="entry.id" class="log">
              <small>{{ localTime(entry.changed_at) }} · ¥{{ entry.price }} · {{ entry.title }}</small>
              <p v-if="entry.offer">{{ entry.offer }}</p>
            </div>
          </details>
          <div class="xy-funnel">
            <div v-for="step in funnel" :key="step.key" class="xy-step">
              <small>{{ step.label }}</small><b>{{ value(item.metrics, step.key) }}</b>
            </div>
          </div>
          <p class="eg-caption">{{ second.map(s => s.label + ' ' + value(item.metrics, s.key)).join(' · ') }} · 宝贝累计值，包含历次试价</p>
          <details class="xy-fill" :open="item.metrics.chats === undefined && item.metrics.orders === undefined">
            <summary>回填私信 / 成交</summary>
            <div class="xy-grid five">
              <label v-for="field in manual" :key="field.key">{{ field.label }}
                <input :value="fills[item.id]?.[field.key]?.raw ?? item.metrics[field.key] ?? ''"
                  :inputmode="field.key === 'revenue' ? 'decimal' : 'numeric'" :disabled="saving === 'metrics-' + item.id"
                  @input="setFill(item,field.key,($event.target as HTMLInputElement).value)">
              </label>
            </div>
            <label>回填备注<input :value="fills[item.id]?.note ?? ''" :disabled="saving === 'metrics-' + item.id"
              maxlength="500" placeholder="例如：10-12 有一人拍下后未付款" @input="setNote(item.id,($event.target as HTMLInputElement).value)"></label>
            <p v-if="fillErrors[item.id]" class="eg-err" role="alert">{{ fillErrors[item.id] }}</p>
            <div class="eg-flex">
              <button class="btn" :disabled="!!saving || loading" @click="saveMetrics(item)">{{ saving === 'metrics-' + item.id ? '保存中…' : '保存回填' }}</button>
              <button v-if="fills[item.id]" class="text-btn" :disabled="!!saving || loading" @click="discard(item.id)">放弃修改</button>
            </div>
          </details>
          <details v-if="item.history.length" class="xy-history">
            <summary>记录明细 · 共 {{ item.history_count }} 条<span v-if="item.history_count > item.history.length">，显示最近 {{ item.history.length }} 条</span></summary>
            <div v-for="check in item.history" :key="check.id" class="log">
              <small>{{ localTime(check.checked_at) }} · {{ check.source === 'dsh' ? 'DSH 公开快照' : '手动回填' }} · {{ historyText(item, check.metrics) }}</small>
              <p v-if="check.note">{{ check.note }}</p>
            </div>
          </details>
        </article>
      </template>
    </div>
  </div>
</template>

<style scoped>
.xy-form{display:grid;gap:12px}
.xy-form h3{font-size:16px}
.xy-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:10px 14px}
.xy-grid.five{grid-template-columns:repeat(auto-fit,minmax(min(110px,100%),1fr))}
.xy-form label,.xy-fill label{display:grid;gap:4px;font-size:13px;font-weight:600}
.xy-form input,.xy-fill input{width:100%}
.xy-card{display:grid;gap:12px;min-width:0}
.xy-card h3{font-size:17px;line-height:1.5}
.xy-card .between{flex-wrap:wrap}
.xy-card .remove{color:#a43f28}
.xy-funnel{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
.xy-step{background:var(--wash);border-radius:10px;padding:10px 12px;display:grid;gap:2px}
.xy-step small{font-size:12px;color:var(--mute)}
.xy-step b{font-size:22px;font-weight:600;line-height:1.2}
.xy-fill,.xy-history{border-top:1px solid var(--edge);padding-top:10px;display:grid;gap:10px}
.xy-fill summary,.xy-history summary{cursor:pointer;font-weight:600;font-size:13px;color:var(--green)}
.xy-history .log{border:0;padding:8px 0 0}
.xy-history .log p{font-size:12px;margin-top:3px}
.glyph{width:14px;height:14px}
@media (max-width:720px){ .xy-funnel{grid-template-columns:repeat(3,minmax(0,1fr))} }
</style>
