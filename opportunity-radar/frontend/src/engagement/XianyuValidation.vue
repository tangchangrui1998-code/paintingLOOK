<script setup lang="ts">
import { onActivated, onMounted, reactive, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import { api, explain, localTime } from '../api'
import type { XianyuFeed, XianyuListing, XianyuMetrics } from './xianyu'
import './engagement.css'

type Fill = { chats: string; orders: string; paid: string; refunds: string; revenue: string; note: string }
const data = ref<XianyuFeed>()
const loading = ref(true)
const error = ref('')
const notice = ref('')
const adding = ref(false)
const formError = ref('')
const saving = ref('')
const fills = reactive<Record<number, Fill>>({})
const today = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10)
const draft = reactive({ url: '', title: '', price: '', offer: '', day: today })
const funnel: { key: keyof XianyuMetrics; label: string }[] = [
  { key: 'views', label: '浏览' }, { key: 'wants', label: '想要' }, { key: 'chats', label: '私信' },
  { key: 'orders', label: '拍下' }, { key: 'paid', label: '付款' }, { key: 'revenue', label: '实收（元）' },
]
const second: { key: keyof XianyuMetrics; label: string }[] = [
  { key: 'likes', label: '超赞' }, { key: 'comments', label: '留言' }, { key: 'refunds', label: '退款' },
]

function fillFrom(item: XianyuListing): Fill {
  const m = item.metrics
  const str = (v: number | undefined) => v === undefined ? '' : String(v)
  return { chats: str(m.chats), orders: str(m.orders), paid: str(m.paid),
    refunds: str(m.refunds), revenue: str(m.revenue), note: '' }
}
function resetFills(items: XianyuListing[]) {
  for (const key of Object.keys(fills)) delete fills[Number(key)]
  for (const item of items) fills[item.id] = fillFrom(item)
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await api.xianyu()
    resetFills(data.value.items)
  } catch (cause) {
    error.value = explain(cause)
  } finally {
    loading.value = false
  }
}
onMounted(load)
onActivated(load)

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
function setFill(item: XianyuListing, key: keyof Fill, raw: string) {
  if (!fills[item.id]) fills[item.id] = fillFrom(item)
  fills[item.id][key] = raw
}
function readNumber(raw: string) {
  if (!raw.trim()) return undefined
  const number = Number(raw)
  return Number.isFinite(number) ? number : NaN
}
async function saveMetrics(item: XianyuListing) {
  if (saving.value) return
  const fill = fills[item.id] || fillFrom(item)
  const payload: Record<string, number | string> = { action: 'metrics', id: item.id }
  let any = false
  for (const key of ['chats', 'orders', 'paid', 'refunds', 'revenue'] as const) {
    const number = readNumber(fill[key])
    if (Number.isNaN(number)) { formError.value = '回填数字需为非负数值。'; return }
    if (number === undefined) continue
    if (key !== 'revenue' && !Number.isInteger(number)) { formError.value = '私信、拍下、付款、退款需要填整数。'; return }
    payload[key] = number
    any = true
  }
  if (!any) { formError.value = '至少填写一个回填数字。'; return }
  if (fill.note.trim()) payload.note = fill.note.trim()
  saving.value = 'metrics-' + item.id
  formError.value = ''
  try {
    data.value = await api.updateXianyu(payload as Parameters<typeof api.updateXianyu>[0])
    resetFills(data.value.items)
    tell('已保存回填。')
  } catch (cause) {
    formError.value = explain(cause)
  } finally {
    saving.value = ''
  }
}
async function register() {
  if (saving.value) return
  formError.value = ''
  const price = Number(draft.price)
  if (!draft.url.trim() || !draft.title.trim()) { formError.value = '请填宝贝链接和标题。'; return }
  if (!Number.isFinite(price) || price < 0) { formError.value = '价格需为非负数字。'; return }
  saving.value = 'register'
  try {
    data.value = await api.updateXianyu({
      action: 'register', url: draft.url.trim(), title: draft.title.trim(), price,
      offer: draft.offer.trim(), day: draft.day,
    })
    resetFills(data.value.items)
    Object.assign(draft, { url: '', title: '', price: '', offer: '', day: today })
    adding.value = false
    tell('已登记试价宝贝。让 DSH 读宝贝页后用 xianyu-check 写回公开数字。')
  } catch (cause) {
    formError.value = explain(cause)
  } finally {
    saving.value = ''
  }
}
async function remove(item: XianyuListing) {
  if (!window.confirm(`删除试价登记？\n${item.title}\n只删除本机登记，不会影响闲鱼上的宝贝。`)) return
  try {
    data.value = await api.updateXianyu({ action: 'delete', id: item.id })
    resetFills(data.value.items)
    tell('已删除本机登记。')
  } catch (cause) {
    error.value = explain(cause)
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
        <button class="btn primary" @click="adding = !adding">{{ adding ? '收起' : '＋ 登记试价宝贝' }}</button>
      </div>
      <form v-if="adding" class="eg-panel xy-form" @submit.prevent="register">
        <h3>登记试价宝贝</h3>
        <div class="xy-grid">
          <label>宝贝链接<input v-model="draft.url" placeholder="https://www.goofish.com/item?id=…" required></label>
          <label>标题<input v-model="draft.title" maxlength="300" placeholder="你上架的试价服务 / 试用" required></label>
          <label>价格（元）<input v-model="draft.price" type="number" min="0" step="0.01" placeholder="19.9" required></label>
          <label>上架日期<input v-model="draft.day" type="date"></label>
        </div>
        <label>试价说明 / 交付内容<input v-model="draft.offer" maxlength="500" placeholder="19.9 元能得到什么、多久交付、改几次"></label>
        <p v-if="formError" class="eg-err" role="alert">{{ formError }}</p>
        <div class="eg-flex"><button class="btn primary" :disabled="saving === 'register'" type="submit">{{ saving === 'register' ? '登记中…' : '登记' }}</button></div>
      </form>
      <p v-if="error" class="eg-warn" role="alert">{{ error }} <button class="text-btn" @click="load">重试</button></p>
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
              <button class="text-btn remove" @click="remove(item)">删除</button>
            </div>
          </div>
          <p v-if="item.offer" class="eg-soft">{{ item.offer }}</p>
          <div class="xy-funnel">
            <div v-for="step in funnel" :key="step.key" class="xy-step">
              <small>{{ step.label }}</small><b>{{ value(item.metrics, step.key) }}</b>
            </div>
          </div>
          <p class="eg-caption">{{ second.map(s => s.label + ' ' + value(item.metrics, s.key)).join(' · ') }} · 截止目前为累计值</p>
          <details class="xy-fill" :open="item.metrics.chats === undefined && item.metrics.orders === undefined">
            <summary>回填私信 / 成交</summary>
            <div class="xy-grid five">
              <label>私信<input :value="fills[item.id]?.chats ?? ''" inputmode="numeric" @input="setFill(item,'chats',($event.target as HTMLInputElement).value)"></label>
              <label>拍下<input :value="fills[item.id]?.orders ?? ''" inputmode="numeric" @input="setFill(item,'orders',($event.target as HTMLInputElement).value)"></label>
              <label>付款<input :value="fills[item.id]?.paid ?? ''" inputmode="numeric" @input="setFill(item,'paid',($event.target as HTMLInputElement).value)"></label>
              <label>退款<input :value="fills[item.id]?.refunds ?? ''" inputmode="numeric" @input="setFill(item,'refunds',($event.target as HTMLInputElement).value)"></label>
              <label>实收（元）<input :value="fills[item.id]?.revenue ?? ''" inputmode="decimal" @input="setFill(item,'revenue',($event.target as HTMLInputElement).value)"></label>
            </div>
            <label>回填备注<input :value="fills[item.id]?.note ?? ''" maxlength="500" placeholder="例如：10-12 有一人拍下后未付款" @input="setFill(item,'note',($event.target as HTMLInputElement).value)"></label>
            <p v-if="formError" class="eg-err" role="alert">{{ formError }}</p>
            <button class="btn" :disabled="saving === 'metrics-' + item.id" @click="saveMetrics(item)">{{ saving === 'metrics-' + item.id ? '保存中…' : '保存回填' }}</button>
          </details>
          <details v-if="item.history.length" class="xy-history">
            <summary>记录明细 · {{ item.history.length }} 条</summary>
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
