<script setup lang="ts">
import { ref, watch } from 'vue'
import { downloadBooks } from '../bookData'
import {
  canRetry, clearInterrupted, hasConflict, interrupted, migrationNotice, pendingBooks,
  reloadWithChanges, restored, restoring, retrySave, saving, storageError, unsaved,
} from '../notebooks'
const modal=ref<HTMLDialogElement>()
const warning=ref('')
watch(restoring,active=>active ? modal.value?.showModal() : modal.value?.close(),{flush:'post'})
function preserve() {
  warning.value=''
  try { reloadWithChanges() }
  catch(err) { warning.value=(err as Error).message }
}
function reload() { location.reload() }
</script>
<template>
  <dialog ref="modal" aria-label="恢复笔记" @cancel.prevent>
    <p role="status">{{restored?'笔记已恢复。刷新后即可查看新版。':'正在恢复笔记，请稍候…'}}</p>
    <button v-if="restored" class="btn primary" @click="reload">刷新查看</button>
  </dialog>
  <div v-if="interrupted" class="notice error" role="alert">
    本页已读取数据库版本。上次未保存的改动仍暂存在此标签页，请导出核对。
    <button class="text-btn" @click="downloadBooks(interrupted,'radar-interrupted')">导出中断的改动</button>
    <button class="text-btn" @click="clearInterrupted">关闭提示并清除暂存</button>
  </div>
  <div v-if="storageError" class="notice error notebook-warning" role="alert">
    <span>{{ storageError }}</span>
    <template v-if="unsaved">
      <button class="text-btn" @click="downloadBooks(pendingBooks(),'radar-unsaved')">导出未保存的类别</button>
      <button v-if="canRetry" class="text-btn" :disabled="saving" @click="retrySave">重试保存</button>
      <button v-if="hasConflict" class="text-btn" :disabled="saving" @click="preserve">暂存改动并读取新版</button>
      <span v-if="warning">{{warning}}</span>
    </template>
    <button v-else class="text-btn" @click="reload">刷新</button>
  </div>
  <div v-else-if="migrationNotice" class="notice" role="status">
    {{migrationNotice}}<a href="#settings">笔记备份</a>
    <button class="text-btn" @click="migrationNotice=''">知道了</button>
  </div>
</template>
<style scoped>
dialog{margin:auto;padding:22px;border:1px solid var(--edge);border-radius:14px;color:inherit}
dialog::backdrop{background:#142e2b66}
dialog button{margin-top:12px}
.notebook-warning{flex-wrap:wrap;position:sticky;top:8px;z-index:5}
</style>
