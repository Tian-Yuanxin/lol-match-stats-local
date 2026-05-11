<template>
  <div>
    <h1>数据总览</h1>
    <p class="muted">数据来源为本机英雄联盟客户端 LCU，请先登录客户端后再同步。</p>
    <div class="card grid">
      <label>玩法筛选</label>
      <select v-model="mode" @change="load">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label class="muted" style="display: flex; align-items: center; gap: 8px">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局
      </label>
      <button type="button" @click="load">刷新</button>
    </div>
    <div v-if="err" class="card muted">{{ err }}</div>
    <div v-else class="grid cols-2">
      <div class="card">
        <div>永久入库对局数：<strong>{{ overview.total_battles_in_db ?? '—' }}</strong></div>
        <div class="muted">
          会话缓存（临时查看，关闭后端会清空）：{{ overview.ephemeral_cached_battles ?? 0 }} 局
        </div>
        <div class="muted">开黑对局数（去重，当前口径）：{{ overview.bound_party_battles ?? 0 }}</div>
        <div>整体胜率：<strong>{{ overview.overall_win_rate ?? 0 }}%</strong></div>
        <div class="muted">口径：{{ overview.mode_label || mode }}</div>
        <div v-if="overview.time_filter" class="muted">
          时间筛选：{{ fmtTs(overview.time_filter.game_creation_from) }} —
          {{ fmtTs(overview.time_filter.game_creation_to) }}
        </div>
        <div v-if="overview.stats_include_ephemeral" class="muted">
          提示：总览与曲线已计入会话缓存局；取消勾选后仅看永久入库。
        </div>
      </div>
      <div class="card">
        <h2>趣味榜</h2>
        <div class="muted">场均阵亡（≥3 场）</div>
        <ul>
          <li v-for="r in fun.most_deaths_avg || []" :key="r.user_id">{{ r.display_name }} — {{ r.avg_deaths }}</li>
        </ul>
      </div>
    </div>
    <div class="card">
      <h2>胜率累积曲线</h2>
      <div ref="chartEl" class="chart"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import * as echarts from 'echarts'
import {
  getOverview,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

const mode = ref('all')
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const overview = ref({})
const fun = ref({})
const err = ref('')
const chartEl = ref(null)
let chart

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  load()
}

async function load() {
  err.value = ''
  try {
    const res = await getOverview(statsQuery({ mode: mode.value }))
    if (!res.ok) throw new Error(res.error || '加载失败')
    const d = res.data || {}
    overview.value = d
    fun.value = d.fun || {}
    const series = d.winrate_series || []
    if (!chart && chartEl.value) {
      chart = echarts.init(chartEl.value)
    }
    if (chart) {
      chart.setOption({
        backgroundColor: 'transparent',
        tooltip: { trigger: 'axis' },
        xAxis: {
          type: 'category',
          data: series.map((_, i) => i + 1),
          axisLabel: { color: '#8b9cb3' }
        },
        yAxis: { type: 'value', name: '累积胜率%', axisLabel: { color: '#8b9cb3' } },
        series: [{ type: 'line', smooth: true, data: series.map((p) => p.win_rate_cumulative), color: '#c89b3c' }]
      })
    }
  } catch (e) {
    err.value = String(e.message || e)
  }
}

function onResize() {
  chart && chart.resize()
}

function fmtTs(ms) {
  if (ms == null || ms === '') return '—'
  const n = Number(ms)
  return Number.isFinite(n) ? new Date(n).toLocaleString() : '—'
}

useStatsQueryReload(load)

onMounted(() => {
  load()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart && chart.dispose()
})
</script>
