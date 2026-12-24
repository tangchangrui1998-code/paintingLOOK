<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Glyph from '../components/Glyph.vue'
import SaveExperiment from './SaveExperiment.vue'
import TopicLinks from './TopicLinks.vue'
import CaseActions from './CaseActions.vue'
import { useCases } from './cases'
import { repoUrl, type DiscoveryData, type Repository } from './types'
import './discovery.css'

const props = defineProps<{tab: string; data: DiscoveryData; params?: URLSearchParams}>()
const { items:cases, byId, error:caseError, refresh:retryCases } = useCases()
const repos = computed(() => props.data.discovery?.repos || [])
const status = computed(() => props.data.discovery?.status)
const trend = computed(() => props.tab === 'trends')
const signals = computed(() => props.tab === 'signals')
const sampleCount = computed(() => repos.value.filter(r => r.sample).length)
const pools = computed(() => [...new Set(repos.value.map(r => r.pool))].sort())
const dates = computed(() => [...new Set(repos.value.map(r => r.day))].sort().reverse())
const query = ref('')
const pool = ref('')
const day = ref('')
const scope = ref('')
const explain = ref(false)
const columns = computed(() => trend.value
  ? ['日增星', '周增星', '周增 Fork', '周增变化'] : ['Star', 'Fork', '开放问题', '开放 PR'])
const orderings = computed(() => trend.value
  ? ['7 天增星', '昨日以来', '7 天增 Fork', '周增变化'] : ['已抽样优先', '累计 Star', '累计 Fork'])
const sort = ref(0)
const keyword = computed(() => query.value.trim().toLowerCase())

watch([dates, pools], () => {
  if (!dates.value.includes(day.value)) day.value = ''
  if (!pools.value.includes(pool.value)) pool.value = ''
})
function reset() {
  query.value = pool.value = scope.value = day.value = ''
  sort.value = 0
}
watch(() => props.tab, reset)

const rows = computed(() => repos.value
  .filter(repo => (!pool.value || repo.pool === pool.value) && (!day.value || repo.day === day.value)))
const topics = computed(() => rows.value.flatMap(repo => (repo.sample?.topics || [])
  .filter(topic => {
    if (!topic.askers || (scope.value === 'several' && topic.askers < 2)
      || (scope.value === 'pr' && !topic.builders)) return false
    return [topic.topic,repo.name,repo.introZh,...topic.links.map(x => x.title)]
      .join(' ').toLowerCase().includes(keyword.value)
  })
  .map(topic => ({repo, topic})))
  .sort((a,b) => b.topic.askers - a.topic.askers || b.topic.builders - a.topic.builders))

function rank(repo: Repository) {
  return trend.value ? [repo.stars7,repo.stars1,repo.forks7,repo.accel][sort.value]
                     : [Number(!!repo.sample),repo.stars,repo.forks][sort.value]
}
const sorted = computed(() => rows.value
  .filter(r => [r.name,r.language,r.intro,r.introZh].join(' ').toLowerCase().includes(keyword.value))
  .sort((a,b) => (rank(b) ?? -Infinity) - (rank(a) ?? -Infinity)))
const count = computed(() => signals.value ? topics.value.length : sorted.value.length)
const comparison = computed(() => sorted.value.filter(x => rank(x) != null).length)
const placeholder = computed(() => signals.value ? '搜索主题、仓库或原帖' : '搜索仓库、语言或简介')

function numbers(repo: Repository) {
  return trend.value ? [repo.stars1,repo.stars7,repo.forks7,repo.accel] :
    [repo.stars,repo.forks,repo.sample?.issues,repo.sample?.prs]
}
function format(value: number | null | undefined) {
  if (value == null) return '—'
  return (trend.value && value > 0 ? '+' : '') + value.toLocaleString('zh-CN')
}
const links = [['仓库',''],['Issues','/issues'],['Pull requests','/pulls'],['Fork 列表','/forks']]
</script>

<template>
  <div class="discovery">
    <div v-if="caseError" role="alert" class="notice error">{{caseError}} <button class="text-btn" @click="retryCases">重新读取</button></div>
    <div v-if="status?.problems?.length" class="notice error" role="status">
      {{status.attempt}} · {{status.domain && status.domain!=='all' ? status.domain+' · ' : ''}}部分采集失败，保留了可用记录。{{status.problems.join('，')}}
    </div>
    <div v-else-if="status?.sampled===0 && status.attempt" class="notice" role="status">
      {{status.attempt}} · {{status.domain && status.domain!=='all' ? status.domain : '全部领域'}}本次搜索完成，没有匹配仓库。{{repos.length?'列表中保留了其他采集范围的结果。':''}}
    </div>
    <div class="scope">
      <div class="summary">
        <span><b>{{repos.length}}</b> 个仓库</span>
        <span><b>{{sampleCount}}</b> 个有讨论样本</span>
        <a href="#repo-cases" class="text-btn">开源案例 · {{cases.length}} →</a>
        <span v-if="dates.length">快照 {{dates.join(' / ')}}</span>
      </div>
      <button class="text-btn method-toggle" :aria-expanded="explain" aria-controls="sc-method" @click="explain=!explain">
        采样说明<Glyph name="right"/>
      </button>
      <div id="sc-method" v-show="explain" class="method">
          <p v-if="trend">按同一仓库 ID 比较北京时间的每日快照。周增变化为本周净增减去前一周净增，缺少对应日期时显示 —。</p>
          <p v-else-if="signals">按同一仓库和主题的开放 Issue 发起账号数排序。标题匹配可能混入公告和不同问题，请阅读原帖后再验证。只有 PR 的主题保留在仓库观察中。</p>
          <p v-else>近 30 天新仓库。高星组按 Star 取前 30，小众组在 30 至 499 星的仓库中按 Fork 取前 20。Fork 数无法说明有多少人实际做了改动。</p>
          <p>每轮最多抽查 6 个仓库，每库从最新 60 条 Issue 和 PR 统计近 30 天创建的开放项，排除已识别的机器人。未抽样项显示 —。</p>
      </div>
    </div>
    <div class="controls">
      <label class="search">
        <Glyph name="search"/>
        <input v-model="query" type="search" :aria-label="placeholder" :placeholder="placeholder"/>
      </label>
      <select v-if="signals" v-model="scope" aria-label="讨论范围">
        <option value="">全部线索</option>
        <option value="several">至少两个 Issue 账号</option>
        <option value="pr">同时有 PR</option>
      </select>
      <template v-else>
        <select v-model="pool" aria-label="项目分组">
          <option value="">全部项目</option>
          <option v-for="name in pools" :key="name">{{name}}</option>
        </select>
        <select v-model="sort" aria-label="排序方式">
          <option v-for="(label,index) of orderings" :key="label" :value="index">{{label}}</option>
        </select>
      </template>
      <select v-if="dates.length > 1" v-model="day" aria-label="仓库快照日期">
        <option value="">全部快照日期</option>
        <option v-for="d in dates" :key="d">{{d}}</option>
      </select>
      <small role="status">{{count}} {{signals ? '组线索' : '条'}}<template v-if="trend && comparison"> · {{comparison}} 条可比较</template></small>
    </div>
    <div v-if="!count" class="surface empty">
      <Glyph name="code"/>
      <h3>{{!repos.length ? '暂时没有仓库快照' : signals ? '此范围没有可复核的开放讨论' : '没有匹配的仓库'}}</h3>
      <p v-if="!repos.length">采集新线索后可在这里查看 GitHub 仓库及讨论。</p>
      <button v-else-if="keyword || scope || day || pool" class="btn" @click="reset">清除筛选</button>
      <a v-else-if="signals" class="btn" href="#repos">查看仓库</a>
    </div>

    <div v-else-if="signals" class="surface results">
      <details v-for="({repo,topic},i) in topics" :key="repo.name + ':' + topic.topic" :open="i===0">
        <summary class="signal-title">
          <Glyph name="right"/>
          <span>
            <span class="topic-label"><b>{{topic.topic}}</b><span class="muted">{{repo.name}}</span></span>
            <span class="sc-purpose">{{repo.introZh || '中文简介待补充'}}</span>
          </span>
          <span class="signal-count">
            <span class="badge" :class="{ready:topic.askers>1}">{{topic.askers}} 个 Issue 账号</span>
            <small>{{repo.sample?.day}}</small>
          </span>
        </summary>
        <div class="detail">
          <TopicLinks :name="repo.name" :topic="topic"/>
          <CaseActions :id="repo.id" :name="repo.name"/>
        </div>
      </details>
    </div>

    <template v-else>
      <p v-if="trend && !comparison" class="notice">当前没有可比较的同仓库快照。每日采集后可查看变化，缺少基线时显示 —。</p>
      <div class="surface results">
        <div class="sc-grid sc-head">
          <span>仓库</span>
          <span v-for="label of columns" :key="label">{{label}}</span>
        </div>
        <details v-for="repo in sorted" :key="repo.id || repo.name">
          <summary class="sc-grid">
            <span class="repo-title">
              <Glyph name="right"/>
              <span>
                <b>{{repo.name}}</b>
                <span v-if="byId.get(repo.id)?.flagged" class="badge watch">★ 已关注</span>
                <span class="sc-purpose" :class="{ muted: !repo.introZh }">{{repo.introZh || '中文简介待补充'}}</span>
                <small class="repo-meta">
                  <span>{{repo.pool}}</span><span>{{repo.language}}</span><time>{{repo.day}}</time>
                  <span v-if="repo.sample && repo.sample.day!==repo.day">讨论采样 {{repo.sample.day}}</span>
                </small>
              </span>
            </span>
            <span v-for="(num,i) in numbers(repo)" :key="columns[i]" class="metric"
                  :class="{ muted:num==null, gain:trend && (num ?? 0)>0, loss:trend && (num ?? 0)<0 }">
              <small>{{columns[i]}}</small>{{format(num)}}
            </span>
          </summary>
          <div class="detail">
            <p v-if="repo.intro && repo.intro!==repo.introZh">{{repo.intro}}</p>
            <small>创建于 {{repo.created}} · 许可标识 {{repo.license || '待核对'}} · 复用前需另查许可证</small>
            <div class="links">
              <a v-for="[caption,path] in links" :key="caption" :href="repoUrl(repo.name) + path" target="_blank" rel="noopener noreferrer">
                {{caption}}<Glyph name="open"/>
              </a>
              <SaveExperiment :title="repo.name" :url="repoUrl(repo.name)" note="查看独立用户的重复问题，复查免费替代与已解决项。"/>
              <CaseActions :id="repo.id" :name="repo.name"/>
            </div>
            <template v-if="repo.sample">
              <p class="sample">{{repo.sample.day}} 抽样 · 近 30 天创建 · 已关闭问题 {{repo.sample.closed}}{{repo.sample.capped ? ' · 达到 60 条抽样上限' : ''}}</p>
              <TopicLinks v-for="topic of repo.sample.topics" :key="topic.topic" :name="repo.name" :topic="topic" show-title/>
            </template>
          </div>
        </details>
      </div>
    </template>
  </div>
</template>
