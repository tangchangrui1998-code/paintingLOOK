<script setup lang="ts">
import Glyph from '../components/Glyph.vue'

const query = defineModel<string>()
defineProps<{hint?: string; count: number; unit: string; empty: string}>()
defineEmits<{reset: []}>()
</script>

<template>
  <div class="mk-tools">
    <label v-if="hint" class="mk-search">
      <Glyph name="search"/>
      <input v-model="query" type="search" :aria-label="hint" :placeholder="hint">
    </label>
    <slot/>
    <small class="mk-count" role="status">{{count.toLocaleString()}} {{unit}}</small>
  </div>
  <div v-if="!count" class="surface mk-empty">
    <Glyph name="search"/>
    <h3>{{empty}}</h3>
    <button class="text-btn" @click="$emit('reset')">清除筛选</button>
  </div>
</template>
