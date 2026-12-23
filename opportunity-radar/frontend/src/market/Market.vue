<script setup lang="ts">
import type { MarketData } from './types'
import Income from './Income.vue'
import Products from './Products.vue'
import Ideas from './Ideas.vue'
import Needs from './Needs.vue'
import Rank from './Rank.vue'
import './market.css'

defineProps<{tab: string; data: MarketData; params: URLSearchParams}>()
</script>

<template>
  <div class="mk-page">
    <Income v-if="tab === 'income'" :cases="data.discovery?.income ?? []"/>
    <Products v-else-if="tab === 'products'" :products="data.products" :changes="data.changes"/>
    <Ideas v-else-if="tab === 'ideas'" :ideas="data.ideas" :needs="data.needs" :readonly="!!data.mirror"/>
    <Needs v-else-if="tab === 'needs'" :needs="data.needs" :leads="data.leads" :today="data.today" :params="params"/>
    <Rank v-else-if="tab === 'rank'" :needs="data.needs" :leads="data.leads" :today="data.today"/>
  </div>
</template>
