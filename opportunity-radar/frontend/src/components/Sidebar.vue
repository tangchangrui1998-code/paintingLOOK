<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { sections } from '../navigation'
import { providerLabel, type Status } from '../api'
import Glyph from './Glyph.vue'

const props = defineProps<{ active: string; status?: Status; open: boolean; compact: boolean; offline: boolean; unread:number; unavailable:boolean; monitorUnread:number; monitorDays:number }>()
const emit = defineEmits<{ close: []; toggle: [] }>()
const panel = ref<HTMLElement>()
const drawer = window.matchMedia('(max-width: 920px)')
const small = ref(drawer.matches)
function layoutChanged() {
  small.value = drawer.matches
  close()
}
function close() {
  if (props.open) emit('close')
}
function keyboard(event: KeyboardEvent) {
  if (!props.open) return
  if (event.key === 'Escape') close()
  if (event.key === 'Tab') {
    const entries = [...(panel.value?.querySelectorAll<HTMLElement>('button,a') ?? [])].filter(el => el.offsetWidth)
    const [first, last] = [entries[0], entries[entries.length - 1]]
    if (document.activeElement === (event.shiftKey ? first : last)) {
      event.preventDefault()
      ;(event.shiftKey ? last : first)?.focus()
    }
  }
}
watch(() => props.open, open => {
  document.body.classList.toggle('has-drawer', open)
  void nextTick(() => {
    if (open) panel.value?.querySelector<HTMLElement>('[aria-current]')?.focus()
    else document.querySelector<HTMLElement>('#open-menu')?.focus({preventScroll:true})
  })
})
watch(() => props.active, () => {
  close()
  void nextTick(() => {
    const current = panel.value?.querySelector<HTMLElement>('[aria-current]')
    const container = panel.value?.querySelector<HTMLElement>('.sections')
    if (!current || !container) return
    const bounds = container.getBoundingClientRect(), link = current.getBoundingClientRect()
    if (link.top < bounds.top) container.scrollTop += link.top - bounds.top - 10
    if (link.bottom > bounds.bottom) container.scrollTop += link.bottom - bounds.bottom + 10
  })
}, {immediate: true})
onMounted(() => {
  drawer.addEventListener('change', layoutChanged)
  document.addEventListener('keydown', keyboard)
})
onUnmounted(() => {
  drawer.removeEventListener('change', layoutChanged)
  document.removeEventListener('keydown', keyboard)
  document.body.classList.remove('has-drawer')
})
</script>

<template>
  <button v-if="open" class="veil" aria-label="关闭导航" tabindex="-1" @click="close"></button>
  <aside id="navigation" ref="panel" :class="{expanded:open, narrow:!open && (compact || small)}" aria-label="主导航">
    <div class="brand">
      <div class="brand-mark"><Glyph name="radar"/></div>
      <div class="rail-text">商机雷达<small>Opportunity Radar</small></div>
      <button class="icon-button mobile-toggle" aria-label="收起导航" @click="close"><Glyph name="close"/></button>
    </div>
    <div class="sections">
      <nav v-for="section in sections" :key="section.title" :aria-label="section.title">
        <h2>{{section.title}}</h2>
        <a v-for="page in section.items" :key="page.id" :href="'#'+page.id" :title="page.name" :aria-label="page.name"
          :aria-current="page.id===active?'page':undefined" :aria-description="page.id==='followup' && unread ? unread+' 条未读回复'
            : page.id==='monitor' && monitorUnread ? '近 '+monitorDays+' 天有 '+monitorUnread+' 条未读匹配' : undefined" @click="close">
          <Glyph :name="page.icon"/><span class="rail-text">{{page.name}}</span>
          <span v-if="page.id==='review' && status?.counts.pending" class="rail-text badge-count">{{ status.counts.pending.toLocaleString() }}</span>
          <span v-else-if="page.id==='monitor' && monitorUnread" class="reply-badge monitor-count"
                :title="'近 '+monitorDays+' 天未读匹配 '+monitorUnread+' 条，按规则累计'">{{monitorUnread>99?'99+':monitorUnread}}</span>
          <i v-else-if="page.id==='runs' && status?.running" class="dot"></i>
          <span v-else-if="page.id==='followup' && unread" class="reply-badge">{{unread>99?'99+':unread}}</span>
          <span v-else-if="page.id==='followup' && unavailable" class="reply-badge warn" title="跟踪记录读取不完整">!</span>
        </a>
      </nav>
    </div>
    <div class="local-status" :title="offline ? '服务未连接' : '本机工作台'">
      <i class="dot" :class="{bad:offline}"></i>
      <div class="rail-text">{{offline?'服务未连接':'本机工作台'}}
        <small v-if="status">{{providerLabel(status.ai)}}</small>
      </div>
      <button class="icon-button rail-switch" :aria-label="compact?'展开侧栏':'折叠侧栏'" :title="compact?'展开侧栏':'折叠侧栏'" @click="emit('toggle')"><Glyph name="rail"/></button>
    </div>
  </aside>
</template>

<style scoped>
aside{position:fixed;inset:0 auto 0 0;width:var(--rail);background:linear-gradient(170deg,#113d36,#0b302c 80%);color:#d3e5dd;display:flex;flex-direction:column;z-index:20;overflow:hidden}
.brand,.local-status,nav a{display:flex;align-items:center;gap:12px}
.brand{min-height:89px;padding:0 22px;color:#fff;font-size:19px;font-weight:650;line-height:1.35;letter-spacing:.04em}
.brand-mark{display:grid;place-items:center;width:37px;height:37px;border:1px solid #407768;border-radius:12px;background:linear-gradient(140deg,#255f51,#16483f);color:#9befc6}
.brand-mark svg{width:26px;height:26px}
.brand small,.local-status small{display:block;font-weight:400;font-size:11px;color:#aac8be;letter-spacing:.01em;margin-top:3px}
.sections{overflow-y:auto;scrollbar-width:thin;scrollbar-color:#45756a transparent;flex:1;min-height:0;padding:2px 14px 18px;overscroll-behavior:contain}
nav{display:grid;gap:4px}
nav+nav{border-top:1px solid #ffffff16;margin-top:18px;padding-top:17px}
nav h2{font-size:11px;font-weight:500;letter-spacing:.12em;color:#92b7ac;padding:0 14px 5px}
nav a{position:relative;border-radius:9px;min-height:42px;padding:9px 14px;color:inherit;font-size:14px;transition:background .14s}
nav a svg{color:#a8cfc1;width:18px;height:18px}
nav a:hover{background:#ffffff0d;color:#fff}
nav a[aria-current]{color:#ecfff4;background:#25574a;font-weight:600}
nav a[aria-current] svg{color:#a0f6c8}
nav a[aria-current]::before{content:'';height:16px;width:3px;position:absolute;left:0;border-radius:2px;background:#92e5bf}
.badge-count{margin-left:auto;font-size:11px;line-height:20px;min-width:26px;padding:0 6px;text-align:center;background:#ffffff17;color:#ceebdf;border-radius:6px;font-weight:500}
.local-status{border-top:1px solid #ffffff16;min-height:76px;padding:14px 18px 14px 26px;font-size:13px;line-height:1.45}
.local-status button{margin-left:auto;color:#a9c4bb}
.dot{margin:0;background:#80dfb2;box-shadow:0 0 0 4px #88e9c516}
.dot.bad{background:#f4ab89}
nav .dot{margin-left:auto}
.reply-badge{margin-left:auto}
.reply-badge.warn{color:#6e4000;background:#ffd792}
.monitor-count{color:#123d31;background:#a2e5c7;font-weight:650}
aside.narrow nav .reply-badge{position:absolute;right:-3px;top:-1px;line-height:16px;padding:0 4px;min-width:16px;font-size:10px}
.veil,.mobile-toggle{display:none}
@media(min-width:741px){
  aside.narrow .rail-text,aside.narrow .local-status i{display:none}
  aside.narrow .brand,aside.narrow .local-status,aside.narrow nav a{justify-content:center;padding-inline:0}
  aside.narrow .sections{padding-inline:11px}
  aside.narrow nav h2{display:none}
  aside.narrow .local-status button{margin:0;transform:rotate(180deg)}
  aside.narrow nav .dot{position:absolute;right:6px;top:6px}
}
@media(max-height:760px){
  .brand{min-height:71px}
  nav+nav{margin-top:12px;padding-top:12px}
  nav a{min-height:37px;padding-block:6px}
  .local-status{min-height:63px;padding-block:8px}
}
@media(max-width:920px){
  aside{display:none;width:min(82vw,255px)}
  aside.expanded{display:flex}
  .mobile-toggle{display:inline-flex;margin-left:auto}
  .veil{display:block;position:fixed;inset:0;background:#0b2e285e;z-index:19}
  .rail-switch{display:none}
}
@media(min-width:741px) and (max-width:920px){
  aside:not(.expanded){display:flex;width:var(--tablet-rail)}
  aside:not(.expanded) .mobile-toggle,aside:not(.expanded) .local-status{display:none}
}
</style>
