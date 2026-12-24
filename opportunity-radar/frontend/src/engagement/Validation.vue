<script setup lang="ts">
import { computed, ref } from 'vue'
import { sourceUrl } from '../market/types'
import { autosave, bjTime, byChannel, channels, groups, site, totals, useSnapshot, type Dataset } from './shared'
import CopyText from './CopyText.vue'
import Glyph from '../components/Glyph.vue'

const props = defineProps<{data: Dataset}>()
const {snapshot, error, sync, syncing} = useSnapshot(() => props.data)
const days = ref(14)
const ratio = (n: number, d: number) => d ? (100*n/d).toFixed(1)+'%' : '—'
const numbers = computed(() => {
  const report = snapshot.value
  if (!report) return
  const stamp = bjTime(report.synced)
  const date = stamp.slice(0,10)
  const rows = report.rows.filter(row => row.day <= date && Date.parse(date)-Date.parse(row.day) < days.value*86400000)
  const v = totals(rows)
  const today = totals(rows.filter(r => r.day === date))
  return {
    ...v, stamp, rank:byChannel(rows), stale:Date.now() - Date.parse(report.synced) > 86400000,
    cells: [
      ['访问会话', v.visits, '当日 ' + today.visits + ' 次'],
      ['启动演示', v.started, '启动率 '+ratio(v.started,v.visits)],
      ['完成演示', v.finished, '完成 / 启动 '+ratio(v.finished,v.started)],
      ['去重预约', v.signups, '预约 / 访问 '+ratio(v.signups,v.visits)],
      ['接受 $19 试价', v.yes_19, '愿实测 '+v.testers+' 人'],
    ]
  }
})
const columns = ['渠道','访问','启动','完成','看过价格区','预约','预约 / 访问','接受 $19']
const tags = ['reddit','discord','x','github','forum','friend']
const flags = {qualified:'有效访谈', loss:'说出实际损失', trial:'愿提供去敏清单', accepted:'看过报告后接受 $19'}
type Interview = {id:number; note:string} & Partial<Record<keyof typeof flags,boolean>>
const {records:notes, warning, locked} = autosave<Interview[]>('interviews', [])
const progress = computed(() => {
  const valid = notes.value.filter(n => n.qualified)
  const passed = valid.length >= 5 && valid.filter(x=>x.loss).length >= 3 && valid.filter(x=>x.trial).length >= 2 && valid.some(x=>x.accepted)
  return { fields: [
    ['有效访谈',valid.length,5], ['实际损失',valid.filter(n=>n.loss).length,3],
    ['实测意愿',valid.filter(n=>n.trial).length,2], ['认可试价',valid.filter(n=>n.accepted).length,1],
  ], message:valid.length < 5 ? '继续收集反馈' : passed ? '达到小版本评估门槛，尚需验证付款' : '复核反例与替代方案' }
})
const added = ref<number>()
function add() {
  added.value = 1 + Math.max(0,...notes.value.map(n => n.id))
  notes.value = [...notes.value, {id:added.value,note:''}]
}
function remove(record:Interview) {
  if (!record.note || confirm('删除本机这条访谈记录？')) notes.value = notes.value.filter(n=>n.id !== record.id)
}
function download() {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([JSON.stringify(notes.value,null,2)],{type:'application/json'}))
  a.download = 'reelpreflight-interviews.json'
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}
const priority = ref('优先阅读')
const topic = ref('')
const cases = computed(() => props.data.cases || [])
const shown = computed(() => cases.value.filter(x => (priority.value === '全部讨论' || x.focus) && (!topic.value || x.topic === topic.value)))
const matches = computed(() => {
  const urls = new Set(cases.value.map(n => n.url.replace(/\/$/,'')))
  return (props.data.leads || []).filter(n => Date.parse(n.published) >= Date.parse(props.data.clock)-7*86400000 &&
    !urls.has(n.url.replace(/\/$/,'')) && /comfyui|wan2\.2|videohelpersuite/i.test(n.url+n.title+n.excerpt) &&
    /overnight|queue|filenam|missing (files?|output)|not sav|overwrite|batch|wrong resolution|output folder/i.test(n.title+' '+n.excerpt)
  ).slice(0,15)
})
</script>
<template>
  <div class="eg-stack">
    <section class="eg-panel">
      <div class="between">
        <div class="eg-flex">
          <h2>ReelPreflight</h2>
          <a :href="site" class="text-btn" target="_blank" rel="noopener noreferrer">打开英文站 <Glyph name="open"/></a>
        </div>
        <div class="eg-flex">
          <select v-model="days" aria-label="统计周期">
            <option v-for="n in [1,7,14,30]" :key="n" :value="n">{{n === 1 ? '今天' : '近 '+n+' 天'}}</option>
          </select>
          <button class="btn primary" :disabled="syncing" @click="sync"><Glyph name="sync" :class="{spin:syncing}"/>{{syncing?'正在同步…':'同步数据'}}</button>
        </div>
      </div>
      <template v-if="numbers">
        <div class="eg-strip eg-gap v-track">
          <div v-for="[title,count,note] in numbers.cells" :key="title" class="eg-stat">
            <span class="eg-caption">{{title}}</span><b>{{count}}</b><small>{{note}}</small>
          </div>
        </div>
        <p class="eg-gap eg-caption">D1 快照 · 北京时间 {{numbers.stamp}} · 按同步日回看 <span class="eg-err" v-if="numbers.stale">· 超过 24 小时未更新</span></p>
      </template>
      <p v-else class="eg-caption eg-gap">尚无快照，请同步数据。</p>
      <p v-if="error" class="error" role="alert">{{error}}</p>
    </section>

    <section class="eg-panel">
      <h2>渠道表现</h2>
      <template v-if="numbers">
        <table v-if="numbers.rank.length" class="eg-gap">
          <thead><tr><th v-for="c in columns" :key="c">{{c}}</th></tr></thead>
          <tbody><tr v-for="r in numbers.rank" :key="r.id">
            <td v-for="(n,i) in [r.label,r.visits,r.started,r.finished,r.pricing,r.signups,ratio(r.signups,r.visits),r.yes_19]" :key="i" :data-label="columns[i]">{{n}}</td>
          </tr></tbody>
        </table>
        <p v-else class="eg-gap">该时段没有记录。</p>
        <p class="eg-caption eg-gap">按北京时间统计有访问记录的标签页会话，可能包含自测。预约按保留的邮箱去重，未验证邮箱归属。两者独立计数，比值仅供参考。</p>
        <p v-if="numbers.orphan_sessions" class="eg-caption eg-gap">另有 {{numbers.orphan_sessions}} 个会话缺少访问记录，未计入演示和价格区统计。</p>
        <div class="eg-soft eg-gap">
          <div class="eg-flex"><strong>预约反馈</strong><span>愿意 {{numbers.yes_19}}</span><span>考虑 {{numbers.maybe}}</span><span>拒绝 {{numbers.no}}</span><span>未答 {{numbers.signups-numbers.yes_19-numbers.maybe-numbers.no}}</span></div>
          <p class="eg-caption">填写经历 {{numbers.feedback}} 份。此处只显示汇总。口头试价不计成交，也不计入下方访谈。</p>
          <small>首轮 14 天观察目标　100 次目标访问 · 20 次完成 · 5 条预约。直接流量需另核实来源。</small>
        </div>
      </template>
      <div class="eg-flex eg-gap"><small>复制渠道链接</small>
        <CopyText v-for="tag in tags" :key="tag" class="text-btn" :value="site+'?utm_source='+tag">{{channels[tag]}}</CopyText>
      </div>
    </section>

    <section class="eg-panel">
      <div class="between"><h2>访谈记录</h2><span class="badge watch">{{progress.message}}</span></div>
      <p class="eg-caption eg-gap">只记录近 30 天实际批量生成过视频的创作者。每人一条，以匿名编号记录，避免填写邮箱、客户名和文件路径。保存在本机数据库。</p>
      <div class="eg-strip eg-gap">
        <div v-for="[label,n,target] in progress.fields" :key="label" class="eg-stat">
          <span class="eg-caption">{{label}}</span>
          <span><b>{{n}}</b> <small>/ {{target}}</small></span>
          <progress :value="n" :max="target" :aria-label="String(label)+'进度'"></progress>
        </div>
      </div>
      <details v-for="row in notes" :key="row.id" :open="added === row.id" class="eg-row">
        <summary>访谈 {{String(row.id).padStart(2,'0')}}　{{row.note.slice(0,40)||'待补充'}}</summary>
        <div class="eg-flex"><label v-for="(label,key) in flags" :key="key"><input type="checkbox" v-model="row[key]" :disabled="locked">{{label}}</label></div>
        <textarea class="eg-gap" v-model="row.note" :disabled="locked" aria-label="访谈笔记" rows="3" placeholder="上次跑了多少条？怎么核对？哪里出错？损失多少时间？现有脚本解决了什么？"></textarea>
        <button class="text-btn eg-err" :disabled="locked" @click="remove(row)">删除这条记录</button>
      </details>
      <p v-if="warning" role="alert" class="eg-gap eg-warn">{{warning}}</p>
      <div class="eg-flex eg-gap">
        <button class="btn primary" :disabled="locked" @click="add">＋ 新增访谈</button>
        <button class="btn" :disabled="locked" @click="download">导出匿名笔记</button>
      </div>
    </section>

    <section class="eg-panel">
      <div class="between">
        <h2>相关讨论 · {{cases.length}} 条</h2>
        <div class="eg-flex">
          <select v-model="priority" aria-label="优先级"><option>优先阅读</option><option>全部讨论</option></select>
          <select v-model="topic" aria-label="场景" @change="priority='全部讨论'"><option value="">全部场景</option><option v-for="item in groups(cases.map(n=>n.topic))" :key="item">{{item}}</option></select>
          <small>{{shown.length}} 条</small>
        </div>
      </div>
      <p class="eg-caption eg-gap">仅作研究线索。优先看近期案例，不在旧帖或缺陷报告中投放广告。</p>
      <details class="eg-row" v-for="x in shown" :key="x.url">
        <summary><small>{{x.date}} · {{x.topic}} · {{x.url.includes('reddit.com')?'Reddit':'GitHub'}}</small>　{{x.note}}</summary>
        <p lang="en">{{x.question}}</p>
        <div class="eg-flex eg-gap">
          <a :href="sourceUrl(x.url)" target="_blank" rel="noopener noreferrer">查看原文 ↗</a>
          <CopyText class="text-btn" :value="x.question">复制英文问题</CopyText>
        </div>
      </details>
      <p v-if="!shown.length" class="eg-gap">当前组合没有记录，请选全部讨论。</p>
      <details class="eg-row eg-gap">
        <summary>近 7 天自动匹配 · 待核实 {{matches.length}} 条（最多显示 15 条）</summary>
        <p v-for="n in matches" :key="n.url"><a :href="sourceUrl(n.url)" target="_blank" rel="noopener noreferrer">{{bjTime(n.published).slice(0,10)}} · {{n.title}} ↗</a></p>
      </details>
    </section>
  </div>
</template>
<style scoped>
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:right;padding:10px 8px;border-bottom:1px solid var(--edge)}
th:first-child,td:first-child{text-align:left}
th{color:var(--mute);font-weight:500;background:var(--wash)}
progress{width:100%;height:6px;accent-color:var(--green)}
label{font-size:13px;display:flex;align-items:center;gap:4px}
@container engage (max-width:770px){
  .engagement .v-track{grid-template-columns:repeat(2,minmax(0,1fr))}
  .v-track>div:last-child{grid-column:1/-1}
  table,tbody{display:block}
  thead{display:none}
  tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;padding-block:10px;border-top:1px solid var(--edge)}
  td{border:none;text-align:left;padding:0}
  td:first-child{grid-column:1/-1;font-weight:600;color:var(--green)}
  td:not(:first-child):before{content:attr(data-label);display:block;color:var(--mute);font-size:12px}
}
</style>
