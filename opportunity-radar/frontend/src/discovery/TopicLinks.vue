<script setup lang="ts">
import SaveExperiment from './SaveExperiment.vue'
import { repoUrl, type Topic } from './types'

const props = defineProps<{ name: string; topic: Topic; showTitle?: boolean }>()
function url(pr: boolean, number: number) {
  return repoUrl(props.name) + (pr ? '/pull/' : '/issues/') + number
}
</script>

<template>
  <section class="topic-block">
    <div class="topic-heading">
      <strong v-if="showTitle">{{topic.topic}}</strong>
      <span>Issue 账号 {{topic.askers}}</span>
      <span>PR 账号 {{topic.builders}}</span>
      <span>去重合计 {{topic.accounts}}</span>
    </div>
    <div v-for="link of topic.links" :key="link.number" class="sc-line">
      <small><time :datetime="link.day">{{link.day.slice(5)}}</time> {{link.pr ? 'PR' : 'Issue'}} #{{link.number}}</small>
      <a :href="url(link.pr,link.number)" target="_blank" rel="noopener noreferrer">{{link.title}}</a>
      <SaveExperiment v-if="!link.pr" :title="topic.topic + ' · ' + name + ' #' + link.number"
                      :url="url(false,link.number)" :note="'回查原文「' + link.title + '」，核实同类问题、现有做法和实际损失。'"/>
    </div>
  </section>
</template>

<style scoped>
.topic-heading,.sc-line{display:flex;align-items:center;gap:8px 16px}
.topic-heading{font-size:12px;flex-wrap:wrap;color:var(--mute);margin:4px 0 10px}
.topic-heading strong{color:var(--ink);font-size:14px}
.sc-line{border-top:1px solid var(--edge);padding:10px 0}
.sc-line small{min-width:124px}
time{margin-right:5px}
.sc-line a{overflow-wrap:anywhere;flex:1;line-height:1.55}
a:hover{text-decoration:underline}
.topic-block+.topic-block{margin-top:18px}
@media(max-width:720px){
  .sc-line{display:grid;justify-items:start}
  .topic-heading{gap:5px 12px}
}
</style>
