<script setup lang="ts">
import { computed } from 'vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import Glyph from '../components/Glyph.vue'
import SourceLink from './SourceLink.vue'
import type { Lead, Need } from './types'
import './market.css'

const props = defineProps<{items: Need[]; leads: Lead[]}>()
const records = computed(() => {
  const byUrl = new Map(props.leads.map(lead => [lead.url, lead]))
  return props.items.map(need => ({need, lead: byUrl.get(need.url)}))
})
</script>

<template>
  <section v-if="records.length" class="mk-list mk-evidence surface" aria-label="需求记录">
    <details v-for="{need, lead} in records" :key="need.url">
      <summary>
        <span class="info">
          <time>{{need.date}}</time>
          <span>{{need.source}}</span>
          <b>{{need.topic}}</b>
          <span class="badge" :class="{ok: need.pay === '已有支出', research: need.pay === '愿考虑付费'}">{{need.pay}}</span>
        </span>
        <span class="note">{{need.note}}</span>
        <Glyph class="mk-fold" name="right"/>
      </summary>
      <div class="expanded">
        <template v-if="lead">
          <small v-if="lead.state">采集时状态 · {{lead.state === 'closed' ? '已关闭，需复查是否解决' : '开放'}}</small>
          <strong>{{lead.title}}</strong>
          <p v-if="lead.excerpt">{{lead.excerpt}}</p>
        </template>
        <div class="mk-links">
          <SourceLink :url="need.url">查看原文</SourceLink>
          <SaveExperiment :title="need.topic" :url="need.url" :note="need.note"/>
        </div>
      </div>
    </details>
  </section>
</template>

<style scoped>
.mk-evidence{overflow-wrap:anywhere}
summary{display:grid;align-items:center;grid-template-columns:minmax(0,1fr) auto;gap:8px 20px;padding:16px 20px}
.info{display:flex;gap:5px 14px;flex-wrap:wrap;align-items:center;font-size:12px;color:var(--mute)}
.info b{font-weight:500;color:var(--green)}
.badge.ok{background:#e3f4eb;color:#0e6548}
.note{grid-column:1}
.mk-fold{grid-area:1/2/3/3}
.expanded{display:grid;gap:8px;padding:0 20px 16px}
.expanded p{color:#51665e;margin:0 0 8px;white-space:pre-line}
@media(max-width:650px){
  summary{padding:14px;gap:7px 8px}
  .info{gap:4px 8px}
  .expanded{padding:0 14px 16px}
}
</style>
