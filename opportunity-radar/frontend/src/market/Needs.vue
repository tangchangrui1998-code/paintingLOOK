<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import EvidenceList from './EvidenceList.vue'
import Toolbar from './Toolbar.vue'
import { matches, options, within, type Lead, type Need } from './types'

const props = defineProps<{needs: Need[]; leads: Lead[]; today: string; params: URLSearchParams}>()
const query = ref('')
const topic = ref('')
const pay = ref('')
const source = ref('')
const days = ref(0)
const topics = computed(() => options(props.needs.map(n => n.topic)))
const sources = computed(() => options(props.needs.map(n => n.source)))
const payments = ['愿考虑付费', '已有支出', '未核实付费']
const titles = computed(() => new Map(props.leads.map(l => [l.url, l.title])))
const visible = computed(() => props.needs.filter(n => (!topic.value || n.topic === topic.value)
  && (!pay.value || n.pay === pay.value) && (!source.value || n.source === source.value)
  && (!days.value || within(n.date, props.today, days.value))
  && matches(query.value, [n.note, n.topic, n.source, titles.value.get(n.url) || ''])))

function reset() {
  query.value = topic.value = pay.value = source.value = ''
  days.value = 0
}

// Each drill-down starts from the requested scope, including visits to a cached tab.
watch(() => props.params, (params, previous) => {
  if (!params.has('topic') && !params.has('pay') && !previous?.has('topic') && !previous?.has('pay')) return
  reset()
  const requestedTopic = params.get('topic')
  const requestedPay = params.get('pay')
  if (requestedTopic && topics.value.includes(requestedTopic)) topic.value = requestedTopic
  if (requestedPay && payments.includes(requestedPay)) pay.value = requestedPay
}, { immediate: true })
</script>

<template>
  <Toolbar v-model="query" hint="查找需求或原文标题" :count="visible.length" unit="条"
           empty="没有匹配的需求" @reset="reset">
    <select v-model="topic" aria-label="问题分类">
      <option value="">全部问题</option>
      <option v-for="name in topics" :key="name">{{name}}</option>
    </select>
    <select v-model="pay" aria-label="费用信号">
      <option value="">全部费用信号</option>
      <option v-for="name in payments" :key="name">{{name}}</option>
    </select>
    <select v-model="source" aria-label="社区">
      <option value="">全部来源</option>
      <option v-for="name in sources" :key="name">{{name}}</option>
    </select>
    <select v-model="days" aria-label="回看天数">
      <option :value="0">全部历史</option>
      <option v-for="n in [90,30,7]" :key="n" :value="n">{{n}} 天</option>
    </select>
    <button v-if="visible.length && (query || topic || pay || source || days)" class="text-btn" @click="reset">清除筛选</button>
  </Toolbar>
  <EvidenceList :items="visible" :leads="leads"/>
</template>
