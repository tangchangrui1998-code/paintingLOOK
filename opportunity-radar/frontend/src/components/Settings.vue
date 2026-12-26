<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { api, ApiError, explain, type CollectionState, type ModelSettings, type ModelTarget } from '../api'
import Glyph from './Glyph.vue'
import NotebookBackup from './NotebookBackup.vue'

defineProps<{ busy: boolean }>()
const emit = defineEmits<{ saved: []; focusSaved: [domain: string] }>()
const loading = ref(false)
const loadError = ref('')
const profile = ref<ModelSettings>()
const provider = ref<ModelTarget['provider']>('official')
const customUrl = ref('')
const customModel = ref('')
const key = ref('')
const ticket = ref('')
const pending = ref('')
const message = ref('')
const problem = ref('')
const collection = ref<CollectionState>()
const forums = computed(() => collection.value?.forums || [])
const general = computed(() => collection.value?.available.filter(name => !forums.value.some(f => f.source === name)) || [])
const selectedForums = computed(() => forums.value.filter(f => collection.value?.sources.includes(f.source)))
const rangeProblem = computed(() => {
  const range = collection.value
  if (!range?.sources.length) return '请至少选择一个来源。'
  if (range.domain === 'all' || general.value.some(name => range.sources.includes(name))
      || selectedForums.value.some(f => f.domain === range.domain)) return ''
  return '请为「' + range.domain + '」选择可用来源，或更换默认关注领域。'
})
let savedDomain = ''
const saving = ref(false)
const savedRange = ref(false)
const rangeError = ref('')
const PublicQueries = defineAsyncComponent(() => import('./PublicQueries.vue'))
const queriesOpened = ref(false)

const official = computed(() => provider.value === 'official')
const url = computed(() => official.value ? profile.value?.official_url ?? '' : customUrl.value.trim())
const model = computed(() => official.value ? profile.value?.official_model ?? '' : customModel.value.trim())
const https = computed(() => url.value.startsWith('https://'))
const complete = computed(() => !!model.value && (https.value || url.value.startsWith('http://')))
const target = (): ModelTarget => ({provider: provider.value, base_url: url.value, model: model.value})

function applyProfile(data: ModelSettings) {
  profile.value = data
  provider.value = data.provider === 'official' ? 'official' : 'custom'
  customUrl.value = data.provider === 'custom' ? data.base_url : ''
  customModel.value = data.provider === 'custom' ? data.model : ''
  key.value = ticket.value = ''
}
async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const [settings, range] = await Promise.all([api.modelSettings(), api.collectionSettings()])
    applyProfile(settings)
    collection.value = range
    savedDomain = range.domain
  } catch (cause) {
    loadError.value = cause instanceof ApiError && cause.status === 404
      ? '当前服务不支持设置页，请重启本机雷达。' : explain(cause)
  } finally {
    loading.value = false
  }
}
onMounted(load)

// Never carry a credential across targets, or enable an edited form with an old test.
watch([provider, customUrl, customModel], () => {
  key.value = ticket.value = message.value = problem.value = ''
}, {flush: 'sync'})
watch(key, () => {
  ticket.value = message.value = problem.value = ''
}, {flush: 'sync'})

async function change(action: 'draft' | 'test' | 'enable' | 'disable') {
  if (pending.value || !profile.value) return
  const destination = model.value + '\n' + url.value.replace(/\/+$/, '') + '/chat/completions'
  if (action === 'test' && !window.confirm('向以下地址发送 API Key 和一条虚构样本？本次测试可能计费。\n' + destination)) return
  if (action === 'enable' && !window.confirm('保存并启用以下模型？手动和定时初筛将向此渠道发送符合条件的公开标题和摘要，可能产生费用。\n' + destination)) return
  if ((action === 'disable' || (action === 'draft' && profile.value.configured))
      && !window.confirm('停用初筛并移除配置中的密钥？再次启用需重新输入密钥并测试。'
        + (action === 'draft' ? '新草稿将覆盖当前配置。' : ''))) return
  pending.value = action
  problem.value = message.value = ''
  try {
    if (action === 'test') {
      const result = api.testModel(target(), key.value.trim())
      key.value = ''
      ticket.value = (await result).ticket
      message.value = '测试通过。请在 5 分钟内确认启用，当前配置尚未改变。'
      return
    }
    const request = action === 'draft' ? {action, ...target()} as const
      : action === 'enable' ? {action, ticket: ticket.value} as const : {action} as const
    applyProfile(await api.saveModel(request))
    message.value = action === 'enable' ? '已启用，下次初筛使用此模型。'
      : action === 'disable' ? '已停用初筛，仍可采集公开线索。' : '草稿已保存，未保存密钥。'
    emit('saved')
  } catch (cause) {
    if (action === 'enable') ticket.value = ''
    problem.value = explain(cause)
  } finally {
    pending.value = ''
  }
}

watch(collection, () => {
  savedRange.value = false
  rangeError.value = ''
}, {deep: true, flush: 'sync'})
async function saveRange() {
  if (!collection.value || saving.value || rangeProblem.value) return
  const {domain, days, limit, sources} = collection.value
  saving.value = true
  rangeError.value = ''
  try {
    collection.value = await api.saveCollection({domain, days, limit, sources})
    if (savedDomain !== domain) emit('focusSaved', domain)
    savedDomain = domain
    savedRange.value = true
    emit('saved')
  } catch (cause) {
    rangeError.value = explain(cause)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div v-if="loadError" class="notice error" role="alert">{{loadError}}
    <button class="text-btn" @click="load">重新读取</button>
  </div>
  <div v-else-if="loading" class="surface state-panel" role="status">正在读取本机设置…</div>
  <template v-else-if="profile && collection">
    <div v-if="busy" class="notice" role="status">任务进行中，结束后可以修改设置。</div>
    <div class="settings">
      <section class="surface detail-pad">
        <div class="between">
          <h2><Glyph name="magic"/>初筛模型</h2>
          <span class="badge" :class="{ok:profile.configured, partial:profile.draft, error:profile.provider==='invalid'}">
            {{ profile.configured ? '已启用' : profile.draft ? '草稿 · 未启用' : profile.provider==='invalid' ? '配置无效' : '未启用' }}
          </span>
        </div>
        <p v-if="profile.configured">当前使用 {{profile.model}}。测试或编辑不会替换已启用的模型。</p>
        <p v-else>模型用于整理公开线索。未启用时仍可采集和审阅。</p>
        <fieldset :disabled="busy || !!pending">
          <div class="channel">
            <label for="provider">渠道</label>
            <select id="provider" class="field" v-model="provider">
              <option value="official">DeepSeek 官方</option>
              <option value="custom">自定义渠道</option>
            </select>
          </div>
          <div>
            <label>Base URL
              <input v-if="official" class="field" :value="url" readonly>
              <input v-else class="field" type="url" v-model="customUrl" autocomplete="off" spellcheck="false"
                     maxlength="512" placeholder="https://gateway.example/v1">
            </label>
            <small v-if="!official">使用 OpenAI Chat Completions 协议。保留版本路径，系统会自动添加 /chat/completions。</small>
          </div>
          <label>模型 ID
            <input v-if="official" class="field" :value="model" readonly>
            <input v-else class="field" v-model="customModel" maxlength="100" autocomplete="off" list="known-models"
                   placeholder="填写渠道提供的模型 ID" spellcheck="false">
          </label>
          <datalist id="known-models">
            <option v-if="profile.provider==='custom'" :value="profile.model"/>
            <option :value="profile.official_model"/>
          </datalist>
          <div v-if="https">
            <label>API Key
              <input class="field" type="password" autocomplete="off" maxlength="510" v-model="key"
                :placeholder="ticket ? '已测试，输入新密钥需重新测试' : '输入此渠道的密钥'">
            </label>
            <small>测试只发送虚构样本，可能计费。启用后密钥以明文保存在本机，页面不会回显。</small>
          </div>
          <div v-else-if="url.startsWith('http://')" class="warning">
            HTTP 地址只能保存为草稿。请填写服务商提供的 HTTPS 地址后再输入密钥。
          </div>
          <div v-else-if="url" class="error">地址须以 https:// 或 http:// 开头。</div>
          <div v-if="problem" class="error" role="alert">{{problem}}</div>
          <div v-else-if="message" class="ok" role="status">{{message}}</div>
          <div class="controls">
            <button v-if="ticket" class="btn primary" @click="change('enable')"><Glyph name="check"/>保存并启用</button>
            <button v-else class="btn primary" :disabled="!complete || !https || !key.trim()" @click="change('test')">
              <Glyph name="sync" :class="{spin:pending==='test'}"/>{{pending==='test'?'正在测试…':'测试连接'}}
            </button>
            <button v-if="!official" class="btn" :disabled="!complete" @click="change('draft')">保存草稿</button>
            <button v-if="profile.configured" class="text-btn danger" @click="change('disable')">停用初筛</button>
          </div>
        </fieldset>
      </section>
      <section class="surface detail-pad">
        <div class="between"><h2><Glyph name="radar"/>采集范围</h2><a class="text-btn" href="#runs">运行记录<Glyph name="right"/></a></div>
        <p>下次任务生效，不会立即启动采集。</p>
        <form @submit.prevent="saveRange">
          <fieldset :disabled="busy || saving">
            <div v-if="collection.invalid" class="warning" role="alert">采集配置损坏，任务已暂停。下方显示默认值，请检查后重新保存。</div>
            <div class="channel">
              <label for="focus-domain">默认关注领域</label>
              <select id="focus-domain" class="field" v-model="collection.domain">
                <option v-for="name in collection.domains" :key="name" :value="name">{{name==='all'?'全部领域':name}}</option>
              </select>
              <small>自动采集和「只做初筛」使用此领域。手动采集跟随工作台顶部的选择。</small>
            </div>
            <div>
              <h3>公开来源</h3>
              <div class="sources">
                <label v-for="source in general" :key="source" :class="{selected:collection.sources.includes(source)}">
                  <input type="checkbox" v-model="collection.sources" :value="source">{{source}}
                </label>
              </div>
              <details v-if="forums.length" class="forums">
                <summary>
                  <b>海外社区 RSS</b><span>已选 {{selectedForums.length}} / {{forums.length}}</span><Glyph name="right"/>
                </summary>
                <small>仅采集与任务领域相符的社区。选择全部领域时采集所有已勾选的社区。</small>
                <small>每站只读一页，最多检查 30 个主题，按栏目和回看时间筛选。不发送私人监测词，社区线索不参与模型初筛。</small>
                <div class="sources">
                  <label v-for="(f,i) in forums" :key="f.source" :class="{selected:collection.sources.includes(f.source)}">
                    <input type="checkbox" v-model="collection.sources" :value="f.source" :aria-label="f.source" :aria-describedby="'forum-'+i">
                    <span :id="'forum-'+i">
                      <span class="between"><b>{{f.source}}</b><small>{{f.domain}}</small></span>
                      <small>{{f.url.replace(/^https:\/\//,'')}}</small>
                    </span>
                  </label>
                </div>
              </details>
              <small v-if="rangeProblem" class="error" role="alert">{{rangeProblem}}</small>
              <small v-else>保存后，取消勾选的来源会停止采集，已入库的线索仍保留。</small>
            </div>
            <div class="numbers">
              <label>回看天数
                <input class="field" type="number" min="1" max="14" v-model.number="collection.days" required>
              </label>
              <label>单次初筛上限
                <input class="field" type="number" min="1" max="2000" v-model.number="collection.limit" required>
              </label>
            </div>
            <small>公开线索可回看 1–14 天。GitHub 仓库采样固定回看 30 天。每批初筛 1–2,000 条，数量越多，可能产生的费用越高。</small>
            <div v-if="rangeError" class="error" role="alert">{{rangeError}}</div>
            <div v-else-if="savedRange" class="ok" role="status">采集设置已保存。</div>
            <div class="controls">
              <button class="btn primary" :disabled="!!rangeProblem">{{saving?'保存中…':'保存采集设置'}}</button>
            </div>
          </fieldset>
        </form>
      </section>
    </div>
  </template>
  <details class="surface detail-pad queries" @toggle="queriesOpened ||= ($event.target as HTMLDetailsElement).open">
    <summary>
      <Glyph name="search"/>
      <span><b>公开采集规则</b><small>按领域设置 GitHub 仓库、议题词和 Hacker News 检索词</small></span>
      <Glyph name="right"/>
    </summary>
    <PublicQueries v-if="queriesOpened" :busy="busy" @saved="emit('saved')"/>
  </details>
  <NotebookBackup/>
</template>

<style scoped>
.settings{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(350px,1fr);gap:20px;align-items:start;max-width:1180px;font-size:13px;overflow-wrap:anywhere}
h2,.controls,.sources label{display:flex;align-items:center;gap:9px}
h2 svg{color:var(--green);width:21px;height:21px}
h3,label{font-size:13px;font-weight:550}
p{color:var(--mute);margin:7px 0 20px}
fieldset,.numbers,label,.sources,.channel{display:grid;min-width:0;gap:7px}
fieldset{margin:0;border:none;padding:0;gap:17px}
.field{width:100%;min-height:41px;font-weight:400}
.field[readonly]{color:#526961;background:var(--wash)}
small{display:block;line-height:1.7;margin-top:5px}
.numbers{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:-16px}
.sources{margin:7px 0}
.sources label{font-weight:500;cursor:pointer;border:1px solid var(--edge);border-radius:8px;padding:10px 13px}
.sources label.selected{background:#f3faf6;border-color:#cce4d9;color:var(--green)}
.sources input{margin:0;accent-color:var(--green);width:16px;height:16px;flex:none}
.forums{border-block:1px solid var(--edge);padding-block:11px;margin-top:14px}
.forums summary{display:flex;align-items:center;gap:9px;list-style:none;cursor:pointer}
.forums summary::-webkit-details-marker{display:none}
.forums summary span{font-size:12px;color:var(--mute);margin-left:auto}
.forums summary .glyph{width:15px;height:15px;color:var(--green)}
.forums[open] summary .glyph{transform:rotate(90deg)}
.forums label>span{flex:1;min-width:0}
.forums label small{margin:0;font-weight:400}
.warning{padding:10px 12px;border-radius:8px;background:#fff5e4;color:#865117}
.controls{border-top:1px solid var(--edge);padding-top:17px;flex-wrap:wrap}
.danger{color:#a03b2a;margin-left:auto}
.queries{margin-top:20px;max-width:1180px;font-size:13px;overflow-wrap:anywhere}
.queries summary{display:flex;align-items:center;gap:10px;cursor:pointer;list-style:none}
.queries summary::-webkit-details-marker{display:none}
.queries summary b{font-size:18px}
.queries summary .glyph{color:var(--green)}
.queries summary .glyph:last-child{margin-left:auto}
.queries[open] summary .glyph:last-child{transform:rotate(90deg)}
@media(max-width:1000px){.queries{max-width:700px;margin-inline:auto}}
@media(max-width:1000px){.settings{grid-template-columns:minmax(0,1fr);max-width:700px;margin:auto}}
@media(max-width:500px){.settings{gap:13px}.btn{padding-inline:10px}.field{padding-inline:9px}.danger{margin-left:0}}
</style>
