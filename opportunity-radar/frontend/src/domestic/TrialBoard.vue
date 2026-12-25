<script setup lang="ts">
import { computed, onActivated, ref, watch } from 'vue'
import { api, explain, localTime } from '../api'
import SourceLink from '../market/SourceLink.vue'
import Glyph from '../components/Glyph.vue'
import { goalNames, metricNames, trialSeed, type Goal, type Trial, type TrialFeed, type TrialSeed } from './trials'

const props = defineProps<{params:URLSearchParams}>()
const data = ref<TrialFeed>()
const busy = ref(false)
const error = ref('')
const message = ref('')
const selected = ref(0)
const published = ref(0)
const listing = ref(0)
const includeHistory = ref(false)
const creating = ref(false)
const closing = ref(false)
const decision = ref('继续投入')
const notes = ref<Record<number,string>>({})
const query = ref('')
const initial = (seed?:TrialSeed) => ({
  idea:'', hypothesis:'', stop_rule:'', goal:'paid' as Goal, target:1, ...seed,
})
const draft = ref(initial())
const rows = computed(() => data.value?.items || [])
const ideas = computed(() => Array.from(new Set(rows.value.map(x => x.idea))))
const running = computed(() => rows.value.filter(x => !x.closed_at))
const visible = computed(() => {
  const q = query.value.trim().toLowerCase()
  return rows.value.filter(x => (x.idea + ' ' + x.hypothesis).toLowerCase().includes(q))
})
const current = computed(() => visible.value.find(x => x.id === selected.value) || visible.value[0])
const pick = computed(() => data.value?.listings.find(x => x.id === listing.value && !x.trial_id))
const posts = computed(() => data.value?.published.filter(x => !x.trial_id) || [])
const listings = computed(() => data.value?.listings.filter(x => !x.trial_id) || [])
const count = (row:Trial) => row.totals[row.goal] ?? 0
const reached = (row:Trial) => count(row) >= row.target
const percent = (row:Trial) => Math.max(0, Math.min(100, count(row) / row.target * 100))
const stamp = (iso:string) => iso.slice(0,4) + ' 年 ' + localTime(iso)
const roundCounts = (delta:Trial['rounds'][number]['delta']) =>
  (Object.keys(metricNames) as (keyof typeof metricNames)[]).filter(k => delta[k] !== undefined)
    .map(k => metricNames[k] + ' ' + delta[k]).join(' · ') || '暂无数字'
watch(listing, () => { includeHistory.value = false })
watch(() => current.value?.id, () => { closing.value = false; decision.value = '继续投入' })

function prepare(seed?:TrialSeed) {
  if (seed) draft.value = initial(seed)
  creating.value = true
  error.value = message.value = ''
}
function pin(id:number) {
  if (location.hash.split('?')[0] === '#cn-experiments') {
    history.replaceState(history.state, '', '#cn-experiments?trial=' + id)
  }
}
function select(id:number) {
  pin(id)
  selected.value = id
  message.value = error.value = ''
  creating.value = false
}
async function load(route = false) {
  if (busy.value) return
  busy.value = true
  error.value = message.value = ''
  try {
    data.value = await api.trials()
    if (route) {
      published.value = Number(props.params.get('published')) || 0
      listing.value = Number(props.params.get('listing')) || 0
      const post = data.value.published.find(x => x.id === published.value)
      const item = data.value.listings.find(x => x.id === listing.value)
      const linked = post?.trial_id || item?.trial_id
      const pinned = data.value.items.find(x => x.id === Number(props.params.get('trial')))
      if (pinned) {
        query.value = ''
        selected.value = pinned.id
        creating.value = false
      } else if (post || item) {
        query.value = ''
        selected.value = linked || (running.value.find(x => x.id === selected.value) || running.value[0])?.id || 0
        creating.value = !selected.value
        message.value = linked ? '已定位关联的实验。' : '已选中「' + (post || item)!.title + '」。请选择或创建实验，再确认关联。'
      } else if (listing.value || published.value) {
        message.value = '这条登记已不存在，请重新选择。'
      }
    }
  } catch (e) { error.value = explain(e) }
  finally { busy.value = false }
}
onActivated(() => {
  // Replace the cached draft before painting the form or awaiting the network.
  if (trialSeed.value) {
    prepare(trialSeed.value)
    trialSeed.value = undefined
  }
  void load(true)
})

async function change(action:string, fields:Record<string,unknown>, success:string) {
  if (busy.value) return
  busy.value = true
  error.value = message.value = ''
  const row = current.value
  try {
    const expected = action === 'create' ? {} : {id:row?.id, version:row?.version}
    const result = await api.changeTrial({action, ...expected, ...fields})
    data.value = result
    query.value = ''
    selected.value = result.selected!
    pin(selected.value)
    if (action === 'create') {
      creating.value = false
      draft.value = initial()
    }
    if (action === 'link') published.value = 0
    if (action === 'start') listing.value = 0
    if (action === 'close') closing.value = false
    message.value = success
  } catch (e) { error.value = explain(e) }
  finally { busy.value = false }
}
function startRound() {
  if (pick.value) void change('start', {listing_id:pick.value.id, price_id:pick.value.price_id,
    include_history:!!pick.value.first_round && includeHistory.value}, '试价已开始。改价或更换交付内容时自动结算本轮。')
}
function finish(id:number) {
  if (confirm('确认已核查公开数字并回填累计成交？本轮结束后将保留当前结果。')) {
    void change('finish', {round_id:id}, '已保存本轮结果。')
  }
}
function close(row:Trial) {
  if (confirm('将结束所有进行中的试价并封存当前数字。确认结束实验？')) {
    void change('close', {decision:decision.value, conclusion:notes.value[row.id]}, '实验已结束，结果已封存。')
  }
}
</script>

<template>
  <div class="trial-board">
    <div class="between">
      <div>
        <h2>国内实验</h2>
        <p class="muted">{{ideas.length}} 个机会 · {{running.length}} 项进行中 · {{rows.length - running.length}} 项已结束</p>
      </div>
      <div class="row">
        <button class="text-btn" :disabled="busy" @click="load()"><Glyph name="sync"/>刷新</button>
        <button class="btn primary" :disabled="busy" @click="creating ? creating=false : prepare()">{{creating ? '收起表单' : '＋ 新建实验'}}</button>
      </div>
    </div>
    <div v-if="error || message" class="notice" :class="{error:!!error}" :role="error?'alert':'status'">{{error || message}}</div>
    <form v-if="creating" class="surface detail-pad stacked" @submit.prevent="change('create',draft,'实验已建立。可关联已发布内容或开始闲鱼试价。')">
      <div class="between">
        <h3>这次想验证什么？</h3>
        <SourceLink v-if="draft.url" :url="draft.url">{{draft.observation ? '审阅依据 · 第 '+draft.revision+' 版' : '查看机会依据'}}</SourceLink>
      </div>
      <div class="fields">
        <label class="grow">产品机会<input class="field" list="opportunity-names" v-model.trim="draft.idea" required maxlength="300" placeholder="输入名称或选择已有机会"></label>
        <datalist id="opportunity-names"><option v-for="name in ideas" :key="name" :value="name"/></datalist>
        <label>目标指标<select class="field" v-model="draft.goal">
          <option v-for="(name,key) of goalNames" :key="key" :value="key">{{name}}</option>
        </select></label>
        <label>达标数值<input class="field" type="number" v-model.number="draft.target" required
          :min="draft.goal==='revenue'?0.01:1" :step="draft.goal==='revenue'?0.01:1"></label>
      </div>
      <label>实验假说<textarea class="field" rows="2" v-model="draft.hypothesis" maxlength="1000" required placeholder="谁愿意为哪项服务付费？准备用什么方式验证？"/></label>
      <label>停止条件（可选）<textarea class="field" rows="2" v-model="draft.stop_rule" maxlength="500" placeholder="例如，连续 7 天没有收到有效咨询就停止。"/></label>
      <div class="between">
        <small>同名机会会归在一起。实验记录仅保存在国内版的本机数据库。</small>
        <button class="btn primary" :disabled="busy || !draft.idea.trim() || !draft.hypothesis.trim()">创建实验</button>
      </div>
    </form>
    <div v-else-if="!data && busy" class="state-panel surface">正在读取实验…</div>
    <div v-else-if="!rows.length && data" class="surface empty">
      <Glyph name="chart"/>
      <h2>从一个可验证的机会开始</h2>
      <p>在机会卡或国内线索上发起实验，登记发布和试价后，在这里核对回复、付款和实收。</p>
      <div class="row"><a class="btn primary" href="#ideas">选择产品机会</a><a href="#review" class="btn">查看审阅线索</a></div>
    </div>
    <div v-else-if="data" class="board">
      <aside class="surface">
        <input v-model="query" :disabled="busy" class="field" type="search" aria-label="搜索国内实验" placeholder="搜索机会或假说">
        <p class="muted" v-if="!visible.length">未找到实验</p>
        <button class="choice" v-for="item in visible" :key="item.id" :aria-pressed="current?.id===item.id"
          :disabled="busy" @click="select(item.id)">
          <span class="between"><small>实验 #{{item.id}}</small><span class="badge" :class="{ready:reached(item)}">{{item.decision || (reached(item)?'已达标':'进行中')}}</span></span>
          <b>{{item.idea}}</b>
          <small class="clip">{{item.hypothesis}}</small>
          <small>{{goalNames[item.goal]}} {{count(item)}} / {{item.target}}</small>
        </button>
      </aside>
      <article v-if="current" :key="current.id" class="stacked">
        <section class="surface detail-pad stacked">
          <div class="between">
            <small>机会 #{{current.idea_id}} · 实验 #{{current.id}} · {{stamp(current.opened_at)}} 建立</small>
            <SourceLink v-if="current.url" :url="current.url">{{current.observation ? '审阅依据 · 第 '+current.revision+' 版' : '查看依据'}}</SourceLink>
          </div>
          <div>
            <h2>{{current.idea}}</h2>
            <p class="prose">{{current.hypothesis}}</p>
            <p v-if="current.stop_rule" class="muted">停止条件 · {{current.stop_rule}}</p>
          </div>
          <div class="goal">
            <div class="between"><b>{{goalNames[current.goal]}} {{count(current)}} / {{current.target}}</b>
              <span>{{reached(current) ? '已达标' : '还差 '+Number((current.target-count(current)).toFixed(2))}}</span>
            </div>
            <progress aria-label="达标进度" :value="percent(current)" max="100"/>
          </div>
          <div class="numbers">
            <div v-for="(name,key) in metricNames" :key="key">
              <small>{{name}}</small>
              <strong :class="{negative:(current.totals[key] || 0)<0}">{{current.totals[key] ?? '—'}}</strong>
            </div>
          </div>
          <small>回复按关联发布去重计数，包含关联前的回复。闲鱼数字为各轮增量合计。横线表示尚无记录。</small>
        </section>
        <section class="surface detail-pad stacked">
          <div class="between"><h3>知乎和小红书 · {{current.posts.length}} 条登记</h3><a class="text-btn" href="#cn-tracking">讨论跟进 →</a></div>
          <div v-for="post in current.posts" :key="post.id" class="linked">
            <div><small>{{post.platform}} · {{post.kind}} · {{post.replies}} 条回复</small><br><SourceLink :url="post.url">{{post.title}}</SourceLink></div>
            <button v-if="!current.closed_at" class="text-btn" :disabled="busy" @click="change('unlink',{published_id:post.id},'已解除关联，原发布记录保留。')">解除关联</button>
          </div>
          <div v-if="!current.closed_at && posts.length" class="row">
            <select v-model="published" class="field grow" :disabled="busy" aria-label="选择发布登记">
              <option :value="0">选择已登记的文章、笔记或回帖</option>
              <option v-for="p in posts" :key="p.id" :value="p.id">{{p.platform}} · {{p.title}} · {{p.day}}</option>
            </select>
            <button class="btn" :disabled="busy || !posts.some(x=>x.id===published)" @click="change('link',{published_id:published},'已关联发布。')">关联发布</button>
          </div>
          <small v-else-if="!current.closed_at">暂无未关联的发布。<a href="#cn-posts">登记发帖</a> 或 <a href="#cn-replies">登记回帖</a></small>
        </section>
        <section class="surface detail-pad stacked">
          <div class="between"><h3>闲鱼试价 · {{current.rounds.length}} 轮</h3><a class="text-btn" href="#xianyu">登记与回填 →</a></div>
          <div v-for="round in current.rounds" :key="round.id" class="linked">
            <div>
              <small>{{localTime(round.opened_at)}} 至 {{round.closed_at?localTime(round.closed_at):'现在'}} · {{round.include_history?'含此前累计':'按本轮增量'}}</small>
              <div class="row"><SourceLink :url="round.url">{{round.title}}</SourceLink><b>¥{{round.price}}</b></div>
              <p>{{roundCounts(round.delta)}}</p>
              <details v-if="!round.include_history"><summary>查看起点</summary>{{roundCounts(round.baseline)}}</details>
            </div>
            <button v-if="!round.closed_at" class="text-btn" :disabled="busy" @click="finish(round.id)">结束本轮</button>
            <span v-else class="badge">已结算</span>
          </div>
          <template v-if="!current.closed_at && listings.length">
            <div class="row">
              <select v-model="listing" class="field grow" :disabled="busy" aria-label="选择试价宝贝">
                <option :value="0">选择一件闲鱼宝贝</option>
                <option v-for="l in listings" :key="l.id" :value="l.id">{{l.title}} · ¥{{l.price}}</option>
              </select>
              <button class="btn" :disabled="busy || !pick" @click="startRound">开始试价</button>
            </div>
            <label v-if="pick?.first_round" class="row"><input type="checkbox" v-model="includeHistory">确认此前累计数字全部属于本次实验</label>
            <small v-if="pick">默认从当前累计数起算，未填指标按 0 起算。请先核对并回填已有成交。改价或更换交付内容会结束本轮。</small>
          </template>
          <small v-else-if="!current.closed_at">暂无可开始的新一轮试价。可先<a href="#xianyu">登记宝贝</a>或结束已有轮次。</small>
        </section>
        <section class="surface detail-pad stacked">
          <div v-if="current.closed_at">
            <div class="between"><h3>结论 · {{current.decision}}</h3><small>{{stamp(current.closed_at)}} 已封存</small></div>
            <p class="prose">{{current.conclusion}}</p>
          </div>
          <div v-else class="between">
            <h3>实验复盘</h3>
            <button class="text-btn" :disabled="busy" @click="closing=!closing">{{closing?'收起':'记录结论并结束'}}</button>
          </div>
          <form v-if="closing && !current.closed_at" class="stacked" @submit.prevent="close(current)">
            <label>下一步<select v-model="decision" class="field"><option>继续投入</option><option>调整方向</option><option>停止验证</option></select></label>
            <label>复盘依据<textarea v-model="notes[current.id]" class="field" rows="3" required maxlength="1000" placeholder="结合已核实的反馈、实收与反证，记录决定的理由。"/></label>
            <button class="btn primary" :disabled="busy || !notes[current.id]?.trim()">确认结论</button>
          </form>
          <button v-if="current.closed_at" class="btn" @click="prepare({idea:current.idea,url:current.url,observation:current.observation,revision:current.revision})">同一机会再做实验</button>
        </section>
      </article>
    </div>
  </div>
</template>

<style scoped>
.trial-board,.stacked{display:grid;gap:16px;min-width:0;grid-template-columns:minmax(0,1fr);overflow-wrap:anywhere}
.trial-board p{margin:4px 0 0}
.trial-board .notice{margin:0}
.row,.linked{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
label{display:grid;gap:6px;font-weight:550;font-size:13px;min-width:0}
.field{width:100%;font-weight:400}
textarea{resize:vertical}
.fields{display:grid;grid-template-columns:2fr 1fr 1fr;gap:12px}
.grow{min-width:0;flex:1 1 190px}
.board{display:grid;align-items:start;grid-template-columns:minmax(225px,28%) minmax(0,1fr);gap:18px}
aside{min-width:0;padding:12px;max-height:calc(100vh - 180px);overflow:auto}
.choice{display:grid;gap:5px;grid-template-columns:minmax(0,1fr);width:100%;text-align:left;border-radius:10px;padding:12px;margin-top:6px}
.choice:hover{background:var(--wash)}
.choice[aria-pressed=true]{background:#e9f5ee;box-shadow:inset 3px 0 var(--green)}
.clip{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.prose{line-height:1.75;white-space:pre-line}
.goal{color:var(--green);font-size:14px;display:grid;gap:8px}
progress{width:100%;height:7px;accent-color:var(--green);border:0}
progress::-webkit-progress-bar{background:#e9f2ed;border-radius:6px}
progress::-webkit-progress-value{background:#26946e;border-radius:6px}
.numbers{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));background:var(--wash);border-radius:10px;gap:14px;padding:16px}
.numbers strong{display:block;font-size:clamp(17px,1.4vw,22px)}
.negative{color:#a03b2a}
.linked{justify-content:space-between;border-top:1px solid var(--edge);padding-top:12px;font-size:13px}
.linked>div{flex:1 1 185px;min-width:0}
.linked :deep(a){white-space:normal;text-align:left;overflow-wrap:anywhere}
.linked details{margin-top:6px;color:var(--mute);font-size:12px}
summary{cursor:pointer}
.empty{display:grid;justify-items:center;gap:12px;padding:46px 18px;text-align:center}
.empty .glyph{width:40px;height:40px;background:#eaf4ee;border-radius:12px;padding:9px;color:var(--green)}
.empty p{max-width:440px;color:var(--mute);margin:0 0 6px}
@media(max-width:1100px){.numbers{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:800px){
  .board{grid-template-columns:minmax(0,1fr)}
  aside{max-height:209px}
  .fields{grid-template-columns:repeat(2,minmax(0,1fr))}
  .fields .grow{grid-column:1/-1}
}
@media(max-width:420px){.numbers{padding:11px;gap:8px}.linked .row{align-items:start}.trial-board .detail-pad{padding:14px}}
</style>
