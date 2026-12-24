<script setup lang="ts">
import { computed } from 'vue'
import type { Observation } from '../api'
import { english, translations } from '../translation'
import CopyText from '../engagement/CopyText.vue'
import Glyph from './Glyph.vue'

const props = defineProps<{item: Observation; compact?: boolean}>()
const text = computed(() => {
  const {title, excerpt} = english(props.item)
  return [title, excerpt].filter(Boolean).join('\n\n')
})
const state = computed(() => translations.read(props.item))
const result = computed(() => state.value && 'result' in state.value && state.value.visible ? state.value.result : null)
const error = computed(() => state.value && 'error' in state.value ? state.value.error : '')
const pending = computed(() => state.value && 'pending' in state.value)
const label = computed(() => {
  if (pending.value) return translations.progress.value || '翻译中…'
  if (error.value) return '重试翻译'
  if (result.value) return '收起译文'
  if (state.value) return '显示译文'
  return props.compact ? '翻译' : '翻译成中文'
})
</script>

<template>
  <div v-if="text" class="translation" :class="{compact}">
    <button class="text-btn translate" type="button" :disabled="pending" :aria-expanded="!!result || !!error"
            :aria-label="label" :aria-busy="!!pending"
            title="在浏览器内翻译本条英文标题和摘录。首次使用可能需要下载语言包。"
            @click="translations.toggle(item)">
      <Glyph name="translate"/>{{label}}
    </button>
    <div v-if="result" class="translated" lang="zh-Hans" :role="compact ? undefined : 'status'">
      <strong v-if="result.title">{{result.title}}</strong>
      <p v-if="result.excerpt">{{result.excerpt}}</p>
    </div>
    <div v-else-if="error" class="unavailable" role="status">
      <span>{{error}}</span>
      <CopyText class="text-btn" :value="text">复制英文</CopyText>
    </div>
  </div>
</template>

<style scoped>
.translation{margin-top:10px}
.translate{gap:5px;min-height:24px;position:relative}
.translate .glyph{width:16px;height:16px}
.translated,.unavailable{position:relative;flex-basis:100%;min-width:0;margin-top:6px;overflow-wrap:anywhere}
.translated{padding:10px 13px;border-radius:8px;background:#eef5fd;color:#244563;line-height:1.7;font-size:14px}
.translated strong{font-weight:600}
.translated p{white-space:pre-wrap}
.translated strong+p{margin-top:5px}
.unavailable{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;color:#865412;font-size:13px}
.compact{display:contents}
.compact .translate{margin-left:auto;font-size:12px;gap:3px}
.compact .translated,.compact .unavailable{margin-top:0;font-size:13px}
.compact .translated{padding:7px 9px}
.compact .translated p{max-height:9em;overflow-y:auto}
</style>
