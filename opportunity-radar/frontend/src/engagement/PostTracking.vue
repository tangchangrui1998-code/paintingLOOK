<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { explain } from '../api'
import Glyph from '../components/Glyph.vue'
import { postLink } from './commentLink'
import { validDate, privateText } from './follow'
import type { ReplyInbox } from './inbox'
import { communityName, type Draft } from './postDrafts'

const props = defineProps<{draft:Draft; inbox:ReplyInbox}>()
const emit = defineEmits<{saved:[url:string]}>()
const {data, busy, change, error, refresh} = props.inbox
const address = ref(''), day = ref(''), failure = ref('')
const today = computed(()=>data.value?.today || '')
watch(today, value=>{if (!day.value) day.value=value}, {immediate:true})
const until = computed(()=>today.value && new Date(Date.parse(today.value)+7*86400000).toISOString().slice(0,10))
const link = computed(()=>postLink(address.value,communityName(props.draft.community)))
const thread = computed(()=>data.value?.threads.find(t=>t.post_url===(props.draft.published || link.value.url)))
const problem = computed(()=>{
  if (!communityName(props.draft.community)) return '请先填写发帖社区。'
  if (link.value.error) return link.value.error
  if (!props.draft.title.trim() || privateText(props.draft.title)) return '请填写不含链接、联系方式或敏感信息的帖子标题。'
  if (!validDate(day.value) || day.value>today.value) return '请填写实际发帖日期，不能晚于今天。'
  return ''
})
watch([address, day, ()=>props.draft.title, ()=>props.draft.community], ()=>{failure.value=''})
async function track() {
  if (!data.value || busy.value || problem.value || thread.value || props.draft.published) return
  failure.value=''
  const url = link.value.url
  const title = Array.from(props.draft.title.trim().replace(/\s+/g,' '))
  const topic = title.length>120 ? title.slice(0,119).join('')+'…' : title.join('')
  try {
    await change({action:'add_post', url, day:day.value, topic, until:until.value, domain:props.draft.domain})
    emit('saved',url)
  } catch (cause) {failure.value=explain(cause)}
}
</script>

<template>
  <section class="tracker">
    <div v-if="thread && draft.published" class="between eg-soft" role="status">
      <div><b>已登记主帖 · {{thread.active?'跟踪至 '+thread.until:'跟踪已暂停或结束'}}</b>
        <p>{{thread.replies.length}} 条回复 · {{thread.replies.filter(r=>r.unread).length}} 条未读</p>
      </div>
      <a :href="'#replies?thread='+thread.id" class="btn primary">查看讨论跟进 <Glyph name="right"/></a>
    </div>
    <template v-else-if="!draft.published">
      <div class="between"><h3>发布后，跟踪这篇帖子</h3><small v-if="until">默认跟踪至 {{until}} · 可调整</small></div>
      <form class="register" @submit.prevent="track" novalidate autocomplete="off">
        <label>我的主帖永久链接
          <input type="url" v-model="address" placeholder="https://www.reddit.com/r/…/comments/…" :disabled="!!busy"
            maxlength="2048" spellcheck="false" :aria-invalid="!!address && !!link.error" aria-describedby="post-url-hint">
        </label>
        <label>发帖日期
          <input v-model="day" type="date" :max="today" :disabled="!!busy">
        </label>
        <button class="btn primary" :disabled="!!busy || !data || !!problem || !!thread">{{busy==='add_post'?'登记中…':'加入讨论跟进'}}</button>
      </form>
      <div id="post-url-hint" aria-live="polite">
        <p v-if="thread">该帖已有跟踪记录。<a :href="'#replies?thread='+thread.id">查看讨论跟进 →</a></p>
        <p v-else-if="address && problem" class="eg-err">{{problem}}
          <a v-if="link.share" :href="link.share" target="_blank" rel="noopener noreferrer">打开短链 ↗</a>
        </p>
        <p v-else>请确认是你已发布的主帖。登记仅保存跟踪信息，随本机日报核查公开回复。</p>
      </div>
      <p v-if="failure" role="alert" class="eg-err">{{failure}}</p>
    </template>
    <p v-else-if="data && !error">本浏览器留有发帖记录，本机暂未找到对应跟踪。<a href="#replies">查看全部讨论 →</a></p>
    <p v-if="error" class="eg-err" role="alert">{{error}} <button class="text-btn" @click="refresh">重新读取</button></p>
  </section>
</template>

<style scoped>
.tracker{display:grid;gap:10px;border-top:1px solid var(--edge);padding-top:18px}
.tracker p{font-size:13px}
.tracker p:not(.eg-err){color:var(--mute)}
.tracker a:not(.btn){font-weight:600}
.register{display:grid;grid-template-columns:minmax(0,1fr) 158px auto;gap:10px;align-items:end}
.register label{display:grid;gap:5px;min-width:0;font-size:13px;font-weight:550}
.register input{width:100%;height:40px;font-weight:400}
.register .btn{height:40px;font-size:13px}
@container editor (max-width:610px){
  .register{grid-template-columns:1fr 1fr}
  .register label:first-child{grid-column:1/-1}
}
@container editor (max-width:340px){
  .register{grid-template-columns:minmax(0,1fr)}
}
</style>
