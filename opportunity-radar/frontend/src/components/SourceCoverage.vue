<script setup lang="ts">
import { computed, ref } from 'vue'
import { localTime } from '../api'
import { domain } from '../domains'
import { diagnose, scopeName, type Coverage } from './coverage'
import Glyph from './Glyph.vue'

const props = defineProps<{data: Coverage; today?: string; stale: boolean}>()
const scope = ref('latest')
const cards = computed(() => diagnose(props.data, scope.value, props.today))
const inactive = computed(() => cards.value.filter(card => card.forum && card.disabled && !card.receipt))
const showInactive = ref(false)
const visible = computed(() => showInactive.value ? cards.value : cards.value.filter(card => !inactive.value.includes(card)))
const enabled = computed(() => cards.value.filter(card => !card.disabled).length)
const issues = computed(() => cards.value.filter(card => card.needsCheck).length)
</script>

<template>
  <section class="coverage" aria-label="采集健康检查">
    <div class="between heading">
      <h2>采集健康检查</h2>
      <select class="field" v-model="scope" aria-label="查看采集范围">
        <option v-for="key of Object.keys(data.scopes)" :key="key" :value="key">
          {{key==='latest' ? '每个来源最近一次' : key==='all' ? '仅全域任务' : key}}
        </option>
      </select>
    </div>
    <p v-if="stale" class="error" role="alert">未能更新采集记录，当前为上次读取的结果。</p>
    <p v-if="!data.enabled" class="error">当前采集设置不可用，暂时无法判断哪些来源已启用。<a href="#settings">检查配置</a></p>
    <p v-else class="summary" role="status">
      当前范围已启用 {{enabled}} 个来源
      <a v-if="!enabled" href="#settings">查看采集设置</a>
      <span v-else-if="issues" class="warn">{{issues}} 个需关注</span>
      <span v-else>当前范围暂无告警</span>
    </p>
    <div class="grid">
      <article v-for="card of visible" :key="card.source" :aria-label="card.source">
        <div class="between">
          <h3>{{card.source}}</h3>
          <span :class="['badge',card.tone]">{{card.label}}</span>
        </div>
        <small v-if="card.forum">{{card.forum.domain}} · 社区 RSS</small>
        <template v-if="card.receipt">
          <div class="totals">
            <span>匹配 <b>{{card.receipt.examined ?? '—'}}</b></span>
            <span>新增 <b>{{card.receipt.added ?? '—'}}</b></span>
          </div>
          <small>最近尝试 · {{localTime(card.receipt.started)}} · {{scopeName(card.receipt.domain)}}</small>
          <small>最近成功 · <template v-if="card.receipt.last_success">{{localTime(card.receipt.last_success)}} · {{scopeName(card.receipt.success_domain)}}</template><template v-else>暂无成功记录</template></small>
          <small v-if="card.receipt.domain==='all' && !['latest','all'].includes(scope)">本次为全域任务，数量按全域统计。</small>
        </template>
        <div v-for="note in card.notes" :key="note" :class="{warn:card.needsCheck}">{{note}}</div>
        <div class="next">
          <a v-if="card.disabled || !card.receipt" class="text-btn" href="#settings">查看采集设置 <Glyph name="right"/></a>
          <a v-else-if="card.forum" class="text-btn" :href="'#raw?source='+encodeURIComponent(card.source)" @click="domain=card.forum.domain">
            查看 {{card.source}} 原始记录 <Glyph name="right"/>
          </a>
          <a v-else class="text-btn" href="#raw" @click="domain=card.receipt.domain || 'all'">
            查看{{scopeName(card.receipt.domain || 'all')}}原始记录 <Glyph name="right"/>
          </a>
        </div>
      </article>
    </div>
    <button v-if="inactive.length" class="text-btn inactive" :aria-expanded="showInactive" @click="showInactive=!showInactive">
      {{showInactive ? '收起' : '查看'}}未启用且无记录的社区（{{inactive.length}}）
    </button>
    <details>
      <summary>范围和计数说明</summary>
      <p>选择单个领域时，同时纳入全域采集任务。仅全域任务只看明确采集全部领域的记录。旧版未标注领域的记录仅在「每个来源最近一次」中显示。这里切换范围不会改变采集设置。</p>
      <p>按北京时间计算，上次成功早于昨天时提示过期。最近成功代表请求完成，仍可能受采样限制。匹配按该次任务内去重后的链接计数，新增只算首次入库。原始记录页汇总历史线索，可能与单次计数不同。</p>
      <p>截断提示来自采集记录。缺少截断标记无法证明样本完整。GitHub 只统计议题采集，仓库观察另见任务历史。Product Hunt 只读取最近的产品发布。</p>
      <p v-if="data.forums?.length">海外社区按所属领域显示。每个社区只读一页 RSS，最多检查 30 个主题，按栏目和回看时间筛选。限流期间会跳过对应请求。</p>
    </details>
  </section>
</template>

<style scoped>
.coverage{font-size:13px;margin-bottom:16px}
.heading .field{min-height:32px;max-width:100%;padding-block:5px}
.summary{margin:5px 0 0;color:var(--mute)}
.summary span{margin-left:10px}
.inactive{margin-bottom:10px}
.warn{color:#915112}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr));gap:12px;margin-block:15px 12px}
article{display:flex;flex-direction:column;gap:6px;padding:16px;border-radius:11px;background:var(--wash);border:1px solid #e6eeea;min-width:0}
.totals{display:flex;flex-wrap:wrap;gap:4px 20px;color:var(--mute)}
.totals b{font-size:21px;color:var(--ink);font-weight:600;margin-left:3px}
.next{margin-top:auto;padding-top:6px}
.next .glyph{width:14px;height:14px}
details{color:var(--mute);line-height:1.65}
details p{margin:5px 0}
summary{cursor:pointer;color:var(--green)}
@media(max-width:590px){
  .grid{gap:8px}
  article{padding:12px;gap:4px}
}
</style>
