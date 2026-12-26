<script setup lang="ts">
import { computed, ref } from 'vue'
import Toolbar from './Toolbar.vue'
import SourceLink from './SourceLink.vue'
import Glyph from '../components/Glyph.vue'
import { matches, options, type Product, type Change } from './types'

const props = defineProps<{products: Product[]; changes: Change[]}>()
const query = ref('')
const group = ref('')
const feedback = ref(false)
const groups = computed(() => options(props.products.map(p => p.group)))
const visible = computed(() => props.products.filter(p => (!group.value || p.group === group.value) &&
  (!feedback.value || p.review) && matches(query.value, [p.name,p.feature,p.alternative,p.group,p.complaint,p.price])))
function reset() {
  query.value = group.value = ''
  feedback.value = false
}
</script>

<template>
  <details class="history surface">
    <summary>
      <strong>快照变化</strong><span class="badge">{{changes.length}}</span>
      <small>按核查日期对比报价、功能和反馈</small>
      <Glyph class="mk-fold" name="right"/>
    </summary>
    <p v-if="!changes.length" class="mk-hint">首轮记录作为基线，后续核查中尚未记录到变化。</p>
    <div v-for="(change, i) in changes" :key="i" class="change">
      <div>
        <small>{{change.date}}</small>
        <h3>{{change.name}}</h3>
      </div>
      <div>
        <small>{{change.field}}</small>
        <p><del>{{change.old || '未收录'}}</del> → {{change.new || '未收录'}}</p>
      </div>
      <SourceLink :url="change.url">核查</SourceLink>
    </div>
  </details>
  <Toolbar v-model="query" hint="搜索产品或功能" :count="visible.length" unit="款" empty="没有匹配的竞品" @reset="reset">
    <select v-model="group" aria-label="竞品类别">
      <option value="">全部类别</option>
      <option v-for="value in groups" :key="value">{{value}}</option>
    </select>
    <select v-model="feedback" aria-label="反馈筛选">
      <option :value="false">全部产品</option>
      <option :value="true">有用户反馈</option>
    </select>
  </Toolbar>
  <div v-if="visible.length" class="mk-grid">
    <article v-for="product in visible" :key="product.name" class="surface mk-card">
      <div class="between">
        <h2>{{product.name}}</h2>
        <span class="badge">{{product.group}}</span>
      </div>
      <p class="mk-target">{{product.feature}}</p>
      <dl class="mk-fields">
        <dt>报价</dt><dd class="price">{{product.price || '未记录'}}</dd>
        <dt>替代方案</dt><dd>{{product.alternative || '未记录'}}</dd>
        <dt>用户反馈</dt><dd :class="{muted: !product.complaint}">{{product.complaint || '尚未收集'}}</dd>
      </dl>
      <div class="mk-links">
        <a class="text-btn" :href="'#compare?product='+encodeURIComponent(product.name)">对照竞品<Glyph name="right"/></a>
        <SourceLink :url="product.url">{{product.recorded}} · 产品来源</SourceLink>
        <SourceLink v-if="product.review" :url="product.review">反馈原文</SourceLink>
      </div>
    </article>
  </div>
</template>

<style scoped>
.history{overflow:hidden}
summary{padding:14px 18px;display:flex;gap:8px;align-items:center}
summary small{margin-left:6px}
summary .mk-fold{margin-left:auto}
.change,.history>.mk-hint{padding:14px 18px;border-top:1px solid var(--edge)}
.change{display:grid;grid-template-columns:minmax(120px,20%) minmax(0,1fr) auto;gap:12px}
.change del{color:var(--mute)}
.price{color:var(--green);font-weight:550}
@media(max-width:600px){
  summary small{display:none}
  .change{grid-template-columns:minmax(0,1fr) auto}
  .change div:nth-child(2){grid-area:2/1/3/3}
}
</style>
