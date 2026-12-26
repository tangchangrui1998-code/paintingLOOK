<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import { browserBooks, countRows, downloadBooks, keys, labels, parseBackup, type BookKey, type Books } from '../bookData'
import { fetchBooks, locked, readBook, restoreBlocker, restoreBooks, saving } from '../notebooks'
import Glyph from './Glyph.vue'

const file = ref<HTMLInputElement>()
const candidate = shallowRef<Books>({})
const selected = ref<BookKey[]>([])
const source = ref('')
const warning = ref('')
const busy = ref(false)
const disabled = computed(()=>busy.value || saving.value || locked.value)
const available = computed(()=>keys.filter(k=>k in candidate.value))
const before = (k:BookKey)=>countRows(readBook(k,null))
function clear() {
  warning.value=''
  candidate.value={}
  selected.value=[]
}
async function prepare(mode:'export'|'previous'|'file'|'browser') {
  if (disabled.value) return
  clear()
  busy.value=true
  try {
    if (mode==='export') {
      const books = await fetchBooks()
      if (!Object.keys(books).length) throw Error('还没有保存的笔记。')
      downloadBooks(books)
      return
    }
    if (mode==='previous') {
      source.value='上次恢复前的副本'
      candidate.value=await fetchBooks('previous')
    } else if (mode==='file') {
      const upload=file.value?.files?.[0]
      if (!upload) return
      if (upload.size>12*1024*1024) throw Error('文件超过 12 MB，请检查文件。')
      source.value=upload.name
      candidate.value=parseBackup(await upload.text())
    } else {
      source.value='当前浏览器的旧版副本'
      const {books,skipped}=browserBooks()
      if (skipped.length) warning.value='已跳过无法读取的'+skipped.join('、')+'。'
      candidate.value=books
    }
    if (!available.value.length) throw Error(warning.value || '没有可恢复的记录。')
    selected.value=available.value.slice()
  } catch(err) {
    warning.value=err instanceof Error && !(err instanceof SyntaxError) && err.message && err.message.length<90
      ? err.message : '无法读取备份，请检查文件格式和本机连接。'
  } finally {
    if (file.value) file.value.value=''
    busy.value=false
  }
}
async function restore() {
  if (disabled.value || !selected.value.length) return
  warning.value=restoreBlocker()
  if (warning.value) return
  const names=selected.value.map(k=>labels[k]).join('、')
  if (!confirm('将整类替换「'+names+'」并刷新页面。未勾选的类别保留。只保留最近一次恢复前的副本，确定继续吗？')) return
  busy.value=true
  try {
    await restoreBooks(Object.fromEntries(selected.value.map(k=>[k,candidate.value[k]])))
  } catch(err) {
    warning.value=(err as Error).message
    busy.value=false
  }
}
</script>

<template>
  <section class="surface detail-pad backup" aria-label="本机笔记与备份">
    <h2><Glyph name="books"/>本机笔记与备份</h2>
    <p>工作台共用本机数据库。备份包含全部领域的监测词和已读记录、实验、机会关联与笔记、访谈、草稿和跟进笔记。文件含私人内容，请妥善保存。</p>
    <div class="controls">
      <button class="btn primary" :disabled="disabled" @click="prepare('export')">导出全部笔记</button>
      <button class="btn" :disabled="disabled" @click="file?.click()">从文件恢复</button>
      <button class="text-btn" :disabled="disabled" @click="prepare('browser')">查看旧版浏览器副本</button>
      <button class="text-btn" :disabled="disabled" @click="prepare('previous')">上次恢复前的副本</button>
      <input hidden type="file" ref="file" accept=".json,application/json" aria-label="笔记备份文件" @change="prepare('file')">
    </div>
    <small>支持笔记备份和单独导出的实验、访谈 JSON。线索、审阅、讨论跟踪原始记录与配置另行备份。</small>
    <div v-if="available.length" class="preview">
      <h3>{{source}}</h3>
      <p>勾选要替换的类别，数量为本机当前记录 → 恢复后的记录。整类替换会移除该类别中备份未包含的内容。</p>
      <div class="choices">
        <label v-for="k of available" :key="k">
          <input type="checkbox" v-model="selected" :value="k">{{labels[k]}}
          <span>{{before(k)}} → {{countRows(candidate[k])}}</span>
        </label>
      </div>
      <div class="controls">
        <button class="btn primary" :disabled="disabled || !selected.length" @click="restore">恢复选中类别</button>
        <button class="text-btn" :disabled="busy" @click="clear">取消</button>
      </div>
    </div>
    <p v-if="warning" role="alert" class="error">{{warning}}</p>
  </section>
</template>

<style scoped>
.backup{margin-top:20px;max-width:1180px;font-size:13px;overflow-wrap:anywhere}
h2,label,.controls{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
h2 svg{color:var(--green);width:20px;height:20px}
p{margin:9px 0 14px;color:var(--mute)}
small{display:block;margin-top:12px}
.preview{border-top:1px solid var(--edge);padding-top:18px;margin-top:18px}
.choices{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:8px;margin-bottom:16px}
label{background:var(--wash);padding:10px;border-radius:8px;cursor:pointer}
label span{margin-left:auto}
input{accent-color:var(--green)}
@media(max-width:1000px){.backup{max-width:700px;margin:16px auto 0}}
</style>
