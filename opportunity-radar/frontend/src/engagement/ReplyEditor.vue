<script setup lang="ts">
import { nextTick, onDeactivated, ref } from 'vue'
import type { Change, ReplyInbox, Thread } from './inbox'
import { explain } from '../api'
import { domain, domainNames } from '../domains'
import { privateText } from './follow'

const props = defineProps<{inbox:ReplyInbox}>()
const emit = defineEmits<{ saved:[id:string] }>()
const dialog = ref<HTMLDialogElement>()
const current = ref<Thread>()
const mode = ref<'add'|'continue'|'extend'>('add')
const title = {add:'跟踪新讨论', continue:'记录我的追问', extend:'调整跟踪截止日'}
const day = ref(''), until = ref(''), url = ref(''), topic = ref(''), note = ref('')
const error = ref('')
const category = ref('未分类')
const {data, busy, change} = props.inbox

async function open(action:typeof mode.value, item?:Thread) {
  if (!data.value) return
  mode.value = action
  current.value = item
  category.value = domain.value === 'all' ? '未分类' : domain.value
  error.value = url.value = topic.value = note.value = ''
  day.value = data.value.today
  const start = item && item.until > day.value ? item.until : day.value
  until.value = new Date(Date.parse(start) + 7*86400000).toISOString().slice(0,10)
  await nextTick()
  dialog.value?.showModal()
  dialog.value?.querySelector<HTMLInputElement>('input')?.focus()
}
defineExpose({open})
onDeactivated(() => dialog.value?.close())

async function save() {
  if (!data.value || busy.value) return
  error.value = ''
  if (privateText(topic.value + note.value)) {
    error.value='请从主题或备注中移除链接、联系方式或敏感内容。'
    return
  }
  const id = current.value?.id || ''
  const before = new Set(data.value.threads.map(t => t.id))
  const entry = {url:url.value.trim(),day:day.value}
  const action:Change = mode.value==='add'
    ? {action:'add', ...entry, topic:topic.value.trim(), until:until.value, domain:category.value}
    : mode.value==='continue' ? {action:'continue', id, ...entry, note:note.value.trim()}
    : {action:'extend', id, until:until.value}
  try {
    const result = await change(action)
    const saved = result.threads.find(t=>t.comment_url===entry.url) || result.threads.find(t=>!before.has(t.id))
    dialog.value?.close()
    emit('saved', id || saved?.id || '')
  } catch (cause) { error.value = explain(cause) }
}
</script>
<template>
  <dialog ref="dialog" class="eg-dialog" aria-labelledby="reply-form-title" @cancel="busy && $event.preventDefault()">
    <form @submit.prevent="save" autocomplete="off">
      <div class="between">
        <h2 id="reply-form-title">{{title[mode]}}</h2>
        <button type="button" class="text-btn" :disabled="!!busy" @click="dialog?.close()">取消</button>
      </div>
      <p class="eg-caption" v-if="current">{{current.topic}}</p>
      <label v-if="mode==='add'">讨论主题<input required maxlength="120" v-model="topic" placeholder="例如，批量导出后怎样排查漏片"></label>
      <template v-if="mode!=='extend'">
        <label>我在 Reddit 发布的评论永久链接
          <input required maxlength="2048" type="url" v-model="url" placeholder="https://www.reddit.com/r/…/comments/…/comment/…/">
        </label>
        <p class="eg-caption">打开自己的评论后复制地址栏链接。分享短链 /s/ 需要先在浏览器里打开。{{mode==='continue'?'请填写当前讨论下自己发布的后续评论。':''}}</p>
        <label v-if="mode==='add'">讨论领域<select v-model="category"><option v-for="d of domainNames" :key="d" :value="d">{{d}}</option></select></label>
        <label>回复日期<input type="date" v-model="day" required :max="data?.today" :min="current?.posted_day_bjt"></label>
        <label v-if="mode==='continue'">追问要点（可选）<textarea v-model="note" rows="2" maxlength="300" placeholder="用自己的话简述，不记录账号和联系方式"></textarea></label>
      </template>
      <label v-if="mode!=='continue'">跟踪至（含当日）<input type="date" v-model="until" required :min="data?.today"></label>
      <p class="eg-caption">{{mode==='continue'?'仅登记已发布的追问，不会自动发帖或延长跟踪期。':'保存后纳入本机每日公开回复核查，可随时暂停。'}}</p>
      <div v-if="error" role="alert" class="error">{{error}}</div>
      <button class="btn primary" :disabled="!!busy">{{busy?'正在保存…':mode==='extend'?'保存并恢复跟踪':'保存到本机'}}</button>
    </form>
  </dialog>
</template>
<style scoped>
form{display:grid;gap:12px;grid-template-columns:minmax(0,1fr)}
label{font-size:13px;font-weight:600}
input,textarea{display:block;width:100%;font-weight:400;margin-top:5px}
.eg-caption{overflow-wrap:anywhere}
</style>
