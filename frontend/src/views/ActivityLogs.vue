<template>
  <div>
    <h1>日志</h1>
    <div class="card grid">
      <div class="toolbar">
        <label>
          条数
          <input v-model.number="limit" type="number" min="1" max="500" />
        </label>
        <button type="button" :disabled="loading" @click="loadLogs">
          {{ loading ? '加载中...' : '刷新' }}
        </button>
      </div>
      <p v-if="error" class="muted">{{ error }}</p>
    </div>

    <div class="card">
      <table>
        <thead>
          <tr>
            <th>时间</th>
            <th>使用者</th>
            <th>操作</th>
            <th>状态</th>
            <th>目标</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in logs" :key="row.id">
            <td>{{ row.created_at }}</td>
            <td>{{ row.actor }}</td>
            <td>{{ row.action }}</td>
            <td>{{ row.status_code || '' }}</td>
            <td class="target-cell">{{ row.target || formatDetail(row.detail) }}</td>
          </tr>
          <tr v-if="!logs.length && !loading">
            <td colspan="5" class="muted">暂无日志</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { listActivityLogs } from '../api/http'

const logs = ref([])
const limit = ref(100)
const loading = ref(false)
const error = ref('')

function formatDetail(detail) {
  if (detail == null || detail === '') return ''
  if (typeof detail === 'string') return detail
  try {
    return JSON.stringify(detail)
  } catch {
    return String(detail)
  }
}

async function loadLogs() {
  loading.value = true
  error.value = ''
  try {
    const res = await listActivityLogs(limit.value || 100)
    if (!res.ok) throw new Error(res.error || '加载失败')
    logs.value = res.data?.logs || []
  } catch (e) {
    error.value = String(e.message || e)
  } finally {
    loading.value = false
  }
}

onMounted(loadLogs)
</script>

<style scoped>
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 10px;
}
.toolbar label {
  display: grid;
  gap: 6px;
  color: var(--muted, #6e6e73);
  font-size: 13px;
}
.toolbar input {
  width: 96px;
}
.target-cell {
  word-break: break-all;
  font-family: ui-monospace, Consolas, 'Courier New', monospace;
  font-size: 12px;
}
</style>
