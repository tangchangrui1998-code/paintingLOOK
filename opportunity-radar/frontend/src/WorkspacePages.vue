<script setup lang="ts">
import { computed, onUnmounted, shallowRef, ref, watch } from 'vue'
import { api, explain } from './api'
import { domain, experimentDomains, isProjectScope } from './domains'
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
import Posts from './engagement/Posts.vue'
import CnPosts from './engagement/CnPosts.vue'
import CnReplies from './engagement/CnReplies.vue'
import CnTracking from './engagement/CnTracking.vue'
import XianyuValidation from './engagement/XianyuValidation.vue'
import TrialBoard from './domestic/TrialBoard.vue'
import DshTasks from './domestic/DshTasks.vue'
import type { ReplyInbox } from './engagement/inbox'

const props = defineProps<{tab: string; params: URLSearchParams; revision: number; day?: string; inbox:ReplyInbox}>()
const data = shallowRef<WorkspaceData>()
const error = ref('')
const loading = ref(false)
const noProject = computed(() => props.tab === 'validation' && !isProjectScope.value)
const view = computed(() => {
  if (noProject.value) return null
  switch (props.tab) {
    case 'settings': case 'review': case 'runs': case 'experiments': case 'followup': case 'replies': case 'posts': case 'cn-experiments': case 'dsh': case 'cn-posts': case 'cn-replies': case 'cn-tracking': case 'xianyu': case 'repo-cases': return null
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
    const next = await api.workspace(domain.value)
    if (current !== sequence) return
    experimentDomains.value = next.experiment_domains || {}
    data.value = next
    loaded = revision
  } catch (cause) {
    if (current === sequence) error.value = explain(cause)
  } finally {
    if (current === sequence) loading.value = false
  }
}
// Lazy on first visit. A failed refresh never discards cached pages or their local inputs.
watch([() => !!view.value, () => props.revision, domain], ([visible, , next], previous) => {
  if (previous && next !== previous[2]) {
    // Never show an old scope under a newly selected heading, even if loading fails.
    sequence++
    loaded = -1
    data.value = undefined
    loading.value = false
    error.value = ''
    experimentDomains.value = {}
  }
  if (visible && loaded !== props.revision) void load()
}, {immediate:true})
onUnmounted(() => sequence++)
</script>
<template>
  <section v-if="noProject" class="surface state-panel">
    <h2>{{domain}}还没有接入产品</h2>
    <p>可以先从本领域的真实问题开始，记录第一项验证实验。</p>
    <a class="text-btn" href="#experiments">查看实验记录 →</a>
    <p><button class="text-btn" @click="domain='视频与剪辑'">查看 ReelPreflight · 视频与剪辑</button></p>
  </section>
  <div v-if="view && error" class="notice error" role="alert">
    {{error}}{{data ? ' 正在显示上次读取的资料。' : ''}}
    <button class="text-btn" @click="load">重新读取</button>
  </div>
  <div v-if="view && !data && loading" class="surface state-panel" role="status">正在读取本机资料…</div>
  <KeepAlive>
    <Experiments v-if="tab==='experiments'" class="discovery" :day="day || 'local'"/>
    <RepoCases v-else-if="tab==='repo-cases'" :params="params"/>
    <Followup v-else-if="tab==='followup'"/>
    <Posts v-else-if="tab==='posts'" :inbox="inbox"/>
    <Replies v-else-if="tab==='replies'" :inbox="inbox" :target="params.get('thread')"/>
    <TrialBoard v-else-if="tab==='cn-experiments'" :params="params"/>
    <DshTasks v-else-if="tab==='dsh'"/>
    <CnPosts v-else-if="tab==='cn-posts'"/>
    <CnReplies v-else-if="tab==='cn-replies'"/>
    <CnTracking v-else-if="tab==='cn-tracking'"/>
    <XianyuValidation v-else-if="tab==='xianyu'"/>
    <component v-else-if="view && data" :is="view" :key="tab" :tab="tab" :data="data" :params="params"/>
  </KeepAlive>
</template>
