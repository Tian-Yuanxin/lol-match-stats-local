<template>
  <div>
    <h1>个人数据</h1>
    <div class="card grid">
      <label>选择玩家（展示为游戏内 Riot ID：游戏名#标签）</label>
      <select v-model="selection">
        <option disabled value="">请选择</option>
        <option v-for="u in users" :key="u.id" :value="optionValue(u)">{{ optionLabel(u) }}</option>
      </select>
      <button :disabled="!selection || loading" @click="load">加载</button>
    </div>
    <p v-if="stats.message" class="muted">{{ stats.message }}</p>
    <div v-if="stats.games > 0" class="card">
      <div class="grid cols-2">
        <div>
          <div>场次 {{ stats.games }} — 胜 {{ stats.wins }} / 负 {{ stats.losses }}</div>
          <div>胜率 <strong>{{ stats.win_rate }}%</strong></div>
          <div class="muted">场均 K/D/A {{ stats.avg_kills }} / {{ stats.avg_deaths }} / {{ stats.avg_assists }}</div>
          <div>平均 KDA <strong>{{ stats.avg_kda }}</strong></div>
        </div>
        <div>
          <div>MVP（近似）{{ stats.mvp_count }} — 率 {{ stats.mvp_rate }}%</div>
          <div class="muted">败方 MVP {{ stats.loss_side_mvp_count }}</div>
          <div class="muted">趣味躺赢场次 {{ stats.fun_lay_wins }}</div>
          <div class="muted">平均参团率 {{ stats.avg_kill_participation }}%</div>
        </div>
      </div>
      <h2>各位置平均评分</h2>
      <div ref="chartEl" class="chart"></div>
    </div>
    <p v-if="msg && !stats.games" class="muted">{{ msg }}</p>
  </div>
</template>

<script setup>
import { ref, onMounted, watch, onBeforeUnmount, nextTick } from 'vue'
import * as echarts from 'echarts'
import { listUsers, userStats } from '../api/http'

const users = ref([])
const selection = ref('')
const stats = ref({})
const msg = ref('')
const loading = ref(false)
const chartEl = ref(null)
let chart

async function refreshUsers() {
  const res = await listUsers()
  if (res.ok) users.value = res.data || []
}

function optionLabel(u) {
  if (u.game_name && u.tag_line) return `${u.game_name}#${u.tag_line}`
  return `${u.display_name}（内部 id ${u.id}，无游戏名时请先在客户端绑定同步）`
}

/** riot:游戏名#标签 或 id:数字 */
function optionValue(u) {
  if (u.game_name && u.tag_line) return `riot:${u.game_name}#${u.tag_line}`
  return `id:${u.id}`
}

async function load() {
  msg.value = ''
  loading.value = true
  stats.value = {}
  try {
    const v = selection.value
    let res
    if (v.startsWith('riot:')) {
      res = await userStats({ riot_id: v.slice(5) })
    } else if (v.startsWith('id:')) {
      res = await userStats(Number(v.slice(3)))
    } else {
      throw new Error('无效选择')
    }
    if (!res.ok) throw new Error(res.error)
    stats.value = res.data || {}
    const lanes = stats.value.lane_avg_score_rank || []
    await nextTick()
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

onMounted(() => {
  refreshUsers()
  window.addEventListener('resize', onResize)
})

watch(selection, () => {
  stats.value = {}
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart && chart.dispose()
})
</script>
