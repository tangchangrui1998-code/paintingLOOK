<script setup lang="ts">
import { saving } from '../notebooks'
import { computed, nextTick, ref, watch } from 'vue'
import { domain, inScope } from '../domains'
import Glyph from '../components/Glyph.vue'
import CopyText from './CopyText.vue'
import PostTracking from './PostTracking.vue'
import { autosave, revealTicket } from './shared'
import { topics, communityName, compatible, watchTopic, type Draft, type DraftBook } from './postDrafts'
import type { ReplyInbox } from './inbox'
import './engagement.css'

const props = defineProps<{inbox:ReplyInbox}>()
const {busy, data, error} = props.inbox
const {records:book, warning, locked, storageError} = autosave<DraftBook>('posts', {selected:'',drafts:[]})
const preference = 'radar.post.selection'
const selected = ref(book.value.selected)
try { selected.value = sessionStorage.getItem(preference) || selected.value } catch { /* tab only */ }
const list = ref<HTMLElement>()
const heading = ref<HTMLTextAreaElement>()
const confirming = ref(false)
const preview = ref(false)
const seed = (id:string)=>topics.find(t=>t.id===id)
const entries = computed(()=>[
  ...book.value.drafts.filter(x=>!seed(x.id)),
  ...topics.map(t=>book.value.drafts.find(d=>d.id===t.id) || t),
].filter(x=>inScope(x.domain)))
const current = computed<Draft|undefined>(()=>entries.value.find(d=>d.id===selected.value) || entries.value[0])
const posts = computed(()=>data.value?.threads.filter(t=>t.kind==='post') || [])
const linked = (d:Draft)=>posts.value.find(t=>d.published ? t.post_url===d.published : t.draft_id===d.id)
const association = computed(()=>current.value && linked(current.value))
// Older registrations did not include the draft ID. Never attach by title alone.
const suggestion = computed(()=>{
  const draft=current.value
  if (!draft || association.value || draft.published || !draft.title.trim()) return
  return posts.value.find(t=>!t.draft_id && t.topic===watchTopic(draft) && compatible(draft,t) &&
    !book.value.drafts.some(d=>d.published===t.post_url))
})
const published = computed(()=>current.value?.published || association.value?.post_url)
const basis = computed(()=>current.value && seed(current.value.id))
const modified = (id:string)=>book.value.drafts.some(x=>x.id===id)
const sub = computed(()=>communityName(current.value?.community || ''))
const base = computed(()=>sub.value ? 'https://www.reddit.com/r/'+sub.value+'/' : '')
const ready = computed(()=>base.value && current.value?.title.trim() && current.value.body.trim() &&
  data.value && !data.value.invalid && !error.value && !suggestion.value && !locked.value && !busy.value)
const readonly = computed(()=>locked.value || !!busy.value || !!published.value)
watch(()=>current.value?.id, ()=>{confirming.value=false;preview.value=false})
revealTicket(list,current,'[aria-pressed=true]')

function select(id:string) {
  if (busy.value) return
  selected.value=id
  try { sessionStorage.setItem(preference,id) } catch { /* tab only */ }
}
async function create() {
  if (busy.value || locked.value) return
  const draft = {id:'draft-'+crypto.getRandomValues(new Uint32Array(4)).join('-'), domain:domain.value==='all'?'未分类':domain.value,
    community:'', title:'', body:''}
  select(draft.id)
  book.value.drafts.unshift(draft)
  await nextTick()
  heading.value?.focus()
}
function edit(draft:Draft, patch:Partial<Draft>) {
  if (locked.value || draft.published) return
  const {id,domain,community,title,body} = draft
  const updated = {id,domain,community,title,body,...patch}
  const drafts = book.value.drafts
  const index = drafts.findIndex(d=>d.id===id)
  if (index<0) drafts.unshift(updated)
  else drafts[index]=updated
  confirming.value=false
}
function remember(draft:Draft,url:string) {
  if (current.value?.id===draft.id) edit(draft,{published:url})
}
function discard(draft:Draft) {
  if (readonly.value) return
  book.value.drafts=book.value.drafts.filter(d=>d.id!==draft.id)
  confirming.value=false
}
</script>

<template>
  <div class="engagement">
    <div class="eg-stack">
      <div class="between">
        <div>
          <h2>发帖草稿</h2>
          <p class="eg-caption">选一份素材或从空白开始。分别复制标题和正文，用自己的账号在 Reddit 发布。</p>
        </div>
        <button class="btn primary" :disabled="locked || !!busy" @click="create">＋ 新建草稿</button>
      </div>
      <p v-if="warning" class="eg-warn" role="alert">{{warning}}</p>
      <div class="eg-split" v-if="current">
        <div ref="list" class="surface eg-list post-list" aria-label="帖子选题与草稿">
          <button v-for="d in entries" :key="d.id" class="eg-ticket" :aria-pressed="d.id===current.id"
            :disabled="!!busy" @click="select(d.id)">
            <span class="between">
              <span class="format">{{seed(d.id)?.format || '自由撰写'}}</span>
              <small :class="{posted:d.published || linked(d)}">{{d.published || linked(d)?'已发帖':modified(d.id)?'草稿':'推荐选题'}}</small>
            </span>
            <strong>{{(modified(d.id) && d.title) || seed(d.id)?.label || '未命名草稿'}}</strong>
            <small>{{communityName(d.community)?'r/'+communityName(d.community):'待选社区'}} · {{d.domain}}</small>
          </button>
        </div>
        <article class="eg-panel compose">
          <div class="between">
            <h3>{{basis?.label || '自由撰写'}}</h3>
            <a v-if="basis" class="text-btn" :href="basis.source" target="_blank" rel="noopener noreferrer">查看素材 <Glyph name="open"/></a>
          </div>
          <p v-if="basis" class="eg-caption basis">{{basis.basis}}</p>
          <div class="community">
            <label for="subreddit">发帖社区</label>
            <div class="target">
              <span aria-hidden="true">r/</span>
              <input id="subreddit" :value="current.community" maxlength="35" placeholder="社区名称" autocomplete="off"
                :disabled="readonly" :aria-invalid="!!current.community && !sub"
                @input="edit(current,{community:($event.target as HTMLInputElement).value})"
                @blur="sub && current.community!==sub && !readonly && edit(current,{community:sub})">
            </div>
            <a v-if="base" class="text-btn" :href="base+'about/rules/'" target="_blank" rel="noopener noreferrer">查看版规 <Glyph name="open"/></a>
            <span v-else-if="current.community" class="eg-err">仅填写社区名称，无需网址。</span>
          </div>
          <div class="writing" :key="current.id">
            <div class="between">
              <label for="post-title">英文标题</label>
              <CopyText class="text-btn" :value="current.title">复制标题</CopyText>
            </div>
            <textarea id="post-title" ref="heading" v-if="!preview && !published" class="title" rows="2" maxlength="300"
              placeholder="用一个具体发现或问题作标题" lang="en" :disabled="readonly" :value="current.title"
              @input="edit(current,{title:($event.target as HTMLTextAreaElement).value.replace(/[\r\n]+/g,' ')})"></textarea>
            <h2 v-else lang="en">{{current.title}}</h2>
            <div class="between">
              <label for="post-body">英文正文</label>
              <CopyText class="text-btn" :value="current.body">复制正文</CopyText>
            </div>
            <textarea id="post-body" v-if="!preview && !published" rows="10" maxlength="10000" lang="en"
              placeholder="讲清你做了什么、发现了什么，最后留一个能用真实经历回答的问题。" :value="current.body" :disabled="readonly"
              @input="edit(current,{body:($event.target as HTMLTextAreaElement).value})"></textarea>
            <p v-else lang="en" class="eg-break">{{current.body}}</p>
            <div class="between status">
              <small v-if="published">已登记 · 此处显示本机草稿，实际内容以原帖为准</small>
              <small v-else-if="!warning && !storageError" role="status">{{saving?'正在保存…':modified(current.id)?'草稿已保存到本机数据库':'编辑后自动保存到本机数据库'}}</small>
              <div v-if="!published" class="eg-flex">
                <button v-if="modified(current.id) && !confirming" class="text-btn" :disabled="readonly" @click="confirming=true">{{basis?'恢复原稿':'删除草稿'}}</button>
                <template v-if="confirming">
                  <button class="text-btn remove" :disabled="readonly" @click="discard(current)">{{basis?'确认放弃修改':'确认删除'}}</button>
                  <button class="text-btn" @click="confirming=false">取消</button>
                </template>
                <button class="text-btn" @click="preview=!preview">{{preview?'继续编辑':'预览'}}</button>
              </div>
            </div>
          </div>
          <div class="between launch">
            <small>{{published?'查看实际发布内容请打开原帖。':suggestion?'已有同名主帖，请先核对下方跟踪记录。':'发帖前核对版规和事实。打开 Reddit 不会传送草稿或自动发帖。'}}</small>
            <a v-if="published" class="btn" :href="published" target="_blank" rel="noopener noreferrer">打开主帖 <Glyph name="open"/></a>
            <a v-else-if="suggestion" class="btn" :href="suggestion.post_url" target="_blank" rel="noopener noreferrer">核对主帖 <Glyph name="open"/></a>
            <a v-else-if="ready" class="btn primary" :href="base+'submit/'" target="_blank" rel="noopener noreferrer">去 Reddit 发帖 <Glyph name="open"/></a>
            <button v-else class="btn primary" disabled>去 Reddit 发帖 <Glyph name="open"/></button>
          </div>
          <PostTracking :key="current.id" :draft="current" :association="association" :suggestion="suggestion"
            :locked="locked || !!warning || !!storageError" :inbox="inbox" @saved="remember"/>
        </article>
      </div>
      <section v-else class="eg-panel eg-body">
        <h3>{{domain}}还没有发帖草稿</h3>
        <p>可以从近期讨论中选一个问题，写下你的经验。</p>
        <a class="text-btn" href="#brief">查看今日精选 →</a>
      </section>
    </div>
  </div>
</template>

<style scoped>
.post-list{top:calc(var(--bar,74px) + 55px)}
.post-list strong{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden}
.format,.posted{font-size:12px;font-weight:600;color:var(--green)}
.format{padding:2px 7px;background:#e4f2ec;border-radius:5px}
.compose{container:editor/inline-size;display:grid;grid-template-columns:minmax(0,1fr);gap:16px}
.compose h3{font-size:16px}
.compose .basis{margin-top:-10px}
.compose label{font-size:13px;font-weight:600}
.community,.target{display:flex;align-items:center}
.community{gap:8px 12px;flex-wrap:wrap}
.target{border:1px solid #cfdcd6;border-radius:8px;min-width:0;max-width:100%;flex:0 1 195px;overflow:hidden}
.target span{flex:none;white-space:nowrap;background:var(--wash);padding:8px 10px;color:var(--mute);border-right:1px solid var(--edge)}
.community .target input{width:100%;border:none;outline:none}
.target:focus-within{outline:2px solid #54ae97;outline-offset:1px}
.writing{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
.writing textarea{font-size:14px;line-height:1.6;padding:10px 12px;field-sizing:content;min-height:180px;max-height:420px}
.writing .title{font-weight:550;min-height:46px;margin-bottom:6px}
.writing .remove{color:#a43f28}
.launch{background:var(--wash);border-radius:10px;padding:12px 14px}
.launch small{flex:1 1 220px}
.launch .btn{font-size:13px}
.compose .glyph{width:15px;height:15px}
@container editor (max-width:520px){
  .launch .btn{width:100%}
  .target{flex:1 1 130px}
  .community{gap:8px}
  .writing textarea{font-size:15px}
}
</style>
