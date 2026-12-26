<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { WorkspaceData } from '../workspace'
import { localTime } from '../api'
import Glyph from '../components/Glyph.vue'
const props = defineProps<{data:WorkspaceData; tab:string; params: URLSearchParams}>()
const term = ref(''), channel = ref(''), days = ref(90)
const limit = ref(120)
const feeds = computed(() => {
  const sources = new Set(props.data.leads.map(l => l.source))
  // A forum can have a receipt but no leads in this window.
  if (channel.value) sources.add(channel.value)
  return [...sources]
})
const hits = computed(() => {
  const q = term.value.toLowerCase().trim()
  const start = Date.parse(props.data.clock) - days.value*86400000
  return props.data.leads.filter(l => (!channel.value || channel.value === l.source)
    && Date.parse(l.published) >= start && (!q || (l.title+' '+l.excerpt).toLowerCase().includes(q)))
})
watch([term,channel,days], () => limit.value=120)
function reset() {term.value=''; channel.value=''; days.value=90}
watch(() => props.params, (params, previous) => {
  const source = params.get('source')
  if (source && props.data.forum_sources?.includes(source)) {
    reset()
    channel.value = source
  } else if (previous?.has('source')) reset()
}, {immediate: true})
</script>
<template>
  <div class="feed">
    <div class="sources">
      <span v-for="s in data.sources" :key="s.source" :title="s.detail">
        <i class="dot" :class="{bad:!s.ok}"/>{{s.source}} · {{s.domain==='all'?'全部领域':s.domain || '历史领域未知'}}
        · {{s.ok ? '上次采集新增 '+s.added : '采集异常'}} · {{localTime(s.started)}}
        <template v-if="!s.ok && s.last_success"> · 上次成功 {{localTime(s.last_success)}}</template>
      </span>
      <span v-if="!data.sources.length">当前范围暂无已标注领域的采集记录。</span>
    </div>
    <p v-for="s in data.sources.filter(s=>!s.ok||s.detail?.includes('截断'))" :key="s.source" class="error">{{s.source}} · {{s.detail}}</p>
    <div class="filters">
      <input class="field" type="search" aria-label="搜索原始记录" v-model="term" placeholder="搜索英文标题或摘要…"/>
      <select v-model="channel" aria-label="数据来源" class="field">
        <option value="">全部接口</option><option v-for="name in feeds" :key="name">{{name}}</option>
      </select>
      <select v-model="days" aria-label="时间范围" class="field">
        <option v-for="n in [90,14,7,1]" :key="n" :value="n">{{n===1?'近 24 小时':'近 '+n+' 天'}}</option>
      </select>
      <small role="status">{{hits.length.toLocaleString()}} 条<span v-if="hits.length>limit"> · 已显示 {{limit}}</span></small>
    </div>
    <div class="surface">
      <details v-for="item in hits.slice(0,limit)" :key="item.url">
        <summary><time>{{localTime(item.published)}}</time><b>{{item.source}}</b><span>{{item.title}}</span>
          <small>{{item.state}}</small><Glyph name="right"/></summary>
        <p>{{item.excerpt||'暂无摘要'}}</p>
        <a :href="item.url" class="text-btn" target="_blank" rel="noopener noreferrer">打开原文<Glyph name="open"/></a>
      </details>
      <div v-if="!hits.length" class="state-panel">没有匹配的记录。<button class="text-btn" @click="reset">清除筛选</button></div>
      <button v-if="hits.length>limit" class="more text-btn" @click="limit+=120">继续展开</button>
    </div>
    <p class="muted">按发布时间回看最近 90 天。抽样条数不代表独立用户数，较早记录的状态可能已有变化。</p>
  </div>
</template>
<style scoped>
.feed{overflow-wrap:anywhere}
.filters,.sources{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:16px}
.sources{font-size:12px;gap:7px 22px;color:var(--mute)}
.filters input{flex:1;max-width:460px}
.filters small{margin-left:auto}
details{padding:16px 19px;font-size:14px}
details+details,.more{border-top:1px solid var(--edge)}
summary{list-style:none;cursor:pointer;display:grid;align-items:center;grid-template-columns:103px 104px 1fr auto auto;gap:12px}
summary::-webkit-details-marker{display:none}
summary:hover span,summary b{color:var(--green)}
summary b{font-size:13px;font-weight:550}
time,.muted{font-size:12px;color:var(--mute)}
summary svg{width:15px;color:var(--mute)}
details[open] summary svg{transform:rotate(90deg)}
details[open]{background:#f9fcfa}
details p{line-height:1.8;color:#4d625d;white-space:pre-wrap}
.more{width:100%;padding:16px}
@media(max-width:750px){
  .filters input{flex-basis:100%;max-width:100%}
  summary{grid-template-columns:auto 1fr auto auto;gap:7px}
  summary span{grid-row:2;grid-column:1/-1}
  details{padding:14px}
}
</style>
