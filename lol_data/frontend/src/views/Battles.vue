<template>
  <div>
    <h1>全部战绩列表</h1>
    <div class="card">
      <button :disabled="page <= 1" @click="page--; load()">上一页</button>
      <span class="muted" style="margin: 0 12px">第 {{ page }} 页 / 共 {{ totalPages }} 页</span>
      <button :disabled="page >= totalPages" @click="page++; load()">下一页</button>
      <table>
        <thead>
          <tr>
            <th>game_id</th>
            <th>时间(ms)</th>
            <th>模式</th>
            <th>queue</th>
            <th>时长</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="b in items" :key="b.id">
            <td>{{ b.game_id }}</td>
            <td>{{ b.game_creation }}</td>
            <td :title="b.game_mode">{{ gameModeLabel(b.game_mode) }}</td>
            <td>{{ b.queue_id }}</td>
            <td>{{ b.game_duration }}s</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { battles } from '../api/http'
import { gameModeLabel } from '../utils/gameMode'

const page = ref(1)
const limit = ref(25)
const total = ref(0)
const items = ref([])

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / limit.value)))

async function load() {
  const res = await battles(page.value, limit.value)
  if (!res.ok) return
  const d = res.data || {}
  items.value = d.items || []
  total.value = d.total || 0
}

onMounted(load)
</script>
