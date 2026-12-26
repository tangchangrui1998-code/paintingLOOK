<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue'
import Glyph from '../components/Glyph.vue'
import { domain } from '../domains'
import { blankRule, locked, removeRule, rules, suggestions, upsert, type MonitorFeed } from './rules'
import type { MonitorRule } from './schema'
import MonitorEditor from './MonitorEditor.vue'
import MonitorEvidence from './MonitorEvidence.vue'

const props = defineProps<{feed: MonitorFeed; target: string | null}>()
const sampleId = ref('')
const chosen = computed(() => props.feed.savedOnly ? props.target : sampleId.value)
const draft = ref<MonitorRule>()
const failure = ref('')
const isEditing = computed(() => rules.value.some(r => r.id === draft.value?.id))
const selected = computed(() => props.feed.list.find(r => r.rule.id === chosen.value) || props.feed.list[0])
const rule = computed(() => selected.value?.rule)
const stats = computed(() => selected.value?.match)
const difference = computed(() => (stats.value?.ids.length || 0) - (stats.value?.previous || 0))
const money = computed(() => selected.value?.rows.filter(r => r.cost).length || 0)
const short = (d: string) => d.slice(5).replace('-', '/')
const label = (scope: string) => scope === 'all' ? '全部领域' : scope
watch(chosen, () => { failure.value = '' })
onDeactivated(() => { draft.value = undefined; failure.value = '' })

function choose(id: string) {
  failure.value = ''
  if (props.feed.savedOnly) location.hash = 'monitor?rule=' + id
  else sampleId.value = id
}
function edit(initial?: MonitorRule, example = false) {
  failure.value = ''
  draft.value = initial ? {...initial, ...(example ? {id:blankRule(initial.domain).id} : {})} : blankRule(domain.value)
}
function save(value: MonitorRule) {
  failure.value = upsert(value)
  if (failure.value) return
  draft.value = undefined
  choose(value.id)
}
function remove() {
  const item = rule.value
  if (!item || !confirm('移除「'+item.name+'」和该项的已读记录？审阅和实验会保留。')) return
  failure.value = removeRule(item.id)
  if (!failure.value) {
    sampleId.value = ''
    location.hash = 'monitor'
  }
}
</script>

<template>
  <section class="monitor-page" :aria-busy="feed.pending">
    <div class="between toolbar">
      <div class="period" role="group" aria-label="监测时段">
        <button v-for="n in [7,30,90]" :key="n" :aria-pressed="feed.days===n" @click="feed.days=n">近 {{n}} 天</button>
      </div>
      <button class="btn primary" :disabled="locked" @click="edit()"><Glyph name="plus"/>新建监测</button>
    </div>
    <div v-if="feed.error" class="notice error" role="alert">
      {{feed.error}} {{feed.report ? '显示上次匹配结果。' : ''}}
      <button class="text-btn" @click="feed.reload">重试</button>
    </div>
    <div v-else-if="feed.pending && feed.report" class="notice" role="status">正在更新匹配结果，更新后可标记已读。</div>
    <div v-if="failure && !draft" class="notice error" role="alert">{{failure}}</div>
    <div class="columns">
      <div class="surface catalog">
        <div class="between heading">
          <h2>{{feed.savedOnly ? '我的监测' : '监测示例'}}</h2>
          <small v-if="feed.savedOnly">{{rules.length}} 项</small>
          <span v-else class="badge">未保存</span>
        </div>
        <p class="tip">{{feed.savedOnly ? '各规则独立统计未读，原文更新后会再次提醒。' : '先看示例在本机匹配到的线索。保存一项监测后，就能跟踪未读证据。'}}</p>
        <div class="list">
          <button v-for="item in feed.list" :key="item.rule.id" :aria-pressed="item.rule.id===rule?.id" @click="choose(item.rule.id)">
            <Glyph :name="item.rule.topic ? 'bookmark' : 'search'"/>
            <span>
              <b>{{item.rule.name}}</b>
              <small>{{label(item.rule.domain)}}<template v-if="item.match"> · {{item.rows.length}} 条</template></small>
            </span>
            <span v-if="item.unread" class="badge watch">{{item.unread}} 未读</span>
            <Glyph v-else name="right"/>
          </button>
        </div>
        <select v-if="rule" class="choose field" aria-label="选择监测" :value="rule.id" @change="choose(($event.target as HTMLSelectElement).value)">
          <option v-for="entry in feed.list" :key="entry.rule.id" :value="entry.rule.id">
            {{entry.rule.name}} · {{label(entry.rule.domain)}}{{entry.match ? ' · '+entry.rows.length+' 条' : ''}}{{entry.unread ? ' · '+entry.unread+' 未读' : ''}}
          </option>
        </select>
        <details v-if="feed.savedOnly" class="templates">
          <summary>从示例新建</summary>
          <button v-for="item in suggestions" :key="item.id" class="text-btn" :disabled="locked" @click="edit(item,true)">
            <Glyph name="plus"/>{{item.name}}
          </button>
        </details>
      </div>

      <article v-if="rule" class="surface detail-pad monitor">
        <header class="between">
          <div class="tags">
            <span class="badge watch">{{label(rule.domain)}}</span>
            <small>{{rule.topic ? '总览主题' : '关键词监测'}}</small>
          </div>
          <div v-if="feed.savedOnly" class="controls">
            <button v-if="!rule.topic" class="text-btn" :disabled="locked" @click="edit(rule)">编辑规则</button>
            <button class="text-btn remove" :disabled="locked" @click="remove">移除监测</button>
          </div>
          <button v-else class="btn use" :disabled="locked" @click="edit(rule,true)">使用此示例<Glyph name="right"/></button>
        </header>
        <h2>{{rule.name}}</h2>
        <p v-if="rule.topic" class="topic">跟踪总览中这个主题的代表证据。即使只剩一条匹配也会显示。</p>
        <div v-else class="terms">
          <span>包含任一</span>
          <span v-for="word in rule.include" :key="'in'+word" class="chip">{{word}}</span>
          <template v-if="rule.exclude.length">
            <span>排除</span><span v-for="word in rule.exclude" :key="'out'+word" class="chip exclude">{{word}}</span>
          </template>
        </div>
        <div v-if="stats?.missing" class="state-panel">这个主题的匹配规则已停用。可以新建关键词监测，原有实验仍然保留。</div>
        <template v-else-if="stats && feed.report">
          <div class="figures">
            <div><span>本期命中</span><strong>{{stats.ids.length}}</strong><small>{{short(feed.report.start)}} – {{short(feed.report.end)}}</small></div>
            <div><span>上期命中</span><strong>{{stats.previous_available ? stats.previous : '—'}}</strong>
              <small v-if="stats.previous_available">{{short(feed.report.previous_start)}} – {{short(feed.report.previous_end)}}</small>
              <small v-else>暂无领域样本</small>
            </div>
            <div v-if="feed.savedOnly"><span>未读证据</span><strong>{{selected.unread}}</strong><small>按内容版本</small></div>
            <div><span>费用线索</span><strong>{{money}}</strong><small>需核实意愿</small></div>
          </div>
          <p class="footnote">
            <template v-if="stats.previous_available">比上期{{difference===0 ? '持平' : (difference>0 ? '多 ' : '少 ')+Math.abs(difference)+' 条'}}。</template>
            仅比较本机两个时段的收录样本，采集覆盖变化会影响数量。
          </p>
          <MonitorEvidence :key="rule.id+'/'+feed.days" :entry="selected" :preview="!feed.savedOnly" :stale="feed.pending || !!feed.error"/>
        </template>
        <div v-else-if="!feed.error" class="state-panel" role="status">正在匹配本机线索…</div>
      </article>
    </div>
    <details class="guide">
      <summary>匹配范围和未读规则</summary>
      <p>仅在本机筛选已入库的议题、讨论和归档需求。采集完成后自动更新，监测词不会发给外部来源或模型。时间以北京时间的资料日期为准。排除「暂不跟进」，相同原文链接只取一条。</p>
      <p>自定义规则查找标题、摘录或已有的模型摘要，排除词优先。费用线索根据归档的支出或付费意愿标记，以及模型初筛中经校验的支出自述统计，不计作成交。</p>
      <p>每项监测各自保存最近 3,000 条已读版本。首次保存时已有匹配也算未读。进入页面或查看原文不会自动标为已读，侧栏按当前时段把各项未读数相加。</p>
    </details>
    <MonitorEditor v-if="draft" :initial="draft" :editing="isEditing" :locked="locked" :error="failure"
      @close="draft=undefined; failure=''" @save="save"/>
  </section>
</template>

<style scoped>
.toolbar{margin:0 0 16px}
.toolbar .btn{font-size:13px}
.period,.tags,.controls,.terms,.use{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.period{padding:3px;gap:3px;background:#e8eeeb;border-radius:9px}
.period button{color:#526761;font-size:13px;border-radius:7px;padding:5px 13px}
.period [aria-pressed=true]{color:var(--green);background:white;font-weight:600;box-shadow:0 1px 3px #143a3021}
.columns{display:grid;grid-template-columns:clamp(280px,28%,375px) minmax(0,1fr);align-items:start;gap:18px}
.catalog,.monitor{min-width:0;overflow-wrap:anywhere}
.catalog{padding:18px 0 10px}
.heading,.tip,.templates{margin:0 18px}
.heading h2{font-size:16px}
.tip,.footnote,.guide,.topic{font-size:12px;color:var(--mute);line-height:1.7}
.tip{margin-block:8px 14px}
.list{max-height:56vh;overflow:auto;scrollbar-width:thin;scrollbar-color:#d4e3dc transparent}
.list button{display:grid;width:100%;grid-template-columns:18px minmax(0,1fr) auto;gap:12px;align-items:center;padding:15px 17px;text-align:left;border-left:3px solid transparent;border-top:1px solid #edf1ef;outline-offset:-3px}
.list button:hover{background:#f4f9f7}
.list button[aria-pressed=true]{background:#eaf5ef;border-left-color:#188364}
.list button .glyph{color:#7f978d}
.list [aria-pressed=true] .glyph{color:var(--green)}
.list b{display:block;font-weight:580}
.list small{display:block;margin-top:4px}
.templates{border-top:1px solid var(--edge);padding:11px 0 3px;color:var(--green);font-size:13px}
.templates summary,.guide summary{cursor:pointer}
.templates button{display:flex;gap:6px;margin-top:10px}
.templates .glyph,.use .glyph{width:14px;height:14px}
.choose{display:none}
.monitor h2{font-size:clamp(19px,1.7vw,24px);margin:9px 0}
.use{color:var(--green);font-size:13px;font-weight:600;gap:3px;padding:6px 10px}
.remove{color:#8e493b}
.terms{font-size:12px;color:#54665f;gap:6px}
.chip{padding:2px 8px;border-radius:5px;background:#eff3f1;color:#39564b}
.exclude{color:#8f493c;background:#fff1ec}
.figures{display:flex;border-radius:12px;background:#eff7f3;padding:18px 0;margin-top:18px}
.figures>div{flex:1;text-align:center;display:grid;gap:2px;color:#44605a;font-size:13px}
.figures>div+div{border-left:1px solid #dae9e1}
.figures strong{font-size:26px;color:#165842;line-height:1.3}
.figures small{font-size:11px}
.footnote{margin:9px 0 14px}
.guide{margin-top:13px;max-width:80em}
.guide p{margin:6px 0}
@media(max-width:1080px){
  .columns{grid-template-columns:245px minmax(0,1fr);gap:12px}
  .list button{padding:13px 12px;gap:7px}
}
@media(max-width:800px){
  .columns{grid-template-columns:minmax(0,1fr)}
  .list{display:none}
  .choose{display:block;width:100%}
  .heading,.templates,.tip{margin-inline:0}
  .catalog{padding:12px 16px}
  .tip{margin:5px 0 10px}
  .templates{padding:8px 0 0;border:none}
}
@media(max-width:550px){
  .period button{padding:4px 8px;font-size:12px}
  .toolbar .btn{padding:6px 9px;font-size:12px;gap:3px}
  .toolbar{margin-bottom:11px;gap:5px}
  .figures{padding:12px 0;flex-wrap:wrap;row-gap:14px}
  .figures:has(>div:nth-child(4))>div{flex-basis:50%}
  .figures>div:nth-last-child(2):nth-child(3){border:0}
  .figures strong{font-size:22px}
}
@media(max-width:380px){
  .period button{padding-inline:5px}
  .toolbar .btn .glyph{display:none}
  .figures small{font-size:10px}
}
</style>
