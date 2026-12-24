<script setup lang="ts">
import { computed, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import SaveExperiment from '../discovery/SaveExperiment.vue'
import Toolbar from './Toolbar.vue'
import SourceLink from './SourceLink.vue'
import { matches, options, type CaseStudy } from './types'

const props = defineProps<{cases: CaseStudy[]}>()
const query = ref('')
const area = ref('')
const areas = computed(() => options(props.cases.map(c => c.area)))
const visible = computed(() => props.cases
  .filter(c => (!area.value || c.area === area.value) &&
    matches(query.value, [c.name, c.area, c.title, c.amount, c.basis, c.design, c.path, c.limits, c.test, c.recorded, ...c.urls]))
  .sort((a,b) => b.recorded.localeCompare(a.recorded)))
</script>

<template>
  <Toolbar v-model="query" hint="搜索产品、渠道或推广动作" :count="visible.length" unit="个案例"
           empty="没有匹配的收入案例" @reset="query = area = ''">
    <select v-model="area" aria-label="方向">
      <option value="">所有方向</option>
      <option v-for="value in areas" :key="value">{{value}}</option>
    </select>
  </Toolbar>
  <p v-if="visible.length" class="mk-hint">各案例的收入周期和核实方式不同。展开查看收入依据、产品设计和获客过程。</p>
  <section v-if="visible.length" class="surface mk-list" aria-label="收入案例">
    <details v-for="(item, index) in visible" :key="item.name" :open="index === 0">
      <summary>
        <strong>{{item.name}}</strong>
        <span class="category">{{item.area}}</span>
        <span class="amount">{{item.amount}}</span>
        <Glyph class="mk-fold" name="right"/>
      </summary>
      <div class="case">
        <div class="context">
          <h2>{{item.title}}</h2>
          <small>收录于 {{item.recorded}}</small>
        </div>
        <p class="basis">{{item.basis}}</p>
        <dl class="mk-fields">
          <dt>产品设计</dt><dd>{{item.design}}</dd>
          <dt>获客动作</dt><dd>{{item.path}}</dd>
          <dt>局限</dt><dd>{{item.limits}}</dd>
          <dt>可借鉴</dt><dd>{{item.test}}</dd>
        </dl>
        <div class="mk-links">
          <SourceLink v-for="(url, i) in item.urls" :key="url" :url="url">来源 {{i + 1}}</SourceLink>
          <SaveExperiment :title="item.name" :origin="'income/'+item.name" :note="item.test"
                          :evidence="item.urls.map((url,i) => ({url,title:item.name+' · 来源 '+(i+1)}))"/>
        </div>
      </div>
    </details>
  </section>
</template>

<style scoped>
summary{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,.8fr) minmax(0,1.6fr) auto;gap:8px 20px;align-items:center;padding:18px 22px}
summary strong{font-size:16px}
details[open] summary{background:#f0f7f4}
.category{font-size:13px;color:var(--mute)}
.amount{color:var(--green);font-weight:600;text-align:right}
.case{display:grid;gap:18px;padding:22px}
.context{display:flex;gap:6px 16px;align-items:baseline;justify-content:space-between;flex-wrap:wrap}
.context h2{font-size:17px}
.basis{background:var(--wash);border-left:3px solid #90bdaa;padding:10px 14px;color:#475d55;font-size:13px}
@media(max-width:740px){
  summary{grid-template-columns:minmax(0,1fr) auto auto;gap:5px 9px;padding:16px}
  .amount{grid-row:2;grid-column:1/-1;text-align:left}
  .category{max-width:120px;text-align:right}
  .case{padding:16px;gap:14px}
}
</style>
