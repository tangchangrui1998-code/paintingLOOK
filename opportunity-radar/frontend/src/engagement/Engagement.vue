<script setup lang="ts">
import Outreach from './Outreach.vue'
import Validation from './Validation.vue'
import type { Dataset } from './shared'
import './engagement.css'

defineProps<{ tab: string; data: Dataset; params?: URLSearchParams }>()
</script>

<template>
  <div class="engagement">
    <Outreach v-if="tab === 'outreach'" :data="data" />
    <Validation v-else :data="data" />
  </div>
</template>
