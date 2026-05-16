<template>
  <div>
    <h1>个人数据</h1>
    <div class="card grid">
      <label>玩法筛选（大乱斗/斗魂不使用峡谷分路图）</label>
      <select v-model="mode">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label>选择玩家（展示为游戏内 Riot ID：游戏名#标签）</label>
      <select v-model="selection">
        <option disabled value="">请选择</option>
        <option v-for="u in users" :key="u.id" :value="optionValue(u)">{{ optionLabel(u) }}</option>
      </select>
      <label class="muted" style="display: flex; align-items: center; gap: 8px">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局
      </label>
      <button :disabled="!selection || loading" @click="load">加载</button>
    </div>
    <p v-if="stats.message" class="muted">{{ stats.message }}</p>
    <div v-if="stats.games > 0" class="card">
      <p class="muted">当前口径：<strong>{{ stats.mode_label || mode }}</strong></p>
      <div class="grid cols-2">
        <div>
          <div>场次 {{ stats.games }} — 胜 {{ stats.wins }} / 负 {{ stats.losses }}</div>
          <div>胜率 <strong>{{ stats.win_rate }}%</strong></div>
          <div class="muted">场均 K/D/A {{ stats.avg_kills }} / {{ stats.avg_deaths }} / {{ stats.avg_assists }}</div>
          <div>平均 KDA <strong>{{ stats.avg_kda }}</strong></div>
        </div>
        <div>
          <div>MVP（队内最佳近似）{{ stats.mvp_count }} — 率 {{ stats.mvp_rate }}%</div>
          <div class="muted">败方 MVP {{ stats.loss_side_mvp_count }}</div>
          <p v-if="stats.mvp_note" class="muted rating-hint">{{ stats.mvp_note }}</p>
          <div class="muted">趣味躺赢场次 {{ stats.fun_lay_wins }}</div>
          <div class="muted">平均参团率 {{ stats.avg_kill_participation }}%</div>
        </div>
      </div>
      <div v-if="trends.games" class="muted" style="margin-top: 12px">
        近 {{ trends.window_games || 20 }} 场滚动胜率 <strong>{{ trends.rolling_win_rate_last_window_pct }}%</strong>
        · 当前连胜/连败 <strong>{{ trends.current_streak }}</strong>
        · 历史最长连胜 {{ trends.best_win_streak }} / 最长连败 {{ trends.worst_loss_streak }}
      </div>
      <template v-if="laneChartOk">
        <h2>各位置平均评分（仅召唤师峡谷）</h2>
        <div ref="chartEl" class="chart"></div>
      </template>
      <p v-else-if="stats.games > 0" class="muted">{{ laneNote }}</p>
    </div>
    <p v-if="msg && !stats.games" class="muted">{{ msg }}</p>
  </div>
</template>

<script setup>
import { ref, onMounted, watch, onBeforeUnmount, nextTick, computed } from 'vue'
import * as echarts from 'echarts'
import {
  listUsers,
  userStats,
  userTrends,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const users = ref([])
const selection = ref('')
const mode = ref('all')
const stats = ref({})
const trends = ref({})
const msg = ref('')
const loading = ref(false)
const chartEl = ref(null)
let chart

const laneNote = computed(() => stats.value.lane_avg_score_rank_note || '非召唤师峡谷或未包含峡谷场次时不展示分路图。')

const laneChartOk = computed(() => {
  if (mode.value !== 'all' && mode.value !== 'sr_like') return false
  const lanes = stats.value.lane_avg_score_rank
  return Array.isArray(lanes) && lanes.length > 0
})

async function refreshUsers() {
  const res = await listUsers()
  if (res.ok) users.value = res.data || []
}

function optionLabel(u) {
  if (u.game_name && u.tag_line) return `${u.game_name}#${u.tag_line}`
  return `${u.display_name}（内部 id ${u.id}，无游戏名时请先在客户端绑定同步）`
}

function optionValue(u) {
  if (u.game_name && u.tag_line) return `riot:${u.game_name}#${u.tag_line}`
  return `id:${u.id}`
}

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  if (selection.value) load()
}

async function load() {
  msg.value = ''
  loading.value = true
  stats.value = {}
  trends.value = {}
  try {
    const v = selection.value
    const modeParam = statsQuery({ mode: mode.value })
    let res
    let trendRes
    if (v.startsWith('riot:')) {
      const q = { riot_id: v.slice(5) }
      res = await userStats(q, modeParam)
      trendRes = await userTrends(q, modeParam)
    } else if (v.startsWith('id:')) {
      const id = Number(v.slice(3))
      res = await userStats(id, modeParam)
      trendRes = await userTrends(id, modeParam)
    } else {
      throw new Error('无效选择')
    }
    if (!res.ok) throw new Error(res.error)
    stats.value = res.data || {}
    if (trendRes.ok) trends.value = trendRes.data || {}

    const lanes = stats.value.lane_avg_score_rank || []
    await nextTick()
    if (lanes.length) {
      if (!chart && chartEl.value) chart = echarts.init(chartEl.value)
      if (chart) {
        chart.setOption({
          backgroundColor: 'transparent',
          tooltip: {},
          xAxis: { type: 'category', data: lanes.map((x) => x.lane), axisLabel: { color: '#8b9cb3' } },
          yAxis: { type: 'value', axisLabel: { color: '#8b9cb3' } },
          series: [{ type: 'bar', data: lanes.map((x) => x.avg_score), color: '#4fc3f7' }]
        })
      }
    } else if (chart) {
      chart.clear()
    }
    if (!stats.value.games) msg.value = stats.value.message || '暂无数据'
  } catch (e) {
    msg.value = String(e.message || e)
  } finally {
    loading.value = false
  }
}

function onResize() {
  chart && chart.resize()
}

async function onStatsQueryChanged() {
  await refreshUsers()
  if (selection.value) await load()
}

useStatsQueryReload(onStatsQueryChanged)

onMounted(() => {
  refreshUsers()
  window.addEventListener('resize', onResize)
})

watch(selection, () => {
  stats.value = {}
  trends.value = {}
})

watch(mode, () => {
  if (selection.value) {
    load()
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart && chart.dispose()
})
</script>
