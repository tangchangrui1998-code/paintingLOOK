<script setup lang="ts">
import { computed } from 'vue'
import { domain } from '../domains'
import type { WorkspaceData } from '../workspace'
import { within } from '../market/types'
import SignalChart from '../market/SignalChart.vue'
import EvidenceList from '../market/EvidenceList.vue'
const props = defineProps<{data: WorkspaceData; tab:string; params: URLSearchParams}>()
const recent = computed(() => props.data.needs.filter(n => within(n.date, props.data.today, 7)))
const earlier = computed(() => props.data.needs.filter(n => within(n.date, props.data.today, 14)).length - recent.value.length)
</script>
<template>
  <div class="weekly">
    <div class="weekly-top">
      <section class="surface detail-pad">
        <div class="between"><h2>近 7 天 · {{recent.length}} 条需求</h2><small>此前 7 天 · {{earlier}} 条</small></div>
        <p class="muted">按原帖日期统计，点击分类可查看该类全部记录。</p>
        <SignalChart :items="recent" field="topic"/>
      </section>
      <section class="surface detail-pad">
        <div class="between"><h2>周报回顾</h2><a class="text-btn" href="#archive">日报与周报 →</a></div>
        <details v-for="([day, text], i) in data.weekly" :key="day" :open="i===0">
          <summary>{{day}} 周分析</summary><p>{{text}}</p>
        </details>
        <p v-if="!data.weekly.length" class="muted">{{domain==='all'?'尚无归档周报':'切换到「全部领域」查看综合周报。'}}</p>
      </section>
    </div>
    <h2>本周需求证据</h2>
    <EvidenceList :items="recent" :leads="data.leads"/>
    <div v-if="!recent.length" class="surface state-panel">近 7 天未收录新需求。</div>
  </div>
</template>
<style scoped>
.weekly-top{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:18px}
.weekly>h2{margin:22px 0 14px}
details{margin-top:14px;border-top:1px solid var(--edge);padding-top:14px;overflow-wrap:anywhere}
summary{font-weight:550;cursor:pointer;color:var(--green)}
p{line-height:1.8;font-size:14px;white-space:pre-wrap;margin-bottom:0}
.muted{font-size:13px;margin-bottom:12px}
@media(max-width:960px){.weekly-top{grid-template-columns:minmax(0,1fr)}}
</style>
