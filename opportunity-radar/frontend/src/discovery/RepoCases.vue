<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import CaseActions from './CaseActions.vue'
import { useCases } from './cases'
import { repoUrl } from './types'
import SourceLink from '../market/SourceLink.vue'
import SaveExperiment from './SaveExperiment.vue'

const props = defineProps<{params:URLSearchParams}>()
const {items,ready,error,refresh}=useCases()
const filter=ref('')
const focus=computed(()=>props.params.get('id'))
watch(focus,()=>{filter.value=''})
const fields={product:'用户和问题',design:'产品设计',distribution:'推广与获客',monetization:'变现证据',limits:'局限与反证',test:'可以怎样验证'}
const visible=computed(()=>items.value.filter(x=>!filter.value || (filter.value==='flag'?x.flagged:
  filter.value==='pending'?!!x.requested:!!x.study)).sort((a,b)=>
  Number(String(b.id)===focus.value)-Number(String(a.id)===focus.value) ||
  (b.study?.date||b.requested||b.day).localeCompare(a.study?.date||a.requested||a.day)))
</script>
<template>
  <div class="repo-cases">
    <div class="between">
      <div class="filters">
        <select class="field" v-model="filter" aria-label="开源案例进度">
          <option value="">全部记录</option><option value="flag">感兴趣</option>
          <option value="pending">等待拆解</option><option value="done">已完成</option>
        </select>
        <small>{{visible.length}} 个仓库</small>
      </div>
      <a href="#repos" class="text-btn">去开源发现 →</a>
    </div>
    <p class="muted">点「请 Codex 拆解」后，仓库会进入每日调研队列。只有核实过的内容才会写入案例。</p>
    <div class="notice error" v-if="error">{{error}} <button class="text-btn" @click="refresh">重试</button></div>
    <section class="state-panel surface" v-else-if="!ready">正在读取开源案例…</section>
    <section v-else-if="!visible.length" class="state-panel surface">
      {{items.length?'该筛选下暂无记录。':'在开源发现里展开仓库，点「感兴趣」收藏，或直接请 Codex 拆解。'}}
    </section>
    <article class="surface detail-pad" v-for="item in visible" :key="item.id">
      <div class="between">
        <div class="filters">
          <h2><a :href="repoUrl(item.name)" target="_blank" rel="noopener noreferrer">{{item.name}}</a></h2>
          <small>{{item.domain}}</small>
          <span class="badge" :class="{ready:item.study}">{{item.study?'已拆解':item.requested?'等待拆解':'已关注'}}</span>
        </div>
        <CaseActions :id="item.id" :name="item.name" in-library/>
      </div>
      <p>{{item.intro || '暂未收录仓库说明'}}</p>
      <small>{{item.study?'拆解于 '+item.study.date:item.requested?'排队于 '+item.requested:'仓库快照 '+item.day}}</small>
      <template v-if="item.study">
        <dl>
          <template v-for="(name,field) in fields" :key="field"><dt>{{name}}</dt><dd>{{item.study[field]}}</dd></template>
        </dl>
        <div class="filters">
          <SourceLink v-for="(link,i) in item.study.urls" :key="link" :url="link">依据 {{i+1}}</SourceLink>
          <SaveExperiment :title="item.name" :url="repoUrl(item.name)" :domain="item.domain" :note="item.study.test"/>
        </div>
      </template>
    </article>
  </div>
</template>
<style scoped>
.repo-cases{overflow-wrap:anywhere}
article+article{margin-top:14px}
.filters{display:flex;gap:8px 14px;flex-wrap:wrap;align-items:center;min-width:0}
p{margin:12px 0;font-size:14px}
dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:12px 18px;border-top:1px solid var(--edge);padding-top:16px}
dt{color:var(--mute)}
dd{margin:0;white-space:pre-wrap;line-height:1.75}
@media(max-width:520px){dl{grid-template-columns:1fr;gap:5px}dd{margin-bottom:8px}}
</style>
