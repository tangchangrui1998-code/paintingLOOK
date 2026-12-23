<script setup lang="ts">
import Glyph from '../components/Glyph.vue'
import { sourceUrl } from './types'

defineProps<{url: string}>()
</script>

<template>
  <a v-if="sourceUrl(url)" :href="url" target="_blank" rel="noopener noreferrer" class="text-btn">
    <slot/><Glyph name="open"/>
  </a>
</template>
