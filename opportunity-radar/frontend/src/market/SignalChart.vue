<script setup lang="ts">
import { computed } from 'vue'
import type { Need } from './types'

const props = defineProps<{items: Need[]; field: 'topic' | 'pay'}>()
const bars = computed(() => {
  const counts = new Map<string, number>()
  for (const item of props.items) {
    const label = item[props.field]
    counts.set(label, (counts.get(label) || 0) + 1)
  }
  const max = Math.max(...counts.values(), 1)
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([label, count]) => ({
    label, count, ratio: count / max * 100,
    href: '#needs?' + new URLSearchParams({[props.field]: label}),
  }))
})
</script>

<template>
  <div v-if="bars.length" class="signal-chart">
    <a v-for="bar in bars" :key="bar.label" :href="bar.href" :title="'查看需求库中的全部「' + bar.label + '」记录'">
      <span>{{bar.label}}</span>
      <svg aria-hidden="true" width="100%" height="8">
        <rect width="100%" height="8" rx="4" fill="#e8efed"/>
        <rect :width="bar.ratio + '%'" height="8" rx="4" :fill="field === 'topic' ? '#27846d' : '#5680ad'"/>
      </svg>
      <strong>{{bar.count}}</strong>
    </a>
  </div>
  <small v-else>暂无记录</small>
</template>

<style scoped>
.signal-chart{display:grid;gap:2px}
a{display:grid;grid-template-columns:minmax(0,38%) minmax(36px,1fr) minmax(28px,auto);align-items:center;gap:12px;
  padding:7px;border-radius:6px;font-size:13px;color:var(--ink);overflow-wrap:anywhere}
a:hover{background:var(--wash);color:var(--green)}
a:hover span{text-decoration:underline}
svg{min-width:0}
strong{text-align:right;font-variant-numeric:tabular-nums}
@media(max-width:650px){a{padding:9px 0;gap:8px}}
</style>
