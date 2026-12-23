<script setup lang="ts">
import Glyph from '../components/Glyph.vue'
import type { useReplyAlerts } from './useReplyAlerts'

defineProps<{ alerts: ReturnType<typeof useReplyAlerts>; inbox: boolean; count: number }>()
</script>
<template>
  <div role="status" aria-live="polite" aria-atomic="true">
    <div v-if="count && alerts.notice.value" class="notice incoming">
      <Glyph name="chat"/>
      <strong>收到 {{alerts.notice.value}} 条新回复</strong>
      <a v-if="!inbox" href="#replies" @click="alerts.dismiss">查看回复<Glyph name="right"/></a>
      <button type="button" class="icon-button" aria-label="关闭提醒，保留未读" @click="alerts.dismiss"><Glyph name="close"/></button>
    </div>
  </div>
  <div v-if="inbox" class="preferences">
    <template v-if="alerts.supported">
      <small>工作台打开时有效</small>
      <button type="button" class="text-btn" role="switch" :aria-checked="alerts.enabled.value"
        aria-label="系统通知" @click="alerts.toggle">系统通知<span aria-hidden="true"></span></button>
    </template>
    <small v-else>当前浏览器仅支持站内提醒</small>
    <small v-if="alerts.warning.value" class="error" role="status">{{alerts.warning.value}}</small>
  </div>
</template>

<style scoped>
.incoming{padding-block:7px}
.incoming strong{margin-right:auto}
.incoming button{flex:none}
.preferences{display:flex;align-items:center;justify-content:flex-end;gap:6px 12px;flex-wrap:wrap;margin-bottom:12px}
.preferences .error{flex-basis:100%;text-align:right}
.preferences button{gap:7px;min-height:30px}
.preferences span{display:flex;padding:3px;background:#84958e;border-radius:20px;width:33px}
.preferences span::before{content:'';border-radius:50%;width:13px;height:13px;background:white}
.preferences [aria-checked=true] span{justify-content:flex-end;background:var(--green)}
</style>
