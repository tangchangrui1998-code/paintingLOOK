<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { providerLabel } from './api'
import { useNavigation } from './navigation'
import { useTasks } from './useTasks'
import Glyph from './components/Glyph.vue'
import Sidebar from './components/Sidebar.vue'
import Activity from './components/Activity.vue'
import ReviewBoard from './components/ReviewBoard.vue'
import WorkspacePages from './WorkspacePages.vue'
import { useInbox } from './engagement/inbox'
import { useReplyAlerts } from './engagement/useReplyAlerts'
import ReplyAlerts from './engagement/ReplyAlerts.vue'

const { route, section } = useNavigation()
const inReplies = computed(() => route.value.tab === 'replies')
const inbox = useInbox(inReplies)
const { unread, keys, ready, unavailable } = inbox
const alerts = useReplyAlerts(keys, ready)
watch([route, unread], ([page, n]) => {
  document.title = (n ? '(' + n + ') ' : '') + [page.child, page.page.name, '商机雷达'].filter(Boolean).join(' · ')
}, {immediate:true})
const { status, error, taskError, busy, canAnalyze, outdated, provider, loadStatus, run, refresh, revision } = useTasks()
const menu = ref(false)
const board = ref<InstanceType<typeof ReviewBoard>>()
const seenReview = ref(false)
const compact = ref(false)
try { compact.value = localStorage.getItem('radar.ui.compact') === '1' } catch { /* Optional preference */ }
function toggleRail() {
  compact.value = !compact.value
  try { localStorage.setItem('radar.ui.compact', compact.value ? '1' : '0') } catch { /* Session only */ }
}
watch(route, value => {
  menu.value = false
  if (value.tab === 'review') seenReview.value = true
}, {immediate: true})
</script>

<template>
  <div class="shell" :class="{compact}">
    <Sidebar :active="section.id" :open="menu" :compact="compact" :status="status" :offline="!!error" :unread="unread" :unavailable="unavailable"
             @toggle="toggleRail" @close="menu=false"/>
    <main id="workspace" :inert="menu">
      <header class="topbar">
        <div class="page-head content-width">
          <div class="page-title">
            <button id="open-menu" class="icon-button" aria-label="打开导航" aria-controls="navigation" :aria-expanded="menu" @click="menu=true"><Glyph name="menu"/><i v-if="unread" class="mobile-unread" :title="unread+' 条未读回复'"/></button>
            <h1>{{section.name}}</h1>
            <span v-if="status" class="today"><Glyph name="calendar"/>{{status.today}}<span>北京时间</span></span>
          </div>
          <div class="actions">
            <button v-if="canAnalyze" class="btn" :disabled="!!error || busy" @click="run('analyze')"><Glyph name="magic"/>只做初筛</button>
            <button class="btn primary" :disabled="!status || !!error || busy || outdated" @click="run('collect')">
              <Glyph name="sync" :class="{spin:busy}"/>
              {{ busy ? '任务进行中' : canAnalyze ? '采集并初筛' : '采集新线索' }}
            </button>
          </div>
        </div>
        <nav v-if="section.tabs.length" class="subnav content-width" :aria-label="section.name+'子页'">
          <a v-for="[id,name] of section.tabs" :key="id" :href="'#'+id" :aria-current="route.tab===id?'page':undefined">{{name}}<span v-if="id==='replies' && unread" class="reply-badge">{{unread}}</span></a>
        </nav>
      </header>
      <div class="content-width canvas">
        <ReplyAlerts :alerts="alerts" :inbox="inReplies" :count="unread"/>
        <div v-if="error" class="notice error" role="alert">{{error}} <button class="text-btn" @click="loadStatus()">重新连接</button></div>
        <div v-else-if="taskError" class="notice error" role="alert">{{taskError}} <button class="text-btn" @click="taskError=''">知道了</button></div>
        <div v-if="outdated" class="notice error" role="alert">本机服务版本过旧，请重启雷达后再采集或初筛。</div>
        <div v-else-if="provider === 'invalid'" class="notice error" role="alert">模型配置不可用，初筛已暂停。仍可采集和审阅。</div>
        <div v-if="route.tab==='review' && status" class="notice" role="status">
          <Glyph name="magic"/>
          <span v-if="busy">{{status.last_run?.status==='running' ? status.last_run.summary : '正在处理新线索，任务结束后会自动刷新。'}}</span>
          <button v-else-if="status.counts.ready" class="text-btn" @click="board?.showReady()">查看已初筛的 {{status.counts.ready.toLocaleString()}} 条线索</button>
          <span v-else-if="status.ai.draft">{{providerLabel(status.ai)}}。可继续采集和审阅。</span>
          <span v-else-if="!canAnalyze">可在运行记录中查看初筛配置方法。</span>
          <span v-else>已选择{{providerLabel(status.ai)}}，可点击「只做初筛」整理已有线索。</span>
          <a href="#runs">{{!busy && ['partial','error'].includes(status.last_run?.status || '') ? '查看异常' : '运行记录'}}<Glyph name="right"/></a>
        </div>
        <ReviewBoard v-if="seenReview" ref="board" v-show="route.tab==='review'" :status="status" :refresh="refresh" @saved="loadStatus()"/>
        <Activity v-if="route.tab==='runs'" :status="status" :refresh="refresh"/>
        <WorkspacePages :tab="route.tab" :params="route.params" :revision="revision" :day="status?.today" :inbox="inbox"/>
      </div>
    </main>
  </div>
</template>
