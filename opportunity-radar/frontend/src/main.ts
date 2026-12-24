import { createApp } from 'vue'
import { loadNotebooks } from './notebooks'
import './style.css'
import './layout.css'

// Several workspace modules initialise their stores at import time.
async function start() {
  await loadNotebooks()
  const {default:App} = await import('./App.vue')
  createApp(App).mount('#app')
}
void start()
