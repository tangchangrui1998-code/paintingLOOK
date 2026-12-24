<script setup lang="ts">
import { computed, nextTick, onDeactivated, ref } from 'vue'
import type { Change, ReplyInbox, Thread } from './inbox'
import { explain } from '../api'
import Glyph from '../components/Glyph.vue'
import { domain, domainNames } from '../domains'
import { privateText, validDate } from './follow'
import { commentLink } from './commentLink'

const props = defineProps<{inbox:ReplyInbox; scope:string}>()
const emit = defineEmits<{ saved:[id:string] }>()
const dialog = ref<HTMLDialogElement>()
const current = ref<Thread>()
const mode = ref<'add'|'continue'|'extend'>('add')
const title = {add:'跟踪新讨论', continue:'记录我的追问', extend:'调整跟踪截止日'}
const day = ref(''), until = ref(''), url = ref(''), topic = ref(''), note = ref('')
const error = ref('')
const category = ref('未分类')
const submitted = ref(false), checkLink = ref(false), dirty = ref(false)
const {data, busy, change} = props.inbox
const renew = ref(false)
const expired = computed(()=>mode.value==='continue' && current.value && !current.value.paused &&
  current.value.until < (data.value?.today || '') && !['locked','deleted'].includes(current.value.checks[0]?.status))
const extending = computed(()=>expired.value && renew.value)
const categories = computed(()=>Array.from(new Set([...domainNames.value, category.value, '未分类'])))
const link = computed(()=>commentLink(url.value, data.value?.threads || [], current.value))
const submitLabel = computed(()=>extending.value ? '保存并续期' : mode.value!=='extend' ? '保存到本机'
  : current.value?.active ? '保存期限' : '保存并恢复跟踪')
const issues = computed(()=>{
  const today = data.value?.today || ''
  const privacy = '请移除链接、联系方式或敏感内容。'
  const fields:Record<string,string> = {}
  if (mode.value==='add') {
    if (!topic.value.trim()) fields.topic = '请填写讨论主题。'
    else if (privateText(topic.value)) fields.topic = privacy
  }
  if (mode.value!=='extend') {
    if (link.value.error) fields.url = link.value.error
    if (!validDate(day.value)) fields.day = '请填写回复日期。'
    else if (day.value>today) fields.day = '回复日期不能晚于今天。'
    else if (current.value && day.value<current.value.posted_day_bjt)
      fields.day = current.value.kind==='post' ? '不能早于发帖日期。' : '不能早于最初的回复日期。'
  }
  if (mode.value!=='continue' || extending.value) {
    if (!validDate(until.value)) fields.until = '请填写截止日期。'
    else if (until.value<today) fields.until = '截止日不能早于今天。'
  }
  if (mode.value==='continue' && privateText(note.value)) fields.note = privacy
  return fields
})
const linkError = computed(()=>(submitted.value || (checkLink.value && url.value)) && issues.value.url)

async function open(action:typeof mode.value, item?:Thread) {
  if (!data.value || busy.value || dialog.value?.open) return
  mode.value = action
  renew.value = false
  current.value = item
  category.value = props.scope || (domain.value === 'all' ? '未分类' : domain.value)
  error.value = url.value = topic.value = note.value = ''
  submitted.value = checkLink.value = dirty.value = false
  day.value = data.value.today
  const start = item && item.until > day.value ? item.until : day.value
  until.value = new Date(Date.parse(start) + 7*86400000).toISOString().slice(0,10)
  await nextTick()
  dialog.value?.showModal()
  dialog.value?.querySelector('fieldset')?.scrollTo(0,0)
  dialog.value?.querySelector<HTMLInputElement>('input')?.focus()
}
defineExpose({open})
onDeactivated(() => dialog.value?.close())

function close() {
  if (!busy.value) dialog.value?.close()
}
async function save() {
  if (!data.value || busy.value) return
  submitted.value = true
  error.value = ''
  const first = Object.keys(issues.value)[0]
  if (first) {
    await nextTick()
    const invalid = dialog.value?.querySelector<HTMLElement>('#reply-'+first)
    invalid?.focus()
    invalid?.scrollIntoView({block:'center'})
    return
  }
  const id = current.value?.id || ''
  const entry = {url:link.value.url,day:day.value}
  const action:Change = mode.value==='add'
    ? {action:'add', ...entry, topic:topic.value.trim(), until:until.value, domain:category.value}
    : mode.value==='continue' ? {action:'continue', id, ...entry, note:note.value.trim(),
                                ...(extending.value ? {until:until.value} : {})}
    : {action:'extend', id, until:until.value}
  try {
    const result = await change(action)
    const savedId = id || result.threads.find(t=>t.comment_url===entry.url)?.id
    await nextTick()
    close()
    emit('saved', savedId || '')
  } catch (cause) { error.value = explain(cause) }
}
</script>

<template>
  <dialog ref="dialog" class="reply-dialog" aria-labelledby="reply-form-title"
    @cancel.prevent="close" @click.self="!dirty && close()">
    <form @submit.prevent="save" @input="dirty=true;error=''" autocomplete="off" novalidate>
      <header>
        <span class="symbol"><Glyph :name="mode==='extend'?'calendar':'chat'"/></span>
        <h2 id="reply-form-title">{{title[mode]}}</h2>
        <button type="button" class="icon-button" aria-label="关闭" :disabled="!!busy" @click="close"><Glyph name="close"/></button>
      </header>
      <fieldset :disabled="!!busy">
        <div class="fields">
          <p v-if="current" class="context">{{current.topic}}<span v-if="mode==='extend'">原截止日 {{current.until}}</span></p>
          <div v-if="mode==='add'" class="control">
            <label for="reply-topic">讨论主题</label>
            <input id="reply-topic" required maxlength="120" v-model="topic" placeholder="例如，批量导出后怎样排查漏片"
              :aria-invalid="submitted && !!issues.topic" aria-describedby="topic-hint">
            <p v-if="submitted && issues.topic" class="problem" id="topic-hint">{{issues.topic}}</p>
          </div>
          <div v-if="mode!=='extend'" class="control">
            <label for="reply-url">{{mode==='add'?'我的 Reddit 评论永久链接':'我的追问永久链接'}}</label>
            <input id="reply-url" required maxlength="2048" type="url" v-model="url" spellcheck="false"
              @paste="checkLink=true" @blur="checkLink=true" :aria-invalid="!!linkError" aria-describedby="link-hint"
              placeholder="https://www.reddit.com/r/…/comments/…">
            <p id="link-hint" aria-live="polite" :class="{problem:linkError}">
              <template v-if="linkError">{{linkError}}
                <a v-if="link.share" :href="link.share" target="_blank" rel="noopener noreferrer">打开短链 <Glyph name="open"/></a>
              </template>
              <template v-else-if="link.url">已识别 r/{{link.url.split('/')[4]}} 的评论，请确认是你发布的。</template>
              <template v-else>{{mode==='add'?'打开自己的评论，复制浏览器地址栏中的完整链接。':'请使用当前帖子下，你已发布的追问链接。'}}</template>
            </p>
          </div>
          <fieldset v-if="mode==='add'" class="domains">
            <legend>讨论领域</legend>
            <div class="choices">
              <label v-for="d in categories" :key="d">
                <input type="radio" name="reply-domain" :value="d" v-model="category">
                <span>{{d}}<Glyph v-if="category===d" name="check"/></span>
              </label>
            </div>
          </fieldset>
          <div v-if="mode==='continue' && current && !current.active">
            <p v-if="expired">跟踪已于 {{current.until}} 到期。仅保存追问不会恢复每日核查。</p>
            <p v-else>{{current.paused?'跟踪已暂停':'讨论已结束'}}，保存追问后仍不纳入每日核查。</p>
            <label v-if="expired" class="renew"><input type="checkbox" v-model="renew">续期并恢复每日核查</label>
          </div>
          <div class="dates">
            <div v-if="mode!=='extend'" class="control">
              <label for="reply-day">{{mode==='add'?'回复日期':'追问日期'}}</label>
              <input id="reply-day" type="date" v-model="day" required :max="data?.today" :min="current?.posted_day_bjt"
                :aria-invalid="submitted && !!issues.day" aria-describedby="day-hint">
              <p v-if="submitted && issues.day" id="day-hint" class="problem">{{issues.day}}</p>
            </div>
            <div v-if="mode!=='continue' || extending" class="control">
              <label for="reply-until">跟踪至<span>（含当日）</span></label>
              <input id="reply-until" type="date" v-model="until" required :min="data?.today"
                :aria-invalid="submitted && !!issues.until" aria-describedby="until-hint">
              <p v-if="submitted && issues.until" id="until-hint" class="problem">{{issues.until}}</p>
            </div>
          </div>
          <div v-if="mode==='continue'" class="control">
            <label for="reply-note">追问要点<span>（可选）</span></label>
            <textarea id="reply-note" v-model="note" rows="2" maxlength="300" placeholder="用自己的话简述，不记录账号和联系方式"
              :aria-invalid="submitted && !!issues.note" aria-describedby="note-hint"></textarea>
            <p v-if="submitted && issues.note" id="note-hint" class="problem">{{issues.note}}</p>
          </div>
        </div>
      </fieldset>
      <footer>
        <p v-if="error" role="alert" class="problem">{{error}}</p>
        <div class="dialog-actions">
          <p><Glyph name="clock"/>{{mode==='continue' && !extending?'仅记录，不发帖或延期':'每天 09:00 核查 · 北京时间'}}</p>
          <button type="button" class="btn" :disabled="!!busy" @click="close">取消</button>
          <button class="btn primary" :disabled="!!busy">{{busy?'正在保存…':submitLabel}}</button>
        </div>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
:global(html:has(dialog.reply-dialog[open])){overflow:hidden}
.reply-dialog{
  --pad:24px;--gap:18px;--limit:calc(100dvh - 32px);
  width:min(566px,calc(100% - 32px));max-width:none;max-height:var(--limit);padding:0;
  color:var(--ink);border:0;border-radius:16px;box-shadow:0 22px 80px #0c302f38;overflow:hidden
}
.reply-dialog::backdrop{background:#0b262975}
form{display:grid;grid-template-rows:auto minmax(0,1fr) auto;grid-template-columns:minmax(0,1fr);max-height:var(--limit)}
header,.dialog-actions,.dialog-actions p,.symbol,.choices span{display:flex;align-items:center}
header{gap:10px;border-bottom:1px solid var(--edge);padding:16px var(--pad)}
.symbol{width:34px;height:34px;justify-content:center;border-radius:10px;background:#e7f5ef;color:var(--green)}
.icon-button{margin-left:auto;color:var(--mute);width:34px;height:34px;margin-right:-6px}
fieldset,legend{margin:0;border:0;padding:0;min-width:0}
form>fieldset{min-height:0;overflow:auto;overscroll-behavior:contain}
.fields{display:grid;grid-template-columns:minmax(0,1fr);gap:var(--gap);padding:20px var(--pad) 22px}
p{font-size:12px;color:var(--mute);overflow-wrap:anywhere}
.context{background:var(--wash);padding:10px 12px;border-radius:8px;color:var(--ink);font-size:14px}
.context span{display:block;font-size:12px;color:var(--mute);margin-top:4px}
.control{display:grid;grid-template-columns:minmax(0,1fr);gap:6px}
.control label,legend{font-size:13px;font-weight:600}
.control label span{font-weight:400;color:var(--mute)}
.control input{width:100%;height:40px}
.renew{display:flex;align-items:center;gap:8px;margin-top:6px}
.renew input{width:16px;height:16px;min-height:0;accent-color:var(--green)}
.control :is(input,textarea){font-size:14px}
.control :is(input,textarea)::placeholder{color:#788781;font-size:13px}
.control [aria-invalid=true]{border-color:#c4674b;outline-color:#c4674b}
.problem{color:#a43f28}
.problem a{display:inline-flex;align-items:center;gap:3px;font-weight:600;text-decoration:underline;white-space:nowrap}
.problem .glyph{width:13px;height:13px}
.choices{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:7px}
.choices label{position:relative;cursor:pointer}
.choices input[type=radio]{position:absolute;inset:0;margin:0;width:100%;height:100%;min-height:0;opacity:0;cursor:inherit}
.choices span{
  justify-content:center;min-height:38px;border-radius:8px;border:1px solid #d7e1dc;
  color:#425951;background:#fff;font-size:13px;gap:4px
}
.choices .glyph{width:14px;height:14px;stroke-width:2.5}
.choices input:enabled:hover+span{border-color:#8bb3a7}
.choices input:checked+span{border-color:#28826b;background:#eaf7f1;color:var(--green);font-weight:600}
.choices input:focus-visible+span{outline:2px solid #54ae97;outline-offset:2px}
.dates{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(156px,100%),1fr));align-items:start;gap:14px}
footer{border-top:1px solid var(--edge);padding:15px var(--pad)}
footer .problem{margin-bottom:10px;max-height:15dvh;overflow:auto}
.dialog-actions{gap:10px}
.dialog-actions p{gap:5px;margin-right:auto}
.dialog-actions .glyph{width:15px;height:15px}
.dialog-actions .btn{min-height:40px;padding:8px 18px}
@media(max-width:520px){
  .reply-dialog{--pad:16px;--gap:15px;--limit:calc(100dvh - 20px);width:calc(100% - 20px)}
  header,footer{padding-block:12px}
  .fields{padding-block:16px}
  .choices{grid-template-columns:repeat(2,minmax(0,1fr))}
  .choices span{min-height:40px}
  .dialog-actions{display:grid;grid-template-columns:1fr 2fr;gap:8px}
  .dialog-actions p{grid-column:1/-1}
  .dialog-actions .btn{padding-inline:8px}
}
@media(max-height:600px){
  .reply-dialog{--gap:12px}
  header,footer{padding-block:10px}
  .fields{padding-block:12px}
}
</style>
