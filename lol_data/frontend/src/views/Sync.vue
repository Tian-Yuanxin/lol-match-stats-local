<template>
  <div>
    <h1>战绩同步</h1>
    <p class="muted">
      先确认客户端已登录；可用下方「测试 LCU」不入库读取一页战绩。同步入库时可关闭「仅开黑」以导入全部对局。
    </p>
    <div class="card grid">
      <button type="button" :disabled="previewLoading" @click="runPreview">测试 LCU（读取战绩首页，不入库）</button>
      <pre v-if="previewText" class="muted" style="white-space: pre-wrap; font-size: 12px">{{ previewText }}</pre>
    </div>
    <div class="card grid">
      <label><input v-model="partyOnly" type="checkbox" /> 仅导入开黑局（同队绑定好友 ≥2）</label>
      <label>只同步某一账号：填客户端 Riot ID（游戏名#标签），留空则同步全部已绑定</label>
      <input v-model="riotId" type="text" placeholder="例如 peacebishop#75152" />
      <label>最大扫描局数（防止一次过久）</label>
      <input v-model.number="maxGames" type="number" placeholder="默认读配置" />
      <button :disabled="loading" @click="run">开始同步</button>
    </div>
    <div v-if="result" class="card">
      <pre style="white-space: pre-wrap; font-size: 13px">{{ JSON.stringify(result, null, 2) }}</pre>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { sync, lcuPreview } from '../api/http'

const riotId = ref('')
const maxGames = ref(null)
const partyOnly = ref(true)
const loading = ref(false)
const result = ref(null)
const previewLoading = ref(false)
const previewText = ref('')

async function runPreview() {
  previewLoading.value = true
  previewText.value = ''
  try {
    const res = await lcuPreview({ count: 15 })
    previewText.value = JSON.stringify(res, null, 2)
  } catch (e) {
    previewText.value = String(e.message || e)
  } finally {
    previewLoading.value = false
  }
}

async function run() {
  loading.value = true
  result.value = null
  try {
    const body = { party_only: partyOnly.value }
    const rid = riotId.value.trim()
    if (rid) body.riot_id = rid
    if (maxGames.value) body.max_games = maxGames.value
    const res = await sync(body)
    result.value = res
  } finally {
    loading.value = false
  }
}
</script>
