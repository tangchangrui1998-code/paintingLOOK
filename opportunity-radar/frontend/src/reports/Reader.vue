<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { Publication } from '../workspace'
import { sourceUrl } from '../market/types'
import Glyph from '../components/Glyph.vue'
const props = defineProps<{item: Publication}>()
const emit = defineEmits<{close:[]}>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())

type Part = {text:string; href?:string}
type Block = {type:'table'; rows:string[][]} | {type:'title'|'text'; parts:Part[]}

function parts(text: string) {
  const result: Part[] = []
  let offset=0
  for (const m of text.matchAll(/\[([^\]]+)\]\(([^)]+)\)/g)) {
    const internal = /^http:\/\/127\.0\.0\.1:(?:8769|8789)\/#(needs|products)$/.exec(m[2])
    result.push({text:text.slice(offset,m.index)}, {text:m[1], href:internal ? '#'+internal[1] : sourceUrl(m[2])})
    offset = m.index! + m[0].length
  }
  result.push({text:text.slice(offset)})
  return result
}
const blocks = computed(() => {
  const rows:Block[]=[]
  let table:string[][]|undefined
  for(const text of (props.item.body || '').split('\n').map(s=>s.trim())){
    if(!text) {table=undefined; continue}
    if(text.startsWith('|')){
      if(/^\|[\s|:-]+$/.test(text)) continue
      if(!table) {table=[]; rows.push({type:'table',rows:table})}
      table.push(text.split('|').slice(1,-1).map(s=>s.trim()))
    } else {
      table=undefined
      rows.push({type:text.startsWith('#')?'title':'text',parts:parts(text.replace(/^#+\s*/,''))})
    }
  }
  return rows
})
</script>
<template>
  <dialog ref="dialog" :aria-label="item.title" @close="emit('close')" @click.self="dialog?.close()">
    <div class="reader">
      <div class="reader-title between">
        <strong>{{item.kind || '专题研报'}} · {{item.date}}</strong>
        <button class="btn" @click="dialog?.close()"><Glyph name="close"/>关闭</button>
      </div>
      <div class="reader-body">
        <template v-for="(block,i) in blocks" :key="i">
          <div v-if="block.type==='table'" class="scroll">
            <table><tbody><tr v-for="(row,j) in block.rows" :key="j">
              <component :is="j?'td':'th'" v-for="(cell,k) in row" :key="k">{{cell}}</component>
            </tr></tbody></table>
          </div>
          <component v-else :is="block.type==='title'?'h3':'p'">
            <template v-for="(part,k) in block.parts" :key="k">
              <a v-if="part.href?.startsWith('#')" :href="part.href" @click="dialog?.close()">{{part.text}}</a>
              <a v-else-if="part.href" :href="part.href" target="_blank" rel="noopener noreferrer">{{part.text}}</a>
              <template v-else>{{part.text}}</template>
            </template>
          </component>
        </template>
      </div>
    </div>
  </dialog>
</template>
<style scoped>
dialog{width:min(820px,94vw);max-height:87dvh;padding:0;border:0;border-radius:15px;color:var(--ink);overscroll-behavior:contain}
dialog::backdrop{background:#0d302b74}
.reader-title{background:#fff;position:sticky;top:0;border-bottom:1px solid var(--edge);padding:13px 22px}
.reader-body{padding:12px clamp(18px,3vw,38px) 22px;line-height:1.9;font-size:15px;overflow-wrap:anywhere}
h3{margin:18px 0 12px;font-size:18px}
a{text-decoration:underline;text-underline-offset:3px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;font-size:13px;min-width:480px;text-align:left}
th,td{border:1px solid var(--edge);padding:7px 11px}
th{background:var(--wash)}
</style>
