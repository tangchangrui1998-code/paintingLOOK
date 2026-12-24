<script setup lang="ts">
import { computed, ref } from 'vue'
import Glyph from '../components/Glyph.vue'
import { addExperiment, savedLinks, storageError } from './experiments'

const props = defineProps<{ title: string; url?: string; note?: string; domain?:string }>()
const saved = computed(() => !!props.url && savedLinks.value.has(props.url))
const failed = ref(false)
function save() {
  if (props.url) failed.value = !addExperiment(props.title, props.url, props.note, props.domain)
}
</script>

<template>
  <span v-if="url" class="experiment-control">
    <button class="sc-save" type="button" :class="{ saved }" @click="save">
      <Glyph v-if="saved" name="check"/>
      {{ saved ? '已加入实验' : '加入实验' }}
      <Glyph v-if="saved" name="right"/>
    </button>
    <small v-if="failed && storageError" class="error" role="alert">{{storageError}}</small>
  </span>
</template>

<style scoped>
.experiment-control{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px}
.sc-save{display:inline-flex;align-items:center;gap:3px;white-space:nowrap;color:var(--green);font-size:13px;background:#e6f4ee;font-weight:550;border-radius:7px;padding:5px 10px}
.sc-save.saved{background:var(--wash)}
.sc-save:hover{background:#d7ede2}
.glyph{width:14px;height:14px}
</style>
