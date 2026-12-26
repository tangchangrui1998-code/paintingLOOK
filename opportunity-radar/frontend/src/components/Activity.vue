<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Glyph from './Glyph.vue'
import SourceCoverage from './SourceCoverage.vue'
import type { Coverage } from './coverage'
import { domain } from '../domains'
import { actions, api, explain, localTime, providerLabel, type Run, type Status } from '../api'

const props = defineProps<{ status?: Status; refresh: number }>()
const labels = { running: '运行中', ok: '成功', partial: '部分成功', error: '失败' }
const runs = ref<Run[]>([])
const coverage = ref<Coverage>()
const error = ref('')
const loading = ref(false)
const filter = ref('all')
const visible = computed(() => runs.value.filter(r => filter.value === 'all' ||
  (filter.value === 'issues' ? ['error','partial'].includes(r.status) : r.action === filter.value)))
function duration(run:Run) {
  if (!run.finished) return '进行中'
  const s = Math.max(0, Math.round((Date.parse(run.finished)-Date.parse(run.started))/1000))
  return s===0 ? '不足 1 秒' : s<60 ? s+' 秒' : Math.floor(s/60)+' 分 '+s%60+' 秒'
}
let seq = 0
async function load() {
  const id = ++seq
  loading.value = true
  try {
    const result = await api.runs()
    if (id === seq) {
      runs.value = result.items
      coverage.value = result.coverage
      error.value = ''
    }
  } catch (cause) {
    if (id === seq) error.value = explain(cause)
  } finally {
    if (id === seq) loading.value = false
  }
}
watch([() => props.refresh, () => props.status?.last_run?.summary], load, { immediate: true })
</script>

<template>
  <div class="activity">
    <section class="surface detail-pad">
      <SourceCoverage v-if="coverage" :data="coverage" :today="status?.today" :stale="!!error"/>
      <template v-else>
      <div class="between"><h2>最近采集</h2><small>全局台账 · 每个来源最近一次采集</small></div>
      <div class="sources">
        <div v-for="s in status?.sources" :key="s.source" class="source-stat">
          <div class="between"><b>{{s.source}}</b>
            <span :class="['health',{error:!s.ok}]"><i :class="['dot', {bad: !s.ok}]"/>{{s.ok?'正常':'异常'}}</span>
          </div>
          <div class="between"><strong>{{s.ok || s.added ? '+'+s.added : '采集失败'}} <small v-if="s.ok || s.added">条线索</small></strong>
          <small>{{localTime(s.started)}}</small></div>
          <small>{{s.domain==='all' ? '全部领域' : s.domain || '历史记录 · 未记录采集领域'}}</small>
          <a v-if="!s.ok" class="text-btn" href="#raw" @click="domain=s.domain || 'all'">
            查看{{s.domain && s.domain!=='all'?s.domain:'全部领域'}}采集详情 →
          </a>
        </div>
      </div>
      <p v-if="!status?.sources.length" class="muted">还没有采集记录。</p>
      </template>
      <div v-if="status" class="model">
        <strong><Glyph name="magic"/>模型初筛 · {{providerLabel(status.ai)}}</strong>
        <template v-if="status.ai.provider === 'custom' && status.ai.draft">
          <span>{{status.ai.model}}</span>
          <span v-if="status.ai.requires_https">公网 HTTP 地址仅可保存为草稿，启用需使用 HTTPS。</span>
          <span v-else>渠道已保存为本机草稿，暂不发送数据。</span>
        </template>
        <span v-else-if="status.ai.provider === 'invalid' || !status.ai.configured">请选择渠道并测试连接。</span>
        <span v-else-if="status.ai.provider">{{status.ai.model}} · 已初筛 {{status.counts.ready}} 条，初筛失败 {{status.counts.failed}} 条。</span>
        <a class="text-btn" href="#settings">采集与模型设置 <Glyph name="right"/></a>
      </div>
    </section>
    <section class="surface detail-pad">
      <div class="between">
        <h2>任务历史</h2>
        <div class="tools">
          <select v-model="filter" class="field" aria-label="筛选任务">
            <option value="all">全部任务</option><option value="issues">仅看异常</option>
            <option v-for="(name,id) in actions" :key="id" :value="id">{{name}}</option>
          </select>
          <button class="text-btn" :disabled="loading" @click="load"><Glyph name="sync" :class="{spin:loading}"/>刷新记录</button>
        </div>
      </div>
      <p v-if="error" class="error" role="alert">{{error}}</p>
      <p v-else-if="!runs.length" class="muted">{{ loading ? '读取中…' : '还没有任务记录。' }}</p>
      <p v-else-if="!visible.length" class="muted">近期没有符合筛选条件的任务。</p>
      <ol v-else>
        <li v-for="run in visible" :key="run.id">
          <div class="run-meta">
            <strong>{{actions[run.action] || run.action}}</strong>
            <span :class="['badge', run.status]">{{labels[run.status]}}</span>
            <small :title="run.finished ? '结束于 '+localTime(run.finished) : ''">
              {{localTime(run.started)}}　·　{{duration(run)}}
            </small>
          </div>
          <p>{{run.summary || (run.status === 'running' ? '正在处理…' : '无摘要')}}</p>
        </li>
      </ol>
    </section>
  </div>
</template>

<style scoped>
.activity{display:grid;gap:16px;width:100%;overflow-wrap:anywhere}
.sources{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(190px,100%),1fr));gap:10px;margin:18px 0}
.source-stat{display:grid;gap:10px;background:var(--wash);border-radius:10px;padding:15px 17px;border:1px solid #e6eeea}
.health{font-size:12px;color:var(--green)}
.health.error{color:#a03b2a}
.source-stat strong small{font-weight:400}
.model strong,.tools{display:flex;align-items:center;gap:9px;color:var(--ink)}
.tools{gap:15px}
.tools button{gap:5px}
.tools svg{width:15px}
.field{min-height:32px;padding-block:5px}
.model{border-top:1px solid var(--edge);padding-top:16px}
.source-stat strong{font-size:20px}
.model,.run-meta{display:flex;align-items:center;gap:5px 12px;flex-wrap:wrap}
.model{color:var(--mute);font-size:13px}
ol{padding:0;margin:16px 0 0;list-style:none}
li{padding:14px 0;border-top:1px solid var(--edge)}
li:last-child{padding-bottom:0}
li p{margin:5px 0 0;color:var(--mute);white-space:pre-wrap}
.run-meta small{margin-left:auto}
@media(max-width:590px){
  .sources{grid-template-columns:1fr}
  .source-stat{gap:4px;padding:11px 14px}
  .run-meta small{margin-left:0}
  .tools{gap:9px}
  .field{max-width:105px}
}
</style>
