<script setup lang="ts">
import { ref } from 'vue'
import { useNotice } from './shared'

const props = defineProps<{ value: string; class?: string; id?: string }>()
const {flash, notice} = useNotice()
const manual = ref<HTMLDialogElement>()
async function copy() {
  try {
    await navigator.clipboard.writeText(props.value.trim())
    flash('已复制')
  } catch {
    manual.value?.showModal()
    manual.value?.querySelector('textarea')?.select()
  }
}
</script>

<template>
  <button type="button" :id="id" :class="props.class" :disabled="!value.trim()" @click="copy">
    <span v-if="notice" role="status">{{notice}}</span>
    <slot v-else/>
  </button>
  <dialog ref="manual" aria-label="手动复制" class="eg-dialog">
    <p>请选中并手动复制</p>
    <textarea aria-label="待复制内容" readonly :value="value" rows="5"></textarea>
    <button type="button" class="btn" @click="manual?.close()">关闭</button>
  </dialog>
</template>
