<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { domain, inScope } from '../domains'
import Glyph from '../components/Glyph.vue'
import CopyText from './CopyText.vue'
import PostTracking from './PostTracking.vue'
import { autosave, revealTicket } from './shared'
import { topics, communityName, validBook, type Draft, type DraftBook } from './postDrafts'
import type { ReplyInbox } from './inbox'
import './engagement.css'

const props = defineProps<{inbox:ReplyInbox}>()
const {busy} = props.inbox
const {records:book, warning, locked} = autosave<DraftBook>('radar.posts.v1', {selected:'',drafts:[]}, validBook)
const list = ref<HTMLElement>()
const heading = ref<HTMLTextAreaElement>()
const confirming = ref(false)
const preview = ref(false)
const seed = (id:string)=>topics.find(t=>t.id===id)
const entries = computed(()=>[
  ...book.value.drafts.filter(x=>!seed(x.id)),
  ...topics.map(t=>book.value.drafts.find(d=>d.id===t.id) || t),
].filter(x=>inScope(x.domain)))
const current = computed<Draft|undefined>(()=>entries.value.find(d=>d.id===book.value.selected) || entries.value[0])
const basis = computed(()=>current.value && seed(current.value.id))
const modified = (id:string)=>book.value.drafts.some(x=>x.id===id)
const sub = computed(()=>communityName(current.value?.community || ''))
const base = computed(()=>sub.value ? 'https://www.reddit.com/r/'+sub.value+'/' : '')
const ready = computed(()=>base.value && current.value?.title.trim() && current.value.body.trim())
const readonly = computed(()=>locked || !!busy.value || !!current.value?.published)
watch(()=>current.value?.id, ()=>{confirming.value=false;preview.value=false})
revealTicket(list,current,'[aria-pressed=true]')

function select(id:string) {
  if (!busy.value && !locked) book.value.selected=id
}
async function create() {
  if (busy.value || locked) return
  const draft = {id:'draft-'+Date.now(), domain:domain.value==='all'?'未分类':domain.value,
    community:'', title:'', body:''}
  book.value={selected:draft.id,drafts:[draft,...book.value.drafts]}
  await nextTick()
  heading.value?.focus()
}
function edit(draft:Draft, patch:Partial<Draft>) {
  if (locked || draft.published) return
  const {id,domain,community,title,body} = draft
  const updated = {id,domain,community,title,body,...patch}
  const drafts = book.value.drafts
  const index = drafts.findIndex(d=>d.id===id)
  if (index<0) drafts.unshift(updated)
  else drafts[index]=updated
  book.value.selected=id
  confirming.value=false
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
            :disabled="locked || !!busy" @click="select(d.id)">
            <span class="between">
              <span class="format">{{seed(d.id)?.format || '自由撰写'}}</span>
              <small :class="{posted:d.published}">{{d.published?'已发帖':modified(d.id)?'草稿':'推荐选题'}}</small>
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
            <textarea id="post-title" ref="heading" v-if="!preview && !current.published" class="title" rows="2" maxlength="300"
              placeholder="用一个具体发现或问题作标题" lang="en" :disabled="readonly" :value="current.title"
              @input="edit(current,{title:($event.target as HTMLTextAreaElement).value.replace(/[\r\n]+/g,' ')})"></textarea>
            <h2 v-else lang="en">{{current.title}}</h2>
            <div class="between">
              <label for="post-body">英文正文</label>
              <CopyText class="text-btn" :value="current.body">复制正文</CopyText>
            </div>
            <textarea id="post-body" v-if="!preview && !current.published" rows="10" maxlength="10000" lang="en"
              placeholder="讲清你做了什么、发现了什么，最后留一个能用真实经历回答的问题。" :value="current.body" :disabled="readonly"
              @input="edit(current,{body:($event.target as HTMLTextAreaElement).value})"></textarea>
            <p v-else lang="en" class="eg-break">{{current.body}}</p>
            <div class="between status">
              <small v-if="current.published">已登记 · 此处保留发帖时的本机草稿</small>
              <small v-else-if="!warning" role="status">{{modified(current.id)?'草稿已保存在当前浏览器':'编辑后自动保存到当前浏览器'}}</small>
              <div v-if="!current.published" class="eg-flex">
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
            <small>{{current.published?'查看实际发布内容请打开原帖。':'发帖前核对版规和事实。打开 Reddit 不会传送草稿或自动发帖。'}}</small>
            <a v-if="current.published" class="btn" :href="current.published" target="_blank" rel="noopener noreferrer">打开主帖 <Glyph name="open"/></a>
            <a v-else-if="ready" class="btn primary" :href="base+'submit/'" target="_blank" rel="noopener noreferrer">去 Reddit 发帖 <Glyph name="open"/></a>
            <button v-else class="btn primary" disabled>去 Reddit 发帖 <Glyph name="open"/></button>
          </div>
          <PostTracking v-if="!locked" :key="current.id" :draft="current" :inbox="inbox" @saved="edit(current,{published:$event})"/>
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
