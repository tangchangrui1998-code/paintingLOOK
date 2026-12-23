<script setup lang="ts">
import { computed } from 'vue'
import { within, type Lead, type Need } from './types'
import SignalChart from './SignalChart.vue'
import EvidenceList from './EvidenceList.vue'

const props = defineProps<{needs: Need[]; leads: Lead[]; today: string}>()
const recent = computed(() => props.needs.filter(n => within(n.date, props.today, 90)))
const spending = computed(() => recent.value.filter(n => n.pay !== '未核实付费'))
</script>

<template>
  <div class="rank">
    <section class="surface mk-card">
      <div class="between">
        <h2>高频问题</h2>
        <small>近 90 天 · {{recent.length}} 条</small>
      </div>
      <p class="mk-hint">每条原帖或评论只计入一个主要问题。条数不代表独立用户数。点击条形查看该类全部历史记录。</p>
      <SignalChart :items="recent" field="topic"/>
    </section>
    <div class="payments">
      <section class="surface mk-card">
        <h2>付费意愿</h2>
        <p class="mk-hint">愿考虑付费含条件性订阅意愿。已有支出可能用于模型、算力或竞品，两类记录都不能计为产品成交。</p>
        <SignalChart :items="recent" field="pay"/>
      </section>
      <div class="between">
        <h3>支出与意愿依据</h3>
        <small>近 90 天 · {{spending.length}} 条</small>
      </div>
      <EvidenceList :items="spending" :leads="leads"/>
      <p v-if="!spending.length" class="mk-hint">近 90 天暂无明确的支出或付费意愿记录。</p>
    </div>
  </div>
</template>

<style scoped>
.rank{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-items:start}
.payments{display:grid;grid-template-columns:minmax(0,1fr);gap:14px}
.payments>.between{margin-top:6px}
@media(max-width:965px){.rank{grid-template-columns:minmax(0,1fr)}}
</style>
