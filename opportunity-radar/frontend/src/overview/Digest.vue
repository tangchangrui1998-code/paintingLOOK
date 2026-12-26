<script setup lang="ts">
import { computed } from 'vue'
import Glyph from '../components/Glyph.vue'
import { scopeExperiments, viewExperiment, viewReview } from '../discovery/experiments'
import { experimentDue, completion } from '../discovery/experimentPlan'
import { fact } from './display'
import { changeLabel, exportDigest, paymentLabels, shortlist } from './insights'
import type { OverviewData } from './types'

const props = defineProps<{data:OverviewData; today:string; stale:boolean}>()
defineEmits<{inspect:[key:string]}>()
const picks = computed(() => shortlist(props.data))
const charges = computed(() => props.data.payment_ids.slice(0,3).map(id => props.data.evidence[id]))
const due = computed(() => scopeExperiments.value.filter(row => experimentDue(row,props.today))
  .sort((a,b) => a.plan!.due.localeCompare(b.plan!.due)))
</script>

<template>
  <div class="digest">
    <section class="surface detail-pad shortlist">
      <div class="between">
        <h2>{{picks.length ? '今天先看这 '+picks.length+' 个主题' : '本期速报'}}</h2>
        <button class="btn export" :disabled="stale || !data.total" @click="exportDigest(data)"><Glyph name="note"/>导出速报</button>
      </div>
      <p class="hint">本期 {{data.total}} 条需求线索 · {{data.groups.length}} 个重复主题 · 按本机资料生成</p>
      <article v-for="({topic, platforms, rows, payments, reason},index) in picks" :key="topic.key">
        <span class="index">{{String(index+1).padStart(2,'0')}}</span>
        <div>
          <div class="tags">
            <span class="badge watch">{{reason}}</span>
            <small>{{topic.domain}}</small>
            <small>{{topic.score}} 分</small>
          </div>
          <h3><button @click="$emit('inspect',topic.key)">{{topic.title}}<Glyph name="right"/></button></h3>
          <p>{{topic.next_step}}</p>
          <div class="tags numbers">
            <span>{{rows.length}} 条代表证据</span>
            <span>{{platforms}} 个来源</span>
            <span>{{changeLabel(topic)}}</span>
            <span v-if="payments.length" class="expense">{{payments.length}} 条费用线索</span>
          </div>
        </div>
      </article>
      <div v-if="!picks.length" class="state-panel">
        <h3>本期没有重复主题</h3>
        <p>试试更长的时段，或单独核对费用线索。</p>
      </div>
      <details>
        <summary>入选逻辑和导出范围</summary>
        <p>优先各取一项带费用、跨来源、样本增加的主题，跳过已选项。按优先级补充其他领域，再按分数补足五项。样本增加按代表证据数量之差排序。各期采集覆盖可能不同，不能据此判断市场增长。</p>
        <p>文本速报含时段、计数、规则生成的追问与限制、每个主题至多三个公开来源链接和最近五条费用线索的链接。实验、监测词、私人笔记与模型原文不导出。</p>
      </details>
    </section>
    <aside>
      <section class="surface panel">
        <div class="between">
          <h3><Glyph name="search"/>费用待核实</h3>
          <a class="text-btn" href="#payments">查看全部 {{data.payment_ids.length}} 条<Glyph name="right"/></a>
        </div>
        <p class="hint">含单条线索。已有支出可能花在其他产品上。</p>
        <button v-for="row in charges" :key="row.observation" class="entry" @click="viewReview(row)">
          <small>{{row.date}} · {{row.payment && paymentLabels[row.payment]}}</small>
          <b>{{fact(row) || row.title}}</b>
        </button>
        <p v-if="!charges.length" class="empty">本期暂无费用标记，可在访谈中追问最近一次实际支出。</p>
      </section>
      <section class="surface panel">
        <div class="between">
          <h3><Glyph name="calendar"/>到期复盘 · {{due.length}}</h3>
          <a class="text-btn" href="#experiments">实验记录<Glyph name="right"/></a>
        </div>
        <p v-if="!due.length" class="hint">当前领域没有到期的实验。为实验设定目标和复盘日后，到期会在这里提醒。</p>
        <button v-for="item in due.slice(0,5)" :key="item.id" class="entry" @click="viewExperiment(item)">
          <small>{{item.plan!.due}} · {{item.plan!.metric}} · {{completion(item.plan!)}}</small>
          <b>{{item.name}}</b>
        </button>
      </section>
      <section class="surface panel compare">
        <h3><Glyph name="chart"/>对照时段</h3>
        <p>本期　{{data.start}} 至 {{data.end}}</p>
        <p>上期　{{data.previous_start}} 至 {{data.previous_end}}</p>
        <p class="hint">按资料日期比较等长时段。领域缺少上期样本时不计算变化。</p>
        <a href="#runs" class="text-btn">检查采集覆盖情况<Glyph name="right"/></a>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.digest{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(290px,1fr);gap:18px;align-items:start;overflow-wrap:anywhere}
aside{display:grid;gap:14px;min-width:0}
.panel{padding:20px}
h3,h3 button,.tags{display:flex;align-items:center;gap:7px}
h3 .glyph{color:var(--green)}
.export{padding:6px 10px;color:var(--green);font-size:13px}
.text-btn .glyph,h3 button .glyph{width:14px;height:14px}
article{display:grid;grid-template-columns:32px minmax(0,1fr);gap:12px;padding:20px 0;border-top:1px solid var(--edge)}
article h3{margin:6px 0}
article h3 button{text-align:left;font-size:17px;font-weight:600;justify-content:space-between;width:100%}
article h3 button:hover,.entry:hover b{color:var(--green);text-decoration:underline}
.index{border-radius:9px;background:#eaf5ef;color:#20624e;font-size:15px;font-weight:650;text-align:center;line-height:32px;height:32px}
article:first-of-type .index{background:var(--green);color:white}
.tags{flex-wrap:wrap;gap:4px 12px}
p{margin:0;color:#4e645d;line-height:1.7}
.hint,.numbers,details,.empty,.compare p{font-size:12px;color:var(--mute)}
.hint{margin:7px 0 0}
.shortlist>.hint{margin-bottom:16px}
.numbers,.compare p{margin-top:8px}
.expense{color:#8a5110}
.entry{width:100%;display:block;margin-top:14px;text-align:left}
.entry+.entry{border-top:1px solid var(--edge);padding-top:12px}
.entry b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;margin-top:4px;font-weight:550}
.entry small{color:#895313}
.empty,.compare a,details p{margin-top:10px}
details{border-top:1px solid var(--edge);padding-top:14px}
summary{cursor:pointer}
@media(max-width:1000px){.digest{gap:12px}.panel{padding:16px}}
@media(max-width:790px){.digest{grid-template-columns:minmax(0,1fr)}}
@media(max-width:480px){
  article{grid-template-columns:minmax(0,1fr);padding:15px 0}
  .index{display:none}
  h2,article h3 button{font-size:16px}
  .shortlist{padding:16px}
  .export{padding:5px 7px;font-size:12px}
  .export .glyph{display:none}
}
</style>
