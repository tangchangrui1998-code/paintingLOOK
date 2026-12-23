<script setup lang="ts">
import { computed, onUnmounted, shallowRef, ref, watch } from 'vue'
import { api, explain } from './api'
import type { WorkspaceData } from './workspace'
import Daily from './reports/Daily.vue'
import Weekly from './reports/Weekly.vue'
import RawFeed from './reports/RawFeed.vue'
import Library from './reports/Library.vue'
import Discovery from './discovery/Discovery.vue'
import Experiments from './discovery/Experiments.vue'
import RepoCases from './discovery/RepoCases.vue'
import Market from './market/Market.vue'
import Engagement from './engagement/Engagement.vue'
import Followup from './engagement/Followup.vue'
import Replies from './engagement/Replies.vue'
import type { ReplyInbox } from './engagement/inbox'

const props = defineProps<{tab: string; params: URLSearchParams; revision: number; day?: string; inbox:ReplyInbox}>()
const data = shallowRef<WorkspaceData>()
const error = ref('')
const loading = ref(false)
const view = computed(() => {
  switch (props.tab) {
    case 'review': case 'runs': case 'experiments': case 'followup': case 'replies': case 'repo-cases': return null
    case 'brief': return Daily
    case 'raw': return RawFeed
    case 'weekly': return Weekly
    case 'repos': case 'signals': case 'trends': return Discovery
    case 'income': case 'products': case 'ideas': case 'needs': case 'rank': return Market
    case 'validation': case 'outreach': return Engagement
    default: return Library
  }
})

let sequence = 0
let loaded = -1
async function load() {
  const current = ++sequence
  const revision = props.revision
  loading.value = true
  error.value = ''
  try {
    const next = await api.workspace()
    if (current !== sequence) return
    data.value = next
    loaded = revision
  } catch (cause) {
    if (current === sequence) error.value = explain(cause)
  } finally {
    if (current === sequence) loading.value = false
  }
}
// Lazy on first visit. A failed refresh never discards cached pages or their local inputs.
watch([() => !!view.value, () => props.revision], ([visible]) => {
  if (visible && loaded !== props.revision) void load()
}, {immediate:true})
onUnmounted(() => sequence++)
</script>
<template>
  <div v-if="view && error" class="notice error" role="alert">
    {{error}}{{data ? ' 正在显示上次读取的资料。' : ''}}
    <button class="text-btn" @click="load">重新读取</button>
  </div>
  <div v-if="view && !data && loading" class="surface state-panel" role="status">正在读取本机资料…</div>
  <KeepAlive>
    <Experiments v-if="tab==='experiments'" class="discovery" :day="day || 'local'"/>
    <RepoCases v-else-if="tab==='repo-cases'" :params="params"/>
    <Followup v-else-if="tab==='followup'"/>
    <Replies v-else-if="tab==='replies'" :inbox="inbox" :target="params.get('thread')"/>
    <component v-else-if="view && data" :is="view" :key="tab" :tab="tab" :data="data" :params="params"/>
  </KeepAlive>
</template>
