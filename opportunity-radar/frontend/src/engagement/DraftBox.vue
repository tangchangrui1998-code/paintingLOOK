<script setup lang="ts">
import CopyText from './CopyText.vue'
defineProps<{label: string; initial: string; value?: string; disabled: boolean}>()
defineEmits<{edit: [value: string]; reset: []}>()
</script>
<template>
  <textarea :aria-label="label" rows="4" maxlength="2000" lang="en" :disabled="disabled"
            :value="value ?? initial" @input="$emit('edit', ($event.target as HTMLTextAreaElement).value)"></textarea>
  <div class="eg-flex ac-actions">
    <CopyText class="btn primary action" :value="value ?? initial">复制英文草稿</CopyText>
    <button class="text-btn" :disabled="disabled" @click="$emit('reset')">恢复原稿</button>
    <small>仅复制，不自动发送</small>
  </div>
</template>
<style scoped>
.ac-actions{margin-top:10px}
</style>
