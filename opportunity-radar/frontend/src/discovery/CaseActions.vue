<script setup lang="ts">
import { computed } from 'vue'
import { caseBusy, caseIndex, changeCase } from './cases'

const props = defineProps<{id:number; name:string; inLibrary?:boolean}>()
const row = computed(()=>caseIndex.value.get(props.id))
</script>
<template>
  <div class="case-actions">
    <button class="flag" :aria-pressed="!!row?.flagged" :disabled="!!caseBusy"
      :title="name" @click="changeCase(id,row?.flagged?'unflag':'flag')">
      <span aria-hidden="true">{{row?.flagged?'★':'☆'}}</span> {{row?.flagged?'已关注':'感兴趣'}}
    </button>
    <button v-if="!row?.requested && !row?.study" class="text-btn"
      :disabled="!!caseBusy" @click="changeCase(id,'request')">请 Codex 拆解</button>
    <button v-else-if="inLibrary && row?.requested" class="text-btn" :disabled="!!caseBusy"
      @click="changeCase(id,'cancel')">取消排队</button>
    <a v-else-if="!inLibrary" :href="'#repo-cases?id='+id" class="text-btn">{{row?.study?'查看案例':'等待拆解'}} →</a>
  </div>
</template>
<style scoped>
.case-actions{display:inline-flex;align-items:center;gap:8px 14px;flex-wrap:wrap;font-size:13px}
.flag{display:inline-flex;align-items:center;gap:4px;color:#6a5525;background:#fcf5e3;line-height:28px;padding:0 10px;border-radius:7px}
.flag span{font-size:16px;color:#946204}
.flag[aria-pressed=true]{background:#fae9bf}
</style>
