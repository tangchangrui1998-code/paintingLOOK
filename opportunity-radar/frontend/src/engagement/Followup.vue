<script setup lang="ts">
import { computed, nextTick, onActivated, onDeactivated, onMounted, onUnmounted, ref } from 'vue'
import CopyText from './CopyText.vue'
import { notebook, revealTicket, useNotice } from './shared'
import { labels, closed, open, seed, rehearsal, validate, validDate, promptFor, suggestion, privateText, type Follow } from './follow'

const {records, warning, locked, commit} = notebook<Follow[]>('radar.reelpreflight.followup.v1', [seed],
  rows => Array.isArray(rows) && rows.every(validate) && new Set(rows.map(x=>x.id)).size === rows.length)
const examples = ref(rehearsal())
const demo = ref(false)
const now = ref(Date.now())
const today = computed(() => demo.value ? '2026-12-21' : new Date(now.value + 8*3600e3).toISOString().slice(0,10))
const selected = ref('')
const queue = ref<HTMLElement>()
const list = computed(() => demo.value ? examples.value : records.value)
const {flash, notice} = useNotice()
const groupLabels = {all:'全部', open:'待办', wait:'等待', closed:'结束'}
const filter = ref<keyof typeof groupLabels>('all')
const groups = computed(() => ({
  all:list.value, open:list.value.filter(open), wait:list.value.filter(x=>x.action==='wait'), closed:list.value.filter(closed),
}))
const dueNow = (x: Follow) => x.action==='deliver' && !!x.due && x.due <= today.value
const rank = (x: Follow) => dueNow(x) ? 0 : x.action==='clarify' ? 1 : x.action==='deliver' ? 2 : x.action==='wait' ? 3 : 4
const shown = computed(() => [...groups.value[filter.value]].sort((a,b)=>rank(a)-rank(b)||(a.due||'z').localeCompare(b.due||'z')))
const current = computed(() => shown.value.find(row=>row.id===selected.value) || shown.value[0])
const summary = computed(() => {
  if (demo.value) return '虚构笔记，修改只保留到本页关闭。'
  const pending = groups.value.open.length
  const due = groups.value.open.filter(dueNow).length
  if (!pending) return '今天没有待处理的事项。'
  return (due?'先处理 '+due+' 条到期承诺。':'今天没有到期承诺。')+(pending>due?'还有 '+(pending-due)+' 条待办。':'')
})
function timing(x: Follow) {
  if (x.action!=='deliver') return ''
  if (!x.due) return '日期未定'
  return x.due===today.value?'今天到期':(x.due<today.value?'已逾期 · ':'到期 ')+x.due
}
function changeMode(value: boolean, reset = false) {
  if (reset) examples.value = rehearsal()
  demo.value = value
  selected.value = ''
  filter.value = 'all'
}
revealTicket(queue, current, '[aria-current=true]')
function apply(rows: Follow[]) {
  if (!rows.every(validate)) throw Error('请检查主题、笔记、下一步和日期。')
  if (demo.value) examples.value = rows
  else commit(rows)
}
function finish(remove = false) {
  const x = current.value
  if (!x || (!remove && closed(x))) return
  if (remove && !confirm('删除这条记录？删除后不能恢复。')) return
  const rows = remove ? list.value.filter(r => r.id!==x.id) : list.value.map(r => r.id!==x.id ? r : {
    ...x, action:'close' as const, due:'', draft:'', next:'已完成 · '+today.value+(x.due?' ｜ 原承诺日期 '+x.due:'')
  })
  try {
    apply(rows)
    selected.value = ''
    flash(remove ? '已删除' : '已标为完成，未发送消息')
  } catch (e) { warning.value = (e as Error).message }
}
const editor = ref<HTMLDialogElement>()
const manual = ref<HTMLDialogElement>()
const toCopy = ref('')
const editing = ref<Follow>()
const assist = ref(false)
const response = ref('')
const hint = ref('')
const error = ref('')
async function edit(row?: Follow, ai = false) {
  if (row?.action==='stop') return
  editing.value = row ? {...row} : {id:'',title:'',note:'',action:'clarify',noted:today.value,due:'',why:'',next:'',draft:''}
  assist.value = ai
  response.value = hint.value = error.value = ''
  await nextTick()
  editor.value?.showModal()
  editor.value?.querySelector<HTMLElement>(ai ? '#ask' : '#title')?.focus()
}
function resetSuggestion() {
  response.value = hint.value = ''
}
async function ask() {
  const x = editing.value
  if (!x) return
  if (!validDate(x.noted)) { hint.value = '请先确认这条笔记的日期。'; return }
  if (!x.note.trim() || privateText(x.note)) { hint.value = '先写去掉链接、联系方式和敏感内容的匿名笔记。'; return }
  const instruction = promptFor(x.note.trim(),x.noted,today.value)
  try {
    await navigator.clipboard.writeText(instruction)
    hint.value = '已复制，未提交。检查后手动交给 Codex。'
  } catch {
    toCopy.value = instruction
    await nextTick()
    manual.value?.showModal()
    manual.value?.querySelector('textarea')?.select()
  }
}
function parse() {
  try {
    const x = editing.value
    if (!x?.note.trim()) throw Error()
    Object.assign(x,suggestion(response.value.trim(),x.noted))
    hint.value = '已填入，尚未保存。核对行动、日期和草稿，明确退出请选择“不再联系”。'
    editor.value?.querySelector('select')?.focus()
  } catch {
    hint.value = '建议无法使用。请核对笔记、JSON 字段、日期或隐私信息，原表单未更改。'
  }
}
function save() {
  const x = editing.value
  if (!x) return
  const record = {
    ...x, id:x.id || crypto.randomUUID?.() || crypto.getRandomValues(new Uint32Array(4)).join('-'), title:x.title.trim(), note:x.note.trim(), why:x.why.trim(),
    due:x.action==='deliver' ? x.due : '', draft:open(x) ? x.draft.trim() : '',
    next:x.action==='stop' ? '停止联系。' : x.action==='close' ? '已结束。' : x.next.trim(),
  }
  if ([record.title, record.note, record.why, record.next, record.draft].some(privateText)) {
    error.value = '请先移除链接、联系方式、路径或疑似凭据信息。'
    return
  }
  try {
    apply(x.id ? list.value.map(r=>r.id===record.id ? record : r) : [record,...list.value])
    editor.value?.close()
    selected.value = record.id
    filter.value = 'all'
    flash(demo.value?'只更改了虚构演练':'已保存至本机，未发送')
  } catch (e) { error.value = (e as Error).message }
}
function refreshDay() { now.value = Date.now() }
let timer: number | undefined
function resume() {
  if (timer!==undefined) return
  refreshDay()
  timer=window.setInterval(refreshDay,60000)
  window.addEventListener('focus',refreshDay)
  document.addEventListener('visibilitychange',refreshDay)
}
function pause() {
  window.clearInterval(timer)
  timer=undefined
  window.removeEventListener('focus',refreshDay)
  document.removeEventListener('visibilitychange',refreshDay)
}
onMounted(resume)
onActivated(resume)
onDeactivated(pause)
onUnmounted(pause)
</script>
<template>
  <div class="engagement">
    <div class="eg-stack">
      <section class="between eg-panel top">
        <div><small id="day">{{demo?'演练日':'北京时间'}} · {{today}}</small><h2>{{summary}}</h2></div>
        <button id="add" class="btn primary" :disabled="locked&&!demo" @click="edit()">{{demo?'＋ 加练一条':'＋ 记一条'}}</button>
      </section>
      <div id="warning" role="alert" v-if="warning && !demo" class="eg-warn">{{warning}}</div>
      <div class="between">
        <div role="group" aria-label="工作区" class="modes">
          <button id="mine" :aria-pressed="!demo" @click="changeMode(false)">跟进笔记</button>
          <button id="demo" :aria-pressed="demo" @click="changeMode(true)">虚构演练</button>
        </div>
        <div id="filters" role="group" aria-label="筛选" class="filters">
          <button v-for="(label,key) in groupLabels" :key="key" :aria-pressed="filter===key"
            @click="filter=key;selected=''">{{label}} {{groups[key].length}}</button>
        </div>
      </div>

      <div v-if="current" class="eg-split">
        <div id="queue" ref="queue" class="surface eg-list" aria-label="跟进清单">
          <button class="item eg-ticket" v-for="x in shown" :key="x.id" :aria-current="current.id===x.id" @click="selected=x.id">
            <span class="between"><span :class="['badge',x.action]">{{labels[x.action]}}</span><small :class="{error:x.due && x.due<today}">{{timing(x)}}</small></span>
            <strong>{{x.title}}</strong>
            <span class="eg-snippet">{{x.next}}</span>
          </button>
        </div>
        <article id="detail" class="eg-panel">
          <div class="between">
            <div class="eg-flex"><span id="status" :class="['badge',current.action]">{{labels[current.action]}}</span>
              <small id="dueText" :class="{error:current.due && current.due<today}">{{timing(current)}}</small>
            </div>
            <small id="origin">{{demo?'虚构案例 · 不计入实际跟进':current.id==='start'?'自用准备 · 不计作触达':'记录于 '+current.noted}}</small>
          </div>
          <h2 id="subject" class="eg-gap">{{current.title}}</h2>
          <section class="eg-gap"><small>我的笔记</small><p class="eg-break" id="noteText">{{current.note}}</p></section>
          <section class="eg-soft eg-gap"><small>下一步</small><h3 id="nextText">{{current.next}}</h3><p class="eg-caption" id="whyText">{{current.why}}</p></section>
          <section id="draftBox" class="eg-gap" v-if="open(current)&&current.draft">
            <div class="between"><small>英文草稿 · 未发送</small><CopyText id="copy" class="text-btn" :value="current.draft">复制草稿</CopyText></div>
            <p class="eg-break" lang="en" id="draftText">{{current.draft}}</p>
          </section>
          <div class="eg-flex eg-gap follow-actions">
            <button id="edit" v-if="current.action!=='stop'" class="btn" @click="edit(current)">编辑</button>
            <button id="assist" v-if="!closed(current)" class="text-btn" @click="edit(current,true)">用 Codex 整理</button>
            <button id="remove" class="text-btn eg-err" @click="finish(true)">删除</button>
            <button id="done" v-if="!closed(current)" class="btn primary" @click="finish()">{{current.id==='start'?'完成准备':'标为完成'}}</button>
          </div>
        </article>
      </div>
      <div v-else class="eg-panel eg-body">
        <h3>这里暂时没有记录</h3><p>可以换个筛选条件，或用虚构案例试一遍。</p>
        <button id="reset" class="btn" @click="changeMode(demo)">查看全部</button>
      </div>
      <div class="between">
        <small>{{demo?'演练与实际记录分开，刷新即复原。':'仅本浏览器保存 · 打开页面时提醒 · 不自动联系任何人'}}</small>
        <button v-if="demo" id="restart" class="text-btn" @click="changeMode(true,true)">重置演练</button>
        <a class="text-btn" href="#outreach">返回获客中心 →</a>
      </div>
      <div v-if="notice" class="eg-soft" role="status">{{notice}}</div>

      <dialog id="editor" class="eg-dialog" ref="editor" aria-labelledby="modalTitle" @close="editing=undefined">
        <form id="form" v-if="editing" autocomplete="off" @submit.prevent="save">
          <div class="between">
            <h2 id="modalTitle">{{demo?'演练 · ':''}}{{editing.id?'编辑跟进':'记一条'}}</h2>
            <button type="button" id="cancel" class="text-btn" @click="editor?.close()">取消</button>
          </div>
          <p class="eg-caption">只写自己的匿名摘要。不要粘贴第三方原文、私信、姓名、联系方式、路径或密钥。</p>
          <div class="eg-fields">
            <label>主题<input id="title" v-model="editing.title" required maxlength="60" placeholder="例如，确认 CSV 能否打开"></label>
            <label>笔记日期<input id="noted" type="date" required v-model="editing.noted" min="1900-01-01" max="9999-12-31" @input="resetSuggestion"></label>
          </div>
          <label>我的笔记<textarea id="note" required v-model="editing.note" rows="3" maxlength="800" placeholder="我答应周五前核对示例文件。对方没有要求其他资料。" @input="resetSuggestion"></textarea></label>
          <details v-show="!closed(editing)" id="ai" class="eg-soft" :open="assist">
            <summary>用 Codex 整理这条笔记</summary>
            <p class="eg-caption">可选。确认有权分享匿名笔记后，自行复制指令并提交给 Codex，再把返回的 JSON 填到下方。系统不会自动提交。</p>
            <button id="ask" class="btn" type="button" @click="ask">复制指令和这条笔记</button>
            <textarea id="response" v-model="response" maxlength="2500" aria-label="Codex 返回的 JSON" placeholder="粘贴 Codex 返回的 JSON" rows="2"></textarea>
            <button id="parse" class="btn" type="button" @click="parse">填入建议，保存前核对</button>
            <p id="aiHint" role="status" class="eg-caption">{{hint}}</p>
          </details>
          <div class="eg-fields">
            <label>处理方式<select id="action" v-model="editing.action">
              <option v-for="(label,key) in labels" :key="key" :value="key">{{label}}</option>
            </select></label>
            <label id="dueField" v-show="editing.action==='deliver'">承诺日期（未定可留空）<input id="due" type="date" min="1900-01-01" max="9999-12-31" v-model="editing.due" :disabled="editing.action!=='deliver'"></label>
          </div>
          <label>判断依据（可选）<input id="why" maxlength="200" v-model="editing.why"></label>
          <label v-show="!closed(editing)">下一步<input id="next" :required="!closed(editing)" maxlength="200" v-model="editing.next" placeholder="例如，先检查虚构样例能否正确导出"></label>
          <label id="draftField" v-show="open(editing)">英文草稿（可选）<textarea id="draft" rows="3" maxlength="800" lang="en" v-model="editing.draft"></textarea></label>
          <div class="between">
            <small>{{closed(editing)?'保存后撤销待办和草稿。':editing.action==='wait'?'不设提醒，保存后移除草稿。':demo?'仅演练，不写入本机记录。':'仅保存在当前浏览器，不会发送。'}}</small>
            <button class="btn primary" type="submit">确认保存</button>
          </div>
          <p v-if="error" id="error" role="alert" class="error">{{error}}</p>
        </form>
      </dialog>
      <dialog class="eg-dialog" ref="manual" aria-label="手动复制" @close="toCopy=''">
        <p>请选中并手动复制</p>
        <textarea :value="toCopy" readonly rows="7" aria-label="待复制内容"></textarea>
        <button class="btn" @click="manual?.close()">关闭</button>
      </dialog>
    </div>
  </div>
</template>
<style scoped>
.eg-list{top:calc(var(--bar) + 55px)}
.top h2{margin-top:4px}
.modes,.filters{display:flex;gap:3px;flex-wrap:wrap;font-size:13px}
.modes{border-radius:10px;background:#e4ede8;padding:4px}
.modes button,.filters button{padding:6px 10px;border-radius:7px;color:var(--mute)}
.modes [aria-pressed=true]{background:white;box-shadow:0 1px 3px #12312917;color:var(--green)}
.filters [aria-pressed=true]{background:#dbf0e5;color:var(--green)}
.deliver{background:#fff1d7;color:#854900}
.clarify{background:#dff4e9;color:#03694e}
.wait{background:#eaf0fe;color:#345d97}
#nextText,#noteText,#draftText,.eg-caption{margin-top:6px}
.follow-actions{border-top:1px solid var(--edge);padding-top:16px}
#done{margin-left:auto}
form{display:grid;gap:12px;grid-template-columns:minmax(0,1fr)}
.eg-fields{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
label{display:block;font-size:13px;font-weight:600;min-width:0}
input,textarea,select{display:block;width:100%;font-weight:400;margin-top:4px}
details>*+*{margin-top:8px}
@container engage (max-width:580px){
  .eg-fields{grid-template-columns:minmax(0,1fr)}
  .filters button{padding:5px 8px;font-size:12px}
  #done{margin-left:0}
}
</style>
