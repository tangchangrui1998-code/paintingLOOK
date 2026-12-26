<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import { matches, options } from '../market/types'
import type { Candidate } from './catalog'

const props = defineProps<{products:Candidate[]; selected:Candidate[]}>()
const emit = defineEmits<{apply:[names:string[]]; close:[]}>()
const dialog = ref<HTMLDialogElement>()
const draft = ref(props.selected.map(p=>p.name))
const query = ref('')
const group = ref('')
const groups = computed(() => options(props.products.map(p=>p.group)))
const visible = computed(() => props.products.filter(p=>(!group.value || p.group===group.value)
  && matches(query.value,[p.name,p.feature,p.group,p.alternative,p.price])))
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
</script>

<template>
  <dialog ref="dialog" @close="emit('close')" aria-label="选择对照产品">
    <form @submit.prevent="emit('apply',draft)">
      <div class="between">
        <h2>选择对照产品</h2>
        <button type="button" aria-label="关闭" class="icon-button" @click="dialog?.close()"><Glyph name="close"/></button>
      </div>
      <div class="filters">
        <input type="search" class="field" aria-label="搜索对照产品" v-model="query" placeholder="搜索名称、功能或替代方案"/>
        <select class="field" aria-label="对照类别" v-model="group">
          <option value="">全部类别</option><option v-for="g in groups" :key="g">{{g}}</option>
        </select>
      </div>
      <div class="choices">
        <button type="button" v-for="name in draft" :key="name" :aria-label="'移除 '+name"
          @click="draft=draft.filter(n=>n!==name)">{{name}}<Glyph name="close"/></button>
        <small v-if="!draft.length">请至少选一款产品</small>
      </div>
      <div class="list">
        <label v-for="p in visible" :key="p.name">
          <input type="checkbox" :value="p.name" :aria-label="p.name" v-model="draft" :disabled="draft.length>=3 && !draft.includes(p.name)"/>
          <span><b>{{p.name}}</b><small> · {{p.group}} · {{p.match_total}} 条线索</small><p>{{p.feature}}</p></span>
        </label>
        <p v-if="!visible.length">没有匹配的产品。<button type="button" class="text-btn" @click="query='';group=''">清除筛选</button></p>
      </div>
      <footer class="between">
        <button type="button" class="text-btn" @click="draft=[]">清空选择</button>
        <button class="btn primary" :disabled="draft.length<1 || draft.length>3">确认对照（{{draft.length}} / 3）</button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
dialog{width:min(620px,95vw);max-width:none;padding:0;border:none;border-radius:15px;color:var(--ink);max-height:92dvh}
dialog::backdrop{background:#0d28256b}
form{display:grid;grid-template-rows:auto auto auto minmax(0,1fr) auto;grid-template-columns:minmax(0,1fr);gap:12px;padding:20px;max-height:92dvh;overflow-wrap:anywhere}
.filters{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:9px}
.field{min-width:0}
.choices{display:flex;align-items:center;gap:6px;flex-wrap:wrap;max-height:15vh;overflow:auto}
.choices button{display:flex;align-items:center;gap:5px;max-width:100%;font-size:13px;background:#e4f3eb;color:var(--green);padding:4px 8px;border-radius:6px}
.choices .glyph{width:14px;height:14px}
.list{overflow:auto;overscroll-behavior:contain;border-block:1px solid var(--edge);min-height:4em}
label{display:flex;gap:10px;align-items:center;padding:10px 5px;cursor:pointer}
label+label{border-top:1px solid var(--edge)}
label:hover{background:var(--wash)}
input[type=checkbox]{width:16px;height:16px;accent-color:var(--green);flex:none}
p{font-size:13px;margin:4px 0 0;color:var(--mute)}
@media(max-width:540px){form{padding:14px;gap:8px}.filters{grid-template-columns:minmax(0,1fr)}}
</style>
