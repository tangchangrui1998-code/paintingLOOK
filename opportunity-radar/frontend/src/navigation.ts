import { computed, nextTick, onMounted, onUnmounted, shallowRef } from 'vue'

export const sections = [
  { title: '工作台', items: [
    { id: 'overview', name: '商机总览', icon: 'overview', tabs: [
      ['overview', '主题排行'], ['digest', '商机速报'], ['payments', '费用线索'],
    ] },
    { id: 'monitor', name: '需求监测', icon: 'monitor', tabs: [] },
    { id: 'review', name: '审阅中心', icon: 'inbox', tabs: [] },
    { id: 'brief', name: '今日精选', icon: 'today', tabs: [
      ['brief', '每日研判'], ['weekly', '每周分析'], ['raw', '原始记录'],
    ] },
    { id: 'runs', name: '运行记录', icon: 'running', tabs: [] },
    { id: 'settings', name: '采集与模型设置', icon: 'settings', tabs: [] },
  ] },
  { title: '发现与研究', items: [
    { id: 'income', name: '案例库', icon: 'chart', tabs: [['income', '赚钱案例'], ['products', '竞品监控'], ['compare','竞品对照'], ['repo-cases', '开源案例']] },
    { id: 'repos', name: '开源发现', icon: 'code', tabs: [
      ['repos', '仓库观察'], ['signals', '需求线索'], ['trends', '增长趋势'],
    ] },
    { id: 'ideas', name: '产品机会', icon: 'ideas', tabs: [
      ['ideas', '机会库'], ['needs', '需求库'], ['rank', '痛点与付费'],
    ] },
    { id: 'research', name: '研报库', icon: 'books', tabs: [
      ['research', '全部资料'], ['studies', '专题研报'], ['lab', '案例与实测'],
      ['toolkit', '验证工具'], ['archive', '日报与周报'],
    ] },
  ] },
  { title: '验证与获客', items: [
    { id: 'validation', name: '验证中心', icon: 'verify', tabs: [
      ['validation', '产品验证'], ['experiments', '实验记录'],
    ] },
    { id: 'outreach', name: '获客中心', icon: 'people', tabs: [
      ['outreach', '参与讨论'], ['posts', '主动发帖'],
    ] },
    { id: 'followup', name: '讨论跟进', icon: 'chat', tabs: [
      ['followup', '我的跟进'], ['replies', '我的回复'],
    ] },
  ] },
] as const

type Page = (typeof sections)[number]['items'][number]
const pages = new Map<string, Page>()
for (const section of sections) {
  for (const item of section.items) {
    pages.set(item.id, item)
    for (const [tab] of item.tabs) pages.set(tab, item)
  }
}

function readRoute() {
  const [fragment, search] = location.hash.slice(1).split('?', 2)
  const tab = !fragment ? 'overview' : pages.has(fragment) ? fragment : 'review'
  const page = pages.get(tab)!
  const child = page.tabs.find(([id]) => id === tab)?.[1]
  return {tab, page, child, params: new URLSearchParams(search)}
}

/** Hash routes keep old deep links readable, and work on a loopback server without rewrites. */
export function useNavigation() {
  const route = shallowRef(readRoute())
  const section = computed(() => route.value.page)
  const positions = new Map<string, number>()
  const original = history.scrollRestoration
  function update() {
    positions.set(route.value.tab, window.scrollY)
    const next = readRoute()
    route.value = next
    void nextTick(() => {
      const tabs = document.querySelector<HTMLElement>('.subnav')
      const active = tabs?.querySelector<HTMLElement>('[aria-current]')
      if (tabs && active) tabs.scrollLeft = active.offsetLeft - (tabs.clientWidth - active.clientWidth) / 2
      window.scrollTo(0, next.params.toString() ? 0 : positions.get(next.tab) || 0)
    })
  }
  onMounted(() => {
    history.scrollRestoration = 'manual'
    update()
    window.addEventListener('hashchange', update)
  })
  onUnmounted(() => {
    window.removeEventListener('hashchange', update)
    history.scrollRestoration = original
  })
  return { route, section }
}
