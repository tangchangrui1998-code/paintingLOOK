<script setup lang="ts">
import { computed, ref } from 'vue'
import SourceLink from '../market/SourceLink.vue'
import { viewReview } from '../discovery/experiments'
import type { Candidate, History } from './catalog'

const props = defineProps<{products:Candidate[]; changes:History[]}>()
const fields = [
  ['feature','核心功能'], ['price','归档报价'], ['alternative','可替代方案'], ['complaint','反馈与局限'],
] as const
const changes = computed(()=>props.changes.filter(c=>props.products.some(p=>p.name===c.name)))
const changesOnly = ref(false)
</script>

<template>
  <section class="surface matrix" aria-label="竞品对照表">
    <div class="row products" :style="{'--size':products.length}">
      <div class="axis">产品档案</div>
      <div v-for="p of products" :key="p.name">
        <h2>{{p.name}}</h2>
        <small>{{p.group}} · {{p.recorded}}</small>
        <div class="links">
          <SourceLink :url="p.url">产品来源</SourceLink>
          <button class="text-btn" v-if="p.reference" @click="viewReview(p.reference)">审阅档案</button>
          <small v-else>档案版本待核对</small>
        </div>
      </div>
    </div>
    <div class="row" v-for="[field,label] of fields" :key="field" :style="{'--size':products.length}">
      <div class="axis">{{label}}</div>
      <div v-for="p of products" :key="p.name">
        <b class="mobile">{{p.name}}</b>
        <span :class="{muted:!p[field],price:field==='price' && p.price}">
          {{p[field] || (field==='complaint'?'暂无带来源的反馈':'未记录，待核实')}}
        </span>
        <div v-if="field==='complaint' && p.review" class="links"><SourceLink :url="p.review">反馈原文</SourceLink></div>
      </div>
    </div>
    <details>
      <summary>快照变化 · {{changes.length}} 项</summary>
      <div class="history">
        <template v-if="changes.length">
          <label><input v-model="changesOnly" type="checkbox"/> 仅看价格变化</label>
          <p v-if="changesOnly && !changes.some(c=>c.field==='价格')">所选产品暂无报价变化记录。</p>
          <article v-for="(c,i) in changes.filter(c=>!changesOnly || c.field==='价格')" :key="i">
            <strong>{{c.name}} · {{c.field}}</strong>
            <div><SourceLink :url="c.old_url">{{c.old_date}} · 之前</SourceLink><p>{{c.old||'未收录'}}</p></div>
            <div><SourceLink :url="c.url">{{c.date}} · 之后</SourceLink><p>{{c.new||'未收录'}}</p></div>
          </article>
        </template>
        <p v-else>本机没有记录到变化，可能只有一次核查。</p>
      </div>
    </details>
  </section>
</template>

<style scoped>
.matrix{overflow:hidden}
.row{display:grid;grid-template-columns:110px repeat(var(--size),minmax(0,1fr))}
.row+.row,details{border-top:1px solid var(--edge)}
.row>div{padding:13px 18px;white-space:pre-line}
.row>div+div{border-left:1px solid var(--edge)}
.row.products{background:#f0f7f3}
.products small{display:block;margin-top:3px}
.links{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 16px;margin-top:6px}
.links :deep(.glyph),.history :deep(.glyph){width:13px;height:13px}
.axis{font-size:13px;font-weight:600;color:#466459;align-content:center}
.price,summary{color:var(--green);font-weight:550}
summary{padding:13px 18px;cursor:pointer;font-size:13px}
.history{padding:0 18px 14px;font-size:13px}
.history label{color:var(--mute)}
.history article{display:grid;gap:10px;grid-template-columns:1fr 2fr 2fr;margin-top:12px;padding-top:12px;border-top:1px solid var(--edge)}
.history p{margin:4px 0}
.mobile{display:none}
@media(max-width:1100px){.row{grid-template-columns:88px repeat(var(--size),minmax(0,1fr))}.row>div{padding:12px}}
@media(max-width:740px){
 .row,.history article{display:block}
 .row>div{padding:6px 14px}
 .row>div:last-child{padding-bottom:12px}
 .row .axis{padding:9px 14px;background:#f2f7f4}
 .row>div+div{border-left:0}
 .mobile{display:block;color:#366558;font-size:12px;margin-bottom:4px}
 .row.products .axis{display:none}
 .row.products>div{padding:12px 14px}
 .row.products>div+div{border-top:1px solid #dce7e2}
 .row h2{font-size:16px}
 .history article>div{margin-top:8px}
}
</style>
