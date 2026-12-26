<script setup lang="ts">
import { computed } from 'vue'
import { aiLabels, localTime, stages, type Observation, type Review } from '../api'
import Glyph from './Glyph.vue'
import InlineTranslation from './InlineTranslation.vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import { domainNames } from '../domains'

const props = defineProps<{item: Observation; draft?: Review; saving: boolean; error?: string; classifying:boolean}>()
const emit = defineEmits<{save: [id: number]; draft: [id: number, draft?: Review]; classify:[item:Observation,domain:string]}>()
function classify(event:Event) {
  const select = event.target as HTMLSelectElement
  const value = select.value
  select.value = props.item.domain || ''
  emit('classify', props.item, value)
}
const codex = computed(() => props.item.reviews.codex)
const original = computed<Review>(() => ({
  stage:'pending', note:'', revision:props.item.revision, ...props.item.reviews.user,
  review_version:props.item.review_version ?? 0,
}))
const current = computed(() => props.draft || original.value)
const outdated = computed(() => current.value.revision !== props.item.revision)
const changed = computed(() => current.value.review_version !== original.value.review_version)
const canSave = computed(() => props.draft && !props.saving && !outdated.value && !changed.value)
const labels = { scenario: '使用场景', problem: '遇到的问题', alternative: '现有做法', payment: '支出线索' }
const url = computed(() => {
  try {
    const target = new URL(props.item.url)
    if (['https:', 'http:'].includes(target.protocol) && !target.username && !target.password) return target.href
  } catch { /* Local evidence may have no public URL. */ }
})
function edit(change: Partial<Review>) {
  // Retain the revision first seen by the writer across polling, filtering and further edits.
  const {stage, note, revision, review_version} = { ...current.value, ...change }
  const clean = stage === original.value.stage && note === original.value.note && revision === original.value.revision
  emit('draft', props.item.id, clean ? undefined : {stage, note, revision, review_version})
}
</script>

<template>
  <article class="evidence surface detail-pad">
    <div class="between">
      <span class="source">{{item.source}}<small>{{item.kind}} · {{item.date}} · 第 {{item.revision}} 版</small></span>
      <div class="references">
        <a v-if="url" class="text-btn" :href="url" target="_blank" rel="noopener noreferrer">查看原文<Glyph name="open"/></a>
        <a v-if="url && item.kind==='竞品记录'" class="text-btn" :href="'#compare?product='+encodeURIComponent(item.title)">对照竞品</a>
        <a v-else-if="url && ['需求证据','GitHub 议题','公开讨论'].includes(item.kind)" class="text-btn"
           :href="'#compare?observation='+item.id+'&version='+encodeURIComponent(item.fingerprint)">查找关联竞品</a>
        <SaveExperiment :url="url && item.url" :title="item.title" :domain="item.domain" :observation="item.id"
          :identity="item.identity" :fingerprint="item.fingerprint" :revision="item.revision"/>
      </div>
    </div>
    <h2>{{ item.title }}</h2>
    <div v-if="item.domain" class="overview">
      <div class="classification">
        <select :value="item.domain" @change="classify" :disabled="classifying || saving" aria-label="调整这条线索的领域" title="更改后立即保存，新版本会保留你的选择">
          <option v-for="d in domainNames" :key="d" :value="d">{{d}}</option>
        </select>
        <small>{{item.domain_source==='manual'?'手动指定':'自动分类'}}</small>
        <button v-if="item.domain_source==='manual'" class="text-btn" :disabled="classifying || saving" @click="emit('classify',item,'')">恢复自动</button>
      </div>
      <span v-if="item.intro_zh && item.intro_source!=='模型初筛' && item.intro_zh!==item.title && item.intro_zh!==item.excerpt">
        <small v-if="item.intro_source && item.intro_source!=='待补充'">{{item.intro_source}} · </small>{{item.intro_zh}}
      </span>
    </div>
    <div v-if="item.excerpt" class="excerpt">{{item.excerpt}}</div>
    <InlineTranslation :item="item"/>
    <section class="analysis">
      <div class="between">
        <h3><Glyph name="magic"/>模型初筛</h3>
        <span :class="['badge', item.ai_status]">{{aiLabels[item.ai_status]}}</span>
      </div>
      <template v-if="item.analysis">
        <p>{{item.analysis.summary}}</p>
        <dl>
          <template v-for="(label, key) in labels" :key="key">
            <dt>{{label}}</dt><dd>{{item.analysis[key] || '原文未提及'}}</dd>
          </template>
        </dl>
        <div v-if="item.analysis.tags.length" class="tags">
          <span v-for="tag in item.analysis.tags" :key="tag">{{tag}}</span>
        </div>
      </template>
      <p v-else-if="item.ai_status === 'failed'">初筛失败，仍可查阅原文并独立记录判断。</p>
      <p v-else-if="item.ai_status === 'excluded'">这条资料不送交模型处理，可直接审阅原文。</p>
      <p v-else>尚无初筛结果，可先根据原文审阅。</p>
    </section>

    <form @submit.prevent="canSave && emit('save', item.id)">
      <div class="between">
        <h3>我的审阅</h3>
        <small v-if="draft">草稿未保存</small>
        <small v-else-if="item.reviews.user">{{localTime(item.reviews.user.updated_at)}} 更新</small>
      </div>
      <div v-if="outdated" class="conflict" role="status">
        <span>{{ draft ? '草稿' : '上次审阅' }}基于第 {{current.revision}} 版。请核对上方第 {{item.revision}} 版原文。</span>
        <button type="button" class="text-btn" :disabled="saving" @click="edit({revision:item.revision})">已核对新版，沿用当前判断</button>
      </div>
      <div v-if="changed" class="conflict" role="status">
        <span>其他窗口已保存「{{stages[original.stage]}}」 · 第 {{original.revision}} 版</span>
        <span v-if="original.note" class="latest-note">{{original.note}}</span>
        <button type="button" class="text-btn" :disabled="saving" @click="emit('draft',item.id)">采用已保存的判断</button>
        <button type="button" class="text-btn" :disabled="saving"
                @click="edit({review_version:original.review_version})">已核对，保留我的草稿</button>
      </div>
      <div class="stage-choice" role="group" aria-label="设置审阅阶段">
        <button v-for="(label, key) in stages" :key="key" type="button" class="btn" :disabled="saving"
                :aria-pressed="current.stage === key" @click="edit({stage:key})">{{label}}</button>
      </div>
      <textarea aria-label="审阅笔记" rows="3" maxlength="2000" :disabled="saving" :value="current.note"
                @keydown.meta.enter.prevent="canSave && emit('save',item.id)"
                @keydown.ctrl.enter.prevent="canSave && emit('save',item.id)"
                placeholder="记下判断依据、疑问或下一步验证计划…" @input="edit({note: ($event.target as HTMLTextAreaElement).value})"></textarea>
      <p v-if="error" role="alert" class="error">{{error}}</p>
      <div class="form-actions">
        <small>{{current.note.length}} / 2000</small>
        <button v-if="draft" type="button" class="text-btn" :disabled="saving" @click="emit('draft', item.id)">撤销更改</button>
        <button class="btn primary" type="submit" title="⌘ / Ctrl + Enter 保存" :disabled="!canSave">{{saving ? '保存中…' : '保存审阅'}}</button>
      </div>
    </form>
    <section class="codex">
      <div class="between">
        <h3>Codex 审阅 <span v-if="codex" :class="['badge',codex.stage]">{{ stages[codex.stage] }}</span></h3>
        <small>{{codex ? localTime(codex.updated_at) + ' 更新' : '尚未审阅'}}</small>
      </div>
      <small v-if="codex && codex.revision !== item.revision">Codex 的判断基于第 {{codex.revision}} 版，原文已更新。</small>
      <p v-if="codex?.note">{{codex.note}}</p>
    </section>
  </article>
</template>

<style scoped>
.evidence{overflow-wrap:anywhere}
.references{display:flex;min-width:0;max-width:100%;align-items:center;gap:13px;flex-wrap:wrap}
.source,.tags,.stage-choice,.form-actions,h3{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.source{font-weight:600;color:var(--green);font-size:13px}
.source small{font-weight:400}
.evidence .text-btn{white-space:nowrap}
.evidence h2{font-size:clamp(19px,1.6vw,24px);line-height:1.35;margin:12px 0}
.overview{display:flex;gap:6px 10px;align-items:baseline;flex-wrap:wrap;color:#466158;font-size:13px;margin-bottom:10px}
.classification{display:flex;align-items:center;flex-wrap:wrap;gap:7px}
.classification select{background:#eaf5f1;color:#1e584c;border:1px solid #d2e8e0;border-radius:7px;font-size:13px;padding:4px 6px}
.classification small{color:var(--mute)}
.excerpt,.codex p{white-space:pre-wrap;line-height:1.75;color:#445652}
.excerpt{max-height:220px;overflow:auto}
.analysis{background:#f3f8f6;border:1px solid #e2ede7;border-radius:10px;padding:16px;margin:20px 0 24px;color:#334d44}
.analysis h3{color:#1e5e4a}
p{margin:10px 0 0}
dl{display:grid;grid-template-columns:5.6em 1fr;gap:6px 8px;font-size:13px;margin:14px 0 0}
dt{color:var(--mute)}
dd{margin:0}
.tags{margin-top:14px}
.tags span{font-size:12px;background:#e0eee7;padding:2px 8px;border-radius:5px}
.stage-choice{margin:12px 0}
.conflict{display:flex;align-items:center;flex-wrap:wrap;gap:5px 12px;padding:12px;margin:10px 0;border-radius:8px;background:#fff5e1;color:#81530e;font-size:13px}
.latest-note{width:100%;white-space:pre-wrap}
.stage-choice .btn{padding:7px 13px;color:#54665f;font-size:13px}
.stage-choice [aria-pressed=true]{border-color:var(--green);color:var(--green);background:#edf8f4}
textarea{display:block;padding:12px;width:100%;line-height:1.65;border:1px solid #d5dfda;border-radius:8px;resize:vertical;color:inherit;min-height:76px}
.form-actions{margin-top:12px;gap:14px}
.form-actions small{margin-right:auto}
.codex{border-top:1px solid var(--edge);margin-top:22px;padding-top:18px}
@media(max-width:490px){
  .analysis{padding:12px}
  .stage-choice{display:grid;grid-template-columns:1fr 1fr;gap:6px}
  .stage-choice .btn{padding:7px 9px;font-size:12px}
}
</style>
