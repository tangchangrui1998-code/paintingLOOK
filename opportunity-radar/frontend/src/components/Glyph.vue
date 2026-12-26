<script setup lang="ts">
const paths = {
  monitor: 'M3 4h18v13H3zM8 21h8M12 17v4M6 11h3l2-4 3 7 2-4h2',
  bookmark: 'M6 3h12v18l-6-4-6 4z',
  plus: 'M5 12h14M12 5v14',
  overview: 'M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z',
  translate: 'M3 5h12M9 2v3m3 0C11 11 7 15 3 17M5 9c1 2 3 4 6 6m1 6 5-12 5 12m-8-4h6',
  rail: 'M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM9 3v18M16 9l-3 3 3 3',
  calendar: 'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM7 3v4M17 3v4M3 10h18M8 14h1M12 14h1M16 14h1M8 17h1M12 17h1',
  arrow: 'M4 12h16M14 6l6 6-6 6',
  note: 'M6 3h8l5 5v13H5V3ZM13 3v6h6M8 13h7M8 17h5',
  clock: 'M12 3a9 9 0 1 0 .1 0M12 7v5l3 2',
  radar: 'M12 2a10 10 0 1 0 10 10 M12 6a6 6 0 1 0 6 6 M12 12 21 3 M4 12h.1 M12 20h.1 M12 10a2 2 0 1 0 0 4 2 2 0 1 0 0-4',
  inbox: 'M4 5h16l2 9v6H2v-6L4 5ZM2 14h6l2 2h4l2-2h6M9 9h6',
  settings: 'M3 7h4m5 0h9M3 17h9m5 0h4M7 7a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M12 17a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0',
  running: 'M3 12h4l3-8 4 16 3-8h4',
  today: 'M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1 1M18 18l1 1M5 19l1-1M18 6l1-1M12 7a5 5 0 1 0 0 10 5 5 0 1 0 0-10',
  chart: 'M4 3v17h17 M9 15l4-5 3 3 5-7 M16 6h5v5',
  code: 'M7 6l-5 6 5 6M17 6l5 6-5 6M14 4l-4 16',
  ideas: 'M9 21h6M9 17c0-3-4-4-4-8a7 7 0 1 1 14 0c0 4-4 5-4 8H9Z M10 10l2 2 2-2M12 12v4',
  check: 'M4 12l5 5L20 6',
  verify: 'M19 12v7H4V4h10M9 10l3 3 9-9',
  books: 'M4 4v16M8 4v16M12 7v13M16 5l4 15',
  people: 'M9 3a4 4 0 1 0 0 8 4 4 0 1 0 0-8M2 20c0-8 14-8 14 0M16 4a4 4 0 0 1 0 7M18 14c3 1 4 3 4 6',
  chat: 'M3 5h18v13H9l-5 3v-3H3ZM8 10h8M8 14h4',
  sync: 'M21 3v6h-6M3 21v-6h6M21 9a9 9 0 0 0-16-3M3 15a9 9 0 0 0 16 3',
  magic: 'M9 4c.8 6 2 7 7 8-5 1-6.2 2-7 8-.8-6-2-7-7-8 5-1 6.2-2 7-8ZM18 2v6M15 5h6M19 15v6M16 18h6',
  search: 'M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14M15 15l6 6',
  open: 'M6 18 18 6M7 6h11v11',
  left: 'M15 6l-6 6 6 6',
  right: 'M9 6l6 6-6 6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  close: 'M5 5l14 14M5 19 19 5',
  local: 'M3 5h18v12H3ZM12 17v3M8 20h8',
} as const
defineProps<{name: keyof typeof paths}>()
</script>
<template>
  <svg class="glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor"
       stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>
