<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { providerLabel } from './api'
import { useNavigation } from './navigation'
import { useTasks } from './useTasks'
import { domain, domainCounts, domainNames, setDomains } from './domains'
import Glyph from './components/Glyph.vue'
import Sidebar from './components/Sidebar.vue'
import Settings from './components/Settings.vue'
import Activity from './components/Activity.vue'
import ReviewBoard from './components/ReviewBoard.vue'
import WorkspacePages from './WorkspacePages.vue'
import { useInbox } from './engagement/inbox'
import { useReplyAlerts } from './engagement/useReplyAlerts'
import ReplyAlerts from './engagement/ReplyAlerts.vue'

const { route, section } = useNavigation()
const inbox = useInbox(computed(() => ['replies','posts'].includes(route.value.tab)))
const { unread, keys, ready, unavailable } = inbox
const alerts = useReplyAlerts(keys, ready)
const { status, error, taskError, busy, canAnalyze, outdated, provider, loadStatus, run, refresh, revision } = useTasks()
const cnUnread = computed(() => status.value?.cn_unread ?? 0)
const totalUnread = computed(() => unread.value + cnUnread.value)
watch([route, totalUnread], ([page, n]) => {
  document.title = (n ? '(' + n + ') ' : '') + [page.child, page.page.name, '国内商机雷达'].filter(Boolean).join(' · ')
}, {immediate:true})
const globalLabel = computed(() => route.value.tab === 'runs' ? '全部领域 · 采集台账' :
  ['cn-experiments','dsh','xianyu','cn-replies'].includes(route.value.tab) ? '全部领域' :
  ['followup','replies','cn-tracking'].includes(route.value.tab) ? '全部领域 · 讨论' : '')
watch(status, state => { if (state) setDomains(state.domain_counts, state.focus_domain) })
const invalidFocus = computed(() => status.value?.focus_domain === 'invalid')
const unclassified = computed(() => domain.value === '未分类')
const focusHint = computed(() => {
  if (invalidFocus.value) return '本机关注领域配置有误'
  const focus = status.value?.focus_domain
  return '自动采集和单独初筛使用' + (!focus || focus === 'all' ? '全部领域' : '「' + focus + '」') + '。'
})
const scopeHint = computed(() => (unclassified.value
  ? '未分类仅供查看，请选择一个领域或全部领域再采集。'
  : '手动采集跟随当前选择。') + focusHint.value)
const collectLabel = computed(() => {
  if (busy.value) return '任务进行中'
  if (unclassified.value) return '未分类仅供查看'
  if (domain.value === 'all') return canAnalyze.value ? '全域采集并初筛' : '采集全部领域'
  const name = domain.value === '视频与剪辑' ? '视频' : domain.value
  return '采集' + name + (canAnalyze.value ? '并初筛' : '线索')
})
function reclassified() {
  revision.value++
  void loadStatus()
}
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
    <Sidebar :active="section.id" :open="menu" :compact="compact" :status="status" :offline="!!error" :unread="totalUnread" :unavailable="unavailable"
             @toggle="toggleRail" @close="menu=false"/>
    <main id="workspace" :inert="menu">
      <header class="topbar">
        <div class="page-head content-width">
          <div class="page-title">
            <button id="open-menu" class="icon-button" aria-label="打开导航" aria-controls="navigation" :aria-expanded="menu" @click="menu=true"><Glyph name="menu"/><i v-if="totalUnread" class="mobile-unread" :title="totalUnread+' 条未读回复'"/></button>
            <h1>{{section.name}}</h1>
            <span v-if="globalLabel" class="global-scope">{{globalLabel}}</span>
            <label v-else-if="route.tab!=='settings' && domainNames.length" class="domain-chooser" :class="{filtered:domain !== 'all'}"
              :title="'数字是审阅库各领域的线索总数。' + scopeHint">
              <select v-model="domain" aria-label="所属领域">
                <option value="all">全部领域 · {{status?.counts.total.toLocaleString()}}</option>
                <option v-for="name in domainNames" :key="name" :value="name">{{name}} · {{domainCounts[name]?.toLocaleString()}}</option>
              </select>
              <Glyph name="right"/>
            </label>
            <span v-if="status" class="today"><Glyph name="calendar"/>{{status.today}}<span>北京时间</span></span>
          </div>
          <div v-if="['dsh','cn-experiments','cn-posts','cn-replies','cn-tracking','xianyu'].includes(route.tab)" class="actions">
            <a v-if="route.tab!=='cn-experiments'" class="btn" href="#cn-experiments"><Glyph name="chart"/>国内实验</a>
            <a v-if="route.tab!=='dsh'" class="btn primary" href="#dsh"><Glyph name="clock"/>DSH 任务单</a>
          </div>
          <div v-else-if="route.tab!=='settings'" class="actions">
            <button v-if="canAnalyze" class="btn" :title="focusHint" :disabled="!!error || busy || invalidFocus" @click="run({action:'analyze'})"><Glyph name="magic"/>只做初筛</button>
            <button class="btn primary" :title="scopeHint" :disabled="!status || !!error || busy || outdated || invalidFocus || unclassified" @click="run({action:'collect', domain})">
              <Glyph name="sync" :class="{spin:busy}"/>
              {{ collectLabel }}
            </button>
          </div>
        </div>
        <nav v-if="section.tabs.length" class="subnav content-width" :aria-label="section.name+'子页'">
          <a v-for="[id,name] of section.tabs" :key="id" :href="'#'+id" :aria-current="route.tab===id?'page':undefined">{{name}}<span v-if="id==='replies' && unread" class="reply-badge">{{unread}}</span><span v-if="id==='cn-tracking' && cnUnread" class="reply-badge">{{cnUnread}}</span></a>
        </nav>
      </header>
      <div class="content-width canvas">
        <ReplyAlerts :alerts="alerts" :inbox="route.tab==='replies'" :count="unread"/>
        <div v-if="error" class="notice error" role="alert">{{error}} <button class="text-btn" @click="loadStatus()">重新连接</button></div>
        <div v-else-if="taskError" class="notice error" role="alert">{{taskError}} <button class="text-btn" @click="taskError=''">知道了</button></div>
        <div v-if="outdated" class="notice error" role="alert">本机服务版本过旧，请重启雷达后再采集或初筛。</div>
        <div v-else-if="invalidFocus" class="notice error" role="alert">本机采集设置无效，采集和初筛已暂停。<a v-if="route.tab!=='settings'" href="#settings">检查设置</a></div>
        <div v-else-if="provider === 'invalid'" class="notice error" role="alert">模型配置不可用，初筛已暂停。仍可采集和审阅。</div>
        <div v-if="route.tab==='review' && status" class="notice" role="status">
          <Glyph name="magic"/>
          <span v-if="busy">{{status.last_run?.status==='running' ? status.last_run.summary : '正在处理新线索，任务结束后会自动刷新。'}}</span>
          <button v-else-if="status.counts.ready" class="text-btn" @click="board?.showReady()">{{domain==='all'?'查看已初筛的 '+status.counts.ready.toLocaleString()+' 条线索':'查看本领域已初筛线索'}}</button>
          <span v-else-if="status.ai.draft">{{providerLabel(status.ai)}}。可继续采集和审阅。</span>
          <span v-else-if="!canAnalyze">尚未启用模型初筛。</span>
          <span v-else>已选择{{providerLabel(status.ai)}}，可点击「只做初筛」整理已有线索。</span>
          <a v-if="!canAnalyze && !busy" href="#settings">设置模型<Glyph name="right"/></a>
          <a href="#runs">{{!busy && ['partial','error'].includes(status.last_run?.status || '') ? '查看异常' : '运行记录'}}<Glyph name="right"/></a>
        </div>
        <ReviewBoard v-if="seenReview && (status || error)" ref="board" v-show="route.tab==='review'" :status="status" :refresh="refresh" @saved="loadStatus()" @classified="reclassified"/>
        <Settings v-if="route.tab==='settings'" :busy="!!busy" @focus-saved="domain=$event" @saved="loadStatus()"/>
        <Activity v-if="route.tab==='runs'" :status="status" :refresh="refresh"/>
        <WorkspacePages v-if="status || error" :tab="route.tab" :params="route.params" :revision="revision" :day="status?.today" :inbox="inbox"/>
      </div>
    </main>
  </div>
</template>
