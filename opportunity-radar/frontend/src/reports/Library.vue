<script setup lang="ts">
import { computed, onDeactivated, ref, shallowRef, watch } from 'vue'
import { domain } from '../domains'
import { shelves, type WorkspaceData, type Publication } from '../workspace'
import Glyph from '../components/Glyph.vue'
import Reader from './Reader.vue'
const props = defineProps<{data:WorkspaceData; tab:string; params: URLSearchParams}>()
const query = ref(''), day=ref('')
const reading = shallowRef<Publication>()
watch(domain, () => { day.value=''; reading.value=undefined })
const normalize = (s:string) => s.toLowerCase().replace(/[\s_-]/g,'')
const entries = computed(() => {
  const archive: Publication[] = []
  for(const r of props.data.reviews) {
    archive.push({section:'archive',kind:'日报',title:r.decision,date:r.date,words:r.coverage,
      summary:r.items.map(i=>i.topic).join(' · ') || '本期没有新增研判'})
  }
  for(const [date,body] of props.data.weekly) {
    const lines=body.trim().split('\n').filter(Boolean)
    archive.push({section:'archive',kind:'周报',title:lines[0] || date+' 周分析',date,body,summary:lines[1] || ''})
  }
  return [...props.data.research,...archive].sort((a,b)=>b.date.localeCompare(a.date)).map(item=>({
    item, terms:normalize([item.title,item.date,shelves[item.section],item.kind,item.words,item.body,item.summary,
      ...Object.keys(item.links || {})].join(' ')),
  }))
})
const days = computed(() => [...new Set(entries.value.map(row=>row.item.date))])
const results = computed(() => {
  const words=query.value.trim().split(/\s+/).map(normalize)
  return entries.value.filter(({item,terms}) => (props.tab==='research'||props.tab===item.section)
    && (!day.value || item.date===day.value) && words.every(word=>terms.includes(word))).map(row=>row.item)
})
const preview = computed(() => props.tab==='research' && !day.value && !query.value.trim())
const groups = computed(() => Object.entries(shelves).map(([id,title])=>{
  const rows=results.value.filter(item=>item.section===id)
  return {id,title,total:rows.length,items:preview.value?rows.slice(0,4):rows}
}).filter(group=>group.total))
function destination(item:Publication) {
  if(item.kind==='日报') return '#brief?date='+item.date
  if(item.path==='followup.html') return '#followup'
  if(item.path?.startsWith('research/')) return '/'+item.path
}
function reset() {
  query.value=day.value=''
  if(props.tab!=='research') location.hash='research'
}
onDeactivated(()=>reading.value=undefined)
</script>
<template>
  <div class="library">
    <div class="tools">
      <label class="field"><Glyph name="search"/><input type="search" aria-label="搜索研报、产品、关键词" placeholder="搜索研报、产品、关键词" v-model="query"/></label>
      <select class="field" v-model="day" aria-label="资料日期">
        <option value="">全部日期</option>
        <option v-for="value of days" :key="value">{{value}}</option>
      </select>
      <small role="status">共 {{results.length}} 份</small>
    </div>
    <div v-if="!results.length" class="surface state-panel">
      没有找到符合条件的资料
      <button class="btn" @click="reset">查看全部资料</button>
    </div>
    <section v-for="group in groups" :key="group.id">
      <div class="between" v-if="tab==='research'">
        <h2>{{group.title}} <small>{{group.total}}</small></h2>
        <a class="text-btn" v-if="group.items.length<group.total" :href="'#'+group.id">查看全部 {{group.total}} 份<Glyph name="right"/></a>
      </div>
      <div class="shelf">
        <article class="surface" v-for="item of group.items" :key="item.date+item.title">
          <div class="between">
            <span class="badge" :class="item.section">{{item.kind||shelves[item.section]}}</span>
            <time>{{item.date}}</time>
          </div>
          <h3>
            <a v-if="destination(item)" :href="destination(item)" :target="destination(item)?.startsWith('#')?undefined:'_blank'" rel="noopener noreferrer">
              {{item.title}} <Glyph :name="destination(item)?.startsWith('#')?'arrow':'open'"/>
            </a>
            <button v-else @click="reading=item">{{item.title}} <Glyph name="note"/></button>
          </h3>
          <p>{{item.summary}}</p>
          <div class="links" v-if="item.links && Object.keys(item.links).length">
            <a v-for="(fragment,label) in item.links" :key="label" :href="destination(item)+fragment" target="_blank" rel="noopener noreferrer">{{label}}<Glyph name="open"/></a>
          </div>
        </article>
      </div>
    </section>
    <Reader v-if="reading" :item="reading" @close="reading=undefined"/>
  </div>
</template>
<style scoped>
.tools,.tools label,.links,.links a{display:flex;align-items:center;gap:10px}
.tools{flex-wrap:wrap;margin-bottom:16px}
.tools label{width:min(100%,380px);padding-block:0;color:var(--mute)}
.tools input{border:0;outline:none;flex:1;width:100%;min-width:0;color:var(--ink)}
.tools label:focus-within{outline:2px solid #54ae97}
.tools small{margin-left:auto}
section+section{margin-top:26px}
h2{font-size:16px;margin-bottom:11px}
h2 small{font-weight:500;margin-left:4px}
.shelf{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(315px,100%),1fr));gap:16px}
article{display:flex;min-width:0;flex-direction:column;padding:20px;overflow-wrap:anywhere}
article:hover{border-color:#bed1c8}
time{font-size:12px;color:var(--mute)}
.studies{color:#156851;background:#def2e9}
.lab{color:#416298;background:#e8effa}
.toolkit{color:#8e5827;background:#f8eedf}
h3{font-size:16px;line-height:1.55;margin-top:13px}
h3 button,h3 a{text-align:left;color:var(--ink);font-weight:600;overflow-wrap:anywhere}
h3 a:hover,h3 button:hover{color:var(--green)}
h3 svg{display:inline;vertical-align:middle;width:16px;color:var(--green)}
p{margin:7px 0 0;font-size:13px;line-height:1.75;color:#546863}
.links{margin-top:auto;padding-top:18px;gap:8px 14px;flex-wrap:wrap}
.links a{gap:3px;font-size:12px}
.links svg{width:13px;height:13px}
@media(max-width:650px){.tools{gap:8px}.tools label{width:100%}.shelf{grid-template-columns:minmax(0,1fr)}}
</style>
