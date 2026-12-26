<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ApiError, explain, post } from '../api'

type Rule = {domain:string; repos:string[]; issue:string; comments:string[]}
type Preview = {github:string; hn:string[]; limit:number}
type Snapshot = {version:string; defaults:Rule[]; rules:Rule[]; invalid:boolean; preview?:Preview}
type Action = 'read' | 'preview' | 'save' | 'reset' | 'repair'
const props = defineProps<{busy:boolean}>()
const emit = defineEmits<{saved:[]}>()
const state = ref<Snapshot>()
const domain = ref('')
const repos = ref('')
const issue = ref('')
const comments = ref('')
const pending = ref<Action>()
const conflict = ref(false)
const error = ref('')
const message = ref('')
const preview = ref<Preview>()
const current = computed(() => state.value?.rules.find(row=>row.domain===domain.value))
const baseline = computed(() => state.value?.defaults.find(row=>row.domain===domain.value))
const split = (input:string) => input.split(/[\n,，]/).map(s=>s.trim()).filter(Boolean)
const draft = computed<Rule>(() => ({
  domain:domain.value, repos:split(repos.value), issue:issue.value.trim(), comments:split(comments.value),
}))
function equal(a:Rule, b:Rule) {
  return a.issue===b.issue && JSON.stringify(a.repos)===JSON.stringify(b.repos)
    && JSON.stringify(a.comments)===JSON.stringify(b.comments)
}
const dirty = computed(() => current.value && !equal(current.value,draft.value))
const custom = computed(() => current.value && baseline.value && !equal(current.value,baseline.value))
const commentLimit = computed(() => baseline.value?.comments.length ?? 1)
const validation = computed(() => {
  const {repos,issue,comments} = draft.value
  if (!repos.length || repos.length>4) return '请填 1 至 4 个公开仓库。'
  if (repos.some(repo=>!/^[-\w.]+\/[-\w.]+$/.test(repo))) return '仓库请使用 owner/repo 格式，不要填写网址。'
  if (!issue) return '请填一个 GitHub 议题检索词。'
  if (!comments.length || comments.length>commentLimit.value) return 'Hacker News 检索词需要 1 至 '+commentLimit.value+' 个。'
  if ([repos,comments].some(list=>new Set(list.map(s=>s.toLowerCase())).size!==list.length)) return '请移除重复的仓库或检索词。'
  if ([issue,...comments].some(word=>word.length>48)) return '每个检索词最多 48 个字符。'
  return ''
})
watch(draft, () => {
  preview.value = undefined
  message.value = ''
  if (!conflict.value) error.value = ''
}, {flush:'sync'})

function edit(row:Rule) {
  domain.value = row.domain
  repos.value = row.repos.join('\n')
  issue.value = row.issue
  comments.value = row.comments.join('\n')
}
function select(event:Event) {
  const input = event.target as HTMLSelectElement
  const row = state.value?.rules.find(r=>r.domain===input.value)
  if (!row || (dirty.value && !confirm('切换领域会丢弃本页尚未保存的修改。确定切换吗？'))) {
    input.value = domain.value
    return
  }
  edit(row)
}
const describe = (rule:Rule) => 'GitHub 仓库　'+rule.repos.join('、')+'\n议题词　'+rule.issue+'\nHacker News　'+rule.comments.join('、')
function approve(action:'save'|'reset'|'repair') {
  const notice = '后续采集会将启用来源的查询发给 GitHub 和 Hacker News 的 Algolia 服务。本次不启动采集。'
  if (action==='repair') return confirm('配置损坏，全部领域将恢复默认，自定义规则将被覆盖。确定修复吗？\n'+notice)
  const resetting = action==='reset'
  return confirm((resetting ? '恢复「'+domain.value+'」的默认规则并替换当前编辑内容？' : '保存「'+domain.value+'」的公开采集规则？')
    +'\n'+describe(resetting ? baseline.value! : draft.value)+'\n'+notice)
}

async function run(action:Action) {
  if (pending.value || (action!=='read' && (!state.value || conflict.value))) return
  if ((action==='save' || action==='preview') && validation.value) return
  if (action!=='read' && action!=='preview' && (props.busy || !approve(action))) return
  const retain = action==='read' && dirty.value
  const version = state.value?.version
  const body = action==='read' ? {action} : action==='repair' ? {action,version}
    : action==='reset' ? {action,version,domain:domain.value} : {action,version,rule:draft.value}
  pending.value = action
  error.value = message.value = ''
  preview.value = undefined
  try {
    const next = await post<Snapshot>('settings/queries', body)
    if (action==='preview') {
      if (!next.preview) throw Error('没有收到查询预览，请重试。')
      preview.value = next.preview
      return
    }
    const active = next.rules.find(row=>row.domain===domain.value) || next.rules[0]
    state.value = next
    conflict.value = false
    if (!retain || next.invalid || active.domain!==domain.value) edit(active)
    if (action==='read') {
      if (retain && !next.invalid) message.value = '已重新读取。保留了你的编辑内容，请对照最新配置后再保存。'
    } else {
      message.value = action==='repair' ? '已恢复全部领域的默认规则。'
        : action==='reset' ? '已恢复本领域默认规则。' : '已保存本领域规则，下次采集生效。'
      emit('saved')
    }
  } catch (cause) {
    if (cause instanceof ApiError && cause.status===409) conflict.value = true
    error.value = cause instanceof ApiError && cause.status===404 ? '当前服务不支持公开采集规则，请重启本机雷达。' : explain(cause)
  } finally {
    pending.value = undefined
  }
}
onMounted(()=>run('read'))
</script>

<template>
  <section aria-label="编辑公开采集规则" :aria-busy="!!pending">
    <p class="hint">仅设置公开查询。保存后，下次采集会按启用的来源将对应内容发送至 GitHub 和 Hacker News 的 Algolia 服务。不要填写私密信息。不会读取需求监测词或更改采集范围。</p>
    <p v-if="pending==='read'" role="status">正在读取公开采集规则…</p>
    <div v-if="state?.invalid" class="warning">
      <p role="alert">本机规则损坏，无法确定当前设置。修复会覆盖全部领域的自定义规则。</p>
      <button class="btn" :disabled="busy || !!pending || conflict" @click="run('repair')">恢复全部默认规则</button>
    </div>
    <template v-else-if="current && baseline && state">
      <fieldset :disabled="!!pending">
        <div class="domain">
          <label for="queries-domain">配置领域</label>
          <select id="queries-domain" class="field" :value="domain" @change="select">
            <option v-for="row in state.rules" :key="row.domain" :value="row.domain">{{row.domain}}</option>
          </select>
          <span class="badge" :class="{watch:custom}">{{custom ? '已自定义' : '默认规则'}}</span>
          <small v-if="dirty">有未保存的修改</small>
        </div>
        <div class="columns">
          <div class="entry">
            <label>GitHub 公开仓库
              <textarea class="field" v-model="repos" rows="4" spellcheck="false" autocomplete="off" aria-describedby="queries-repos"/>
            </label>
            <small id="queries-repos">1 至 4 个 owner/repo，用换行或逗号分隔。只影响议题搜索。</small>
            <label>GitHub 议题词
              <input class="field" v-model="issue" maxlength="48" autocomplete="off" spellcheck="false">
            </label>
            <label>Hacker News 检索词
              <textarea class="field" v-model="comments" :rows="commentLimit" spellcheck="false" autocomplete="off" aria-describedby="queries-hn"/>
            </label>
            <small id="queries-hn">此领域{{commentLimit===1 ? '仅 1 个词' : '最多 '+commentLimit+' 个词，用换行或逗号分隔'}}。每个词最多 48 个字符，可含中英文、数字和内部单空格，不支持网址或查询语法。</small>
          </div>
          <div class="comparison">
            <div class="card">
              <h3>{{conflict ? '上次读取的规则' : '当前已保存'}}</h3>
              <p>{{describe(current)}}</p>
              <template v-if="custom">
                <h3>系统默认</h3>
                <p>{{describe(baseline)}}</p>
              </template>
            </div>
            <div v-if="preview" class="card preview" role="status">
              <h3>请求预览 · 未对外发送</h3>
              <p>GitHub · 1 次<br>{{preview.github}}</p>
              <p>Hacker News · {{preview.hn.length}} 次<br>{{preview.hn.join('\n')}}</p>
              <small>启用对应来源时，每次查询最多 {{preview.limit}} 条。日期按实际采集时间和回看天数计算。</small>
            </div>
          </div>
        </div>
        <p v-if="validation" class="error" role="alert">{{validation}}</p>
        <div class="actions">
          <button class="btn" :disabled="!!validation || conflict" @click="run('preview')">预览公开请求</button>
          <button class="btn primary" :disabled="busy || !dirty || !!validation || conflict" @click="run('save')">保存本领域规则</button>
          <button v-if="dirty" class="text-btn" @click="edit(current)">放弃修改</button>
          <button v-if="custom" class="text-btn" :disabled="busy || conflict" @click="run('reset')">恢复本领域默认</button>
        </div>
      </fieldset>
    </template>
    <div v-if="error || conflict" class="actions" role="alert">
      <span class="error">{{error}}</span>
      <button v-if="conflict || !state" class="text-btn" :disabled="!!pending" @click="run('read')">重新读取规则</button>
    </div>
    <p v-else-if="message" role="status" class="ok">{{message}}</p>
  </section>
</template>

<style scoped>
section{margin-top:15px;border-top:1px solid var(--edge);padding-top:14px}
.hint,small{color:var(--mute)}
p{margin:0}
fieldset{padding:0;margin:13px 0 0;border:0;min-width:0}
.domain,.actions{display:flex;align-items:center;flex-wrap:wrap;gap:9px 12px}
.domain label,.entry label{font-weight:550}
.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start;gap:18px;margin:14px 0}
.entry,.comparison,.entry label{display:grid;gap:7px;min-width:0}
.entry label+label,.entry small+label{margin-top:5px}
.entry .field{width:100%;font-weight:400;resize:vertical}
.card,.warning{border-radius:10px;background:var(--wash);padding:14px}
.card p{margin-top:7px;color:#435e55;white-space:pre-line}
.card p+h3{margin-top:14px;border-top:1px solid var(--edge);padding-top:12px}
.preview{background:#ecf7f1}
.warning{margin-top:12px;background:#fff4e3}
.warning button,.actions,.ok,.preview small{margin-top:10px}
.preview small{display:block}
@media(max-width:700px){.columns{grid-template-columns:minmax(0,1fr)}.card{padding:12px}}
</style>
