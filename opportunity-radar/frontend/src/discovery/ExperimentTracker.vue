<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onDeactivated, ref } from 'vue'
import { editExperiment, type Experiment } from './experiments'
import { metrics, decisions, completion, total, validDay, validPlan, type ExperimentPlan } from './experimentPlan'

const props = defineProps<{ row:Experiment; day:string; locked:boolean }>()
const emit = defineEmits<{ persisted:[ok:boolean] }>()
const plan = computed(() => props.row.plan)
const dialog = ref<HTMLDialogElement>()
const mode = ref<'plan'|'entry'|'review'>('plan')
const metric = ref<ExperimentPlan['metric']>(metrics[0])
const due = ref('')
const target = ref<number|''>('')
const date = ref('')
const count = ref<number|''>('')
const originalDay = ref('')
const note = ref('')
const decision = ref<''|typeof decisions[number]>('')
const failure = ref('')
const existing = computed(() => plan.value?.entries.find(item=>item.date===date.value && item.date!==originalDay.value))
const actions = {plan:'保存计划', entry:'保存进展', review:'保存复盘'} as const

function close() { dialog.value?.close() }
onBeforeUnmount(close)
onDeactivated(close)

async function show(action:typeof mode.value, entry?:ExperimentPlan['entries'][number]) {
  const current = plan.value
  failure.value = ''
  mode.value = action
  metric.value = current?.metric || metrics[0]
  target.value = current?.target ?? ''
  due.value = current?.due || ''
  if (!due.value && validDay(props.day)) {
    const next = new Date(props.day+'T00:00:00Z')
    next.setUTCDate(next.getUTCDate()+7)
    due.value = next.toISOString().slice(0,10)
  }
  originalDay.value = entry?.date || ''
  date.value = entry?.date || props.day
  count.value = entry?.count ?? ''
  note.value = action==='review' ? current?.review?.note || '' : entry?.note || ''
  decision.value = current?.review?.decision || ''
  await nextTick()
  if (dialog.value?.isConnected) dialog.value.showModal()
}

function commit(next?:ExperimentPlan) {
  if (props.locked) return
  const ok = editExperiment(props.row.id,{plan:next})
  emit('persisted',ok)
  if (ok) {
    close()
    failure.value = ''
  } else failure.value = '本机无法保存，请检查笔记状态。'
}

function save() {
  const current = plan.value
  let next:ExperimentPlan
  if (mode.value==='plan') {
    if (current?.review) return
    if (!validDay(due.value)) { failure.value='请选择有效的复盘日期。'; return }
    if (!target.value) { failure.value='目标数量至少为 1。'; return }
    next = {metric:metric.value,target:target.value,due:due.value,entries:current?.entries || []}
  } else if (!current || !validDay(props.day)) {
    failure.value='请连接本机服务后再记录实际结果。'
    return
  } else if (mode.value==='entry') {
    if (current.review || existing.value) return
    if (!validDay(date.value) || date.value>props.day) { failure.value='请填今天或之前的日期。'; return }
    if (count.value==='') { failure.value='请填写实际数量。'; return }
    const entries=current.entries.filter(entry=>entry.date!==originalDay.value)
    entries.push({date:date.value,count:count.value,note:note.value.trim()})
    entries.sort((a,b)=>a.date.localeCompare(b.date))
    next = {...current,entries}
  } else {
    if (!note.value.trim() || !decision.value) { failure.value='请选择结论并写下依据。'; return }
    next = {...current,review:{date:props.day,decision:decision.value,note:note.value.trim()}}
  }
  if (!validPlan(next)) { failure.value='请检查日期、文字和整数数量。'; return }
  commit(next)
}

function removeEntry(day:string) {
  const current=plan.value
  if (current && !current.review && confirm('删除 '+day+' 的进展并重算累计数量？')) {
    commit({...current,entries:current.entries.filter(entry=>entry.date!==day)})
  }
}
function reopen() {
  const current=plan.value
  if (current?.review && confirm('撤回这次复盘结论和依据？计划与每日进展会保留。')) {
    commit({...current,review:undefined})
  }
}
function removePlan() {
  const current=plan.value
  if (current && !current.entries.length && !current.review && confirm('移除尚未记录进展的计划？实验和笔记会保留。')) commit()
}
</script>

<template>
  <section class="tracker" aria-label="验证计划">
    <div v-if="!plan" class="between">
      <small>设定可核实的目标，按天记录进展。</small>
      <button class="text-btn" :disabled="locked" @click="show('plan')">设置验证计划</button>
    </div>
    <template v-else>
      <div class="between">
        <b>{{plan.metric}}　{{total(plan)}} / {{plan.target}}</b>
        <span>完成率 {{completion(plan)}}</span>
      </div>
      <progress :max="plan.target" :value="Math.min(plan.target,total(plan))" :aria-label="plan.metric+'完成进度'"></progress>
      <div class="between">
        <small>计划复盘日 {{plan.due}} · 北京时间</small>
        <span v-if="!plan.review" class="links">
          <button class="text-btn" :disabled="locked" @click="show('plan')">调整计划</button>
          <button v-if="!plan.entries.length" class="text-btn" :disabled="locked" @click="removePlan">移除计划</button>
        </span>
      </div>
      <details v-if="plan.entries.length" class="history">
        <summary>每日进展 · {{plan.entries.length}} 天</summary>
        <div v-for="entry in plan.entries.slice().reverse()" :key="entry.date" class="between entry">
          <span>{{entry.date}}　<b>+{{entry.count}}</b></span>
          <span v-if="!plan.review" class="links">
            <button class="text-btn" :disabled="locked" :aria-label="'更正 '+entry.date+' 的进展'" @click="show('entry',entry)">更正</button>
            <button class="text-btn" :disabled="locked" :aria-label="'删除 '+entry.date+' 的进展'" @click="removeEntry(entry.date)">删除</button>
          </span>
          <p v-if="entry.note">{{entry.note}}</p>
        </div>
      </details>
      <div v-if="plan.review" class="review">
        <b>{{plan.review.decision}}</b>　<small>{{plan.review.date}} 已复盘</small>
        <p>{{plan.review.note}}</p>
        <span class="links">
          <button class="text-btn" :disabled="locked" @click="show('review')">修改复盘</button>
          <button class="text-btn" :disabled="locked" @click="reopen">撤回复盘</button>
        </span>
      </div>
      <div v-else class="links actions">
        <button class="btn primary" :disabled="locked || !validDay(day)" @click="show('entry')">记录进展</button>
        <button class="btn" :disabled="locked || !validDay(day)" @click="show('review')">填写复盘</button>
        <small>{{validDay(day) ? '仅统计手动记录的结果。' : '连接本机服务后可记录结果。'}}</small>
      </div>
    </template>
    <p v-if="failure && !dialog?.open" role="alert" class="error">{{failure}}</p>
    <dialog ref="dialog" aria-labelledby="experiment-editor" @close="failure=''">
      <form @submit.prevent="save" @input="failure=''" autocomplete="off">
        <h3 id="experiment-editor">{{mode==='plan' ? '验证计划' : mode==='entry' ? '每日进展' : '实验复盘'}}</h3>
        <small>{{row.name}}</small>
        <template v-if="mode==='plan'">
          <label>验证指标
            <select v-model="metric" aria-label="验证指标" :disabled="!!plan?.entries.length">
              <option v-for="item in metrics" :key="item">{{item}}</option>
            </select>
          </label>
          <small>{{plan?.entries.length ? '已有进展，不能更换指标。' : '每个实验追踪一个指标。接受试价需与实付订单分开统计。'}}</small>
          <label>目标数量<input v-model.number="target" required type="number" min="1" max="1000000" step="1" inputmode="numeric"/></label>
          <label>计划复盘日期<input v-model="due" required type="date" min="1900-01-01" max="9999-12-31"/></label>
        </template>
        <template v-else-if="mode==='entry'">
          <label>进展日期<input v-model="date" required type="date" min="1900-01-01" :max="day"/></label>
          <small v-if="existing" class="error" role="alert">当日已有记录，请在「每日进展」里更正，或换一个日期。</small>
          <label>当日新增{{metric}}<input v-model.number="count" required type="number" min="0" max="1000000" step="1" inputmode="numeric"/></label>
          <small>每天只计新增，跨天请自行去重。{{originalDay ? '保存会替换原记录。' : ''}}</small>
          <label>进展备注<textarea v-model="note" rows="2" maxlength="200" placeholder="选填，记录匿名依据或反例"></textarea></label>
        </template>
        <template v-else-if="plan">
          <b>{{plan.metric}}　{{total(plan)}} / {{plan.target}}</b>
          <label>复盘结论
            <select v-model="decision" aria-label="复盘结论" required>
              <option value="" disabled>请选择</option>
              <option v-for="item in decisions" :key="item">{{item}}</option>
            </select>
          </label>
          <label>复盘依据<textarea v-model="note" required rows="4" maxlength="800" placeholder="实际结果、反例和下一步"></textarea></label>
          <small>保存后停止提醒，保留进展，不自动更改实验阶段。</small>
        </template>
        <p v-if="failure || locked" role="alert" class="error">{{failure || '请先处理本机笔记冲突。'}}</p>
        <footer class="links">
          <button type="button" class="btn" @click="close">取消</button>
          <button type="submit" class="btn primary" :disabled="locked || (mode==='entry' && !!existing)">{{actions[mode]}}</button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.tracker{margin-top:16px;padding:14px 16px;border:1px solid #d6e9df;border-radius:10px;background:#f3f9f6;font-size:13px;overflow-wrap:anywhere}
.links{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}
.actions,.review,.history{margin-top:12px}
.actions .btn{padding:6px 12px}
progress{width:100%;display:block;accent-color:var(--green);height:10px;margin:7px 0}
summary{color:var(--green);font-weight:550}
summary::after{content:' ＋'}
details[open] summary::after{content:' －'}
.entry,.review{border-top:1px solid #dce6e0;padding-top:9px;margin-top:9px}
p{flex-basis:100%;white-space:pre-line;margin:0}
.review p{margin:5px 0}
dialog{border:0;padding:0;width:min(420px,94vw);max-width:94vw;max-height:90dvh;color:var(--ink);border-radius:14px;font-size:14px}
dialog::backdrop{background:#122e2866}
form,label{display:grid;grid-template-columns:minmax(0,1fr);gap:7px}
form{padding:clamp(16px,4vw,24px);gap:13px}
label{font-size:13px}
input,select,textarea{display:block;background:white;border:1px solid #d4dfd9;width:100%;min-width:0;border-radius:8px;padding:8px 10px;font-size:14px}
textarea{resize:vertical}
footer{justify-content:flex-end;margin-top:5px}
@media(max-width:480px){.tracker{padding:12px}.links{gap:7px 11px}}
</style>
