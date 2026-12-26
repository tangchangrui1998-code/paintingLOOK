<script setup lang="ts">
import { computed, ref } from 'vue'
import { fact, repository, snippet } from './display'
import { changeLabel, paymentLabels } from './insights'
import { blankRule, locked, rules, upsert } from '../monitor/rules'
import { stages } from '../api'
import { viewReview, type Evidence } from '../discovery/experiments'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import Glyph from '../components/Glyph.vue'
import { sourceUrl } from '../market/types'
import type { Topic, Reference } from './types'

const props = defineProps<{topic: Topic; references: Reference[]; previousStart:string; previousEnd:string}>()
const peak = computed(() => Math.max(props.references.length,props.topic.previous ?? 0,1))
const count = ref(4)
// Experiments store only the original link and version information, never
// transient scores, excerpts, or review state from the overview.
const evidence = computed<Evidence[]>(() => props.references.map(
  ({title, url, identity, revision, fingerprint, observation}) =>
    ({title, url, identity, revision, fingerprint, observation})))
const platforms = computed(() => new Set(props.references.map(r => r.source)).size)

const followed = computed(() => rules.value.find(rule => rule.topic === props.topic.key))
const failure = ref('')
function follow() {
  failure.value = upsert({...blankRule(props.topic.domain), name: props.topic.title, topic: props.topic.key})
}
</script>

<template>
  <article class="surface detail-pad topic-detail">
    <div class="headline">
      <div>
        <div class="meta">
          <span class="badge watch">{{topic.domain}}</span>
          <small>{{platforms}} 个来源 · {{references.length}} 条证据</small>
          <a v-if="followed" class="text-btn track" :href="'#monitor?rule='+followed.id">
            <Glyph name="check"/>查看监测<Glyph name="right"/>
          </a>
          <button v-else class="text-btn track" :disabled="locked" @click="follow">
            <Glyph name="bookmark"/>关注主题
          </button>
        </div>
        <h2>{{topic.title}}</h2>
      </div>
      <div class="dial" :style="{'--value': topic.score+'%'}" :aria-label="'核查优先级 '+topic.score+' 分，满分 100 分'">
        <strong>{{topic.score}}</strong><span>优先级</span>
      </div>
    </div>
    <p v-if="failure" class="error" role="alert">{{failure}} <a href="#monitor">管理监测</a></p>
    <section v-if="previousStart" class="periods" aria-label="代表证据变化">
      <div class="between"><b>{{changeLabel(topic)}}</b><small>上期 {{previousStart}} 至 {{previousEnd}}</small></div>
      <div class="bar"><small>本期</small><i><span :style="{width:100*references.length/peak+'%'}"/></i><b>{{references.length}}</b></div>
      <div class="bar"><small>上期</small><i><span :style="{width:100*(topic.previous || 0)/peak+'%'}"/></i><b>{{topic.previous ?? '—'}}</b></div>
      <small>该领域本期共 {{topic.domain_total}} 条样本，{{topic.previous == null ? '缺少上期样本' : '上期共 '+topic.previous_domain_total+' 条'}}。采集覆盖会影响比较。</small>
    </section>
    <details class="factors">
      <summary>评分依据 <span>满分 100 · 仅用于核查排序</span></summary>
      <div v-for="part in topic.factors" :key="part.label" class="factor">
        <b>{{part.label}}</b>
        <meter :value="part.points" min="0" :max="part.maximum" :aria-label="part.label"/>
        <span>{{part.points}} / {{part.maximum}}</span>
        <small>{{part.reason}}</small>
      </div>
    </details>
    <div class="prompt">
      <div class="between">
        <h3><Glyph name="ideas"/>建议追问</h3>
        <SaveExperiment :title="topic.title" :domain="topic.domain" :evidence="evidence"
                        :note="topic.next_step" :origin="'overview/'+topic.key"/>
      </div>
      <p>{{topic.next_step}}</p>
      <div>{{topic.caveat}}</div>
    </div>
    <h3 class="sources">关联证据 <small>{{references.length}}</small></h3>
    <section v-for="item in references.slice(0, count)" :key="item.observation" class="record">
      <div class="between">
        <div class="meta">
          <b>{{item.source}}<template v-if="repository(item.url)"> · {{repository(item.url)}}</template></b>
          <small>{{item.date}}</small>
          <span v-if="item.payment" class="badge partial">{{paymentLabels[item.payment]}}</span>
          <span v-if="item.stage!=='pending'" class="badge" :class="item.stage">{{stages[item.stage]}}</span>
        </div>
        <div class="links">
          <a v-if="sourceUrl(item.url)" :href="sourceUrl(item.url)" target="_blank" rel="noopener noreferrer">原文<Glyph name="open"/></a>
          <button class="text-btn" @click="viewReview(item)">审阅<Glyph name="right"/></button>
        </div>
      </div>
      <button class="record-title" @click="viewReview(item)">{{fact(item) || item.title}}</button>
      <p v-if="item.summary"><span>模型初筛 · </span>{{item.summary}}</p>
      <p v-else-if="snippet(item)">{{snippet(item)}}</p>
      <p v-if="item.alternative"><span>已有方案 · 模型初筛</span>{{item.alternative}}</p>
    </section>
    <button v-if="count<references.length" class="text-btn more" @click="count+=6">查看更多证据 · 还有 {{references.length-count}} 条</button>
  </article>
</template>

<style scoped>
.topic-detail{min-width:0;overflow-wrap:anywhere}
.periods{margin-top:15px;font-size:12px}
.periods b{color:var(--green);font-weight:600}
.bar{display:grid;grid-template-columns:auto minmax(0,1fr) 36px;gap:10px;align-items:center;margin:4px 0}
.bar i,.bar span{display:block;height:6px;border-radius:4px;background:#edf2ef}
.bar span{background:#309371}
.bar+.bar span{background:#92b6ab}
.headline,.meta,.links,.links a,.prompt h3{display:flex;align-items:center;gap:9px}
.headline{justify-content:space-between;gap:12px}
.meta{flex-wrap:wrap;gap:5px 9px}
.track{font-size:12px;gap:3px}
.track .glyph{height:14px;width:14px}
.headline h2{font-size:clamp(18px,1.7vw,24px);line-height:1.35;margin-top:9px}
.dial{width:76px;height:76px;border-radius:50%;flex:none;display:flex;flex-direction:column;align-items:center;justify-content:center;color:var(--green);line-height:1.15;background:radial-gradient(closest-side,white 86%,transparent 88%),conic-gradient(#188364 var(--value),#e7efeb 0)}
.dial strong{font-size:25px;letter-spacing:-.04em}
.dial span{font-size:11px;margin-top:1px}
.factors{margin:12px 0 18px;font-size:13px}
summary{cursor:pointer;color:var(--green);font-weight:550}
summary span{font-size:12px;font-weight:400;margin-left:6px;color:var(--mute)}
.factor{display:grid;grid-template-columns:auto 1fr 56px;align-items:center;gap:3px 12px;margin-top:12px}
.factor small{grid-column:1/-1}
.factor span{text-align:right}
meter{width:100%;border:none;background:none}
meter::-webkit-meter-bar{border:none;background:#eaf0ed;height:6px}
meter::-webkit-meter-optimum-value{background:#41967c}
.prompt{background:#f0f7f3;border-radius:10px;padding:16px 18px;color:#385f54;font-size:13px}
.prompt h3{font-size:13px;color:var(--green);gap:5px}
.prompt p{font-size:16px;line-height:1.55;font-weight:600;margin:8px 0 5px;color:var(--ink)}
.prompt :deep(.sc-save){background:#fff;border:1px solid #c6dfd5}
.sources{margin-top:24px;padding-bottom:10px}
.sources small{margin-left:4px}
.record{border-top:1px solid var(--edge);padding:16px 0}
.record:last-child{padding-bottom:0}
.record .meta b{font-size:12px;font-weight:600;color:#44605a}
.links{gap:14px}
.links a{color:var(--mute);gap:4px;font-size:13px}
.links .glyph{width:14px;height:14px}
.links a:hover,.record-title:hover{color:var(--green);text-decoration:underline}
.record-title{margin-top:7px;text-align:left;font-weight:600;display:block;max-width:100%;overflow-wrap:anywhere}
.record p{font-size:13px;color:#586b66;line-height:1.65;margin:5px 0 0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.more{margin:8px auto 0;display:flex}
@media(max-width:500px){.prompt{padding:12px}.dial{width:64px;height:64px}.dial strong{font-size:21px}.prompt p{font-size:15px}.meta{gap:4px 6px}.links{gap:8px}}
</style>
