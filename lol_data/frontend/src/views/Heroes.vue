<template>
  <div>
    <h1>英雄数据分析</h1>
    <p class="muted">
      头像优先使用本机客户端（LCU）；未登录时自动使用 Data Dragon / Community Dragon，中文名仍来自本地战绩与英雄缓存。
    </p>
    <div class="card grid">
      <label>玩法筛选</label>
      <select v-model="mode">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label>玩家（游戏名#标签）</label>
      <select v-model="selection">
        <option disabled value="">请选择</option>
        <option v-for="u in users" :key="u.id" :value="optionValue(u)">{{ optionLabel(u) }}</option>
      </select>
      <button :disabled="!selection" @click="load">加载</button>
    </div>
    <div v-if="best" class="card muted hero-highlight">
      <span class="hero-pair">
        <ChampionIcon :champion-id="best.champion_id" :champion-name="best.champion_name" :size="48" />
        <span>样本≥{{ minG }}：最强 <strong>{{ best.champion_name }}</strong>（胜率 {{ best.win_rate }}%）</span>
      </span>
      <span v-if="worst" class="hero-pair">
        <ChampionIcon :champion-id="worst.champion_id" :champion-name="worst.champion_name" :size="48" />
        <span>最弱 <strong>{{ worst.champion_name }}</strong>（{{ worst.win_rate }}%）</span>
      </span>
    </div>
    <div class="card">
      <div ref="chartEl" class="chart" style="height: 360px"></div>
    </div>
    <div v-if="heroes.length" class="card">
      <h2 class="h2-inline">出场英雄（图标来自 LCU）</h2>
      <div class="hero-strip">
        <div v-for="h in heroes" :key="h.champion_id" class="hero-chip">
          <ChampionIcon :champion-id="h.champion_id" :champion-name="h.champion_name" :size="44" />
          <div class="hero-chip-meta">
            <span class="hero-chip-name">{{ h.champion_name }}</span>
            <span class="muted"
              >{{ h.games }}场 · {{ h.win_rate }}%
              <template v-if="h.avg_total_damage != null"> · 均伤 {{ h.avg_total_damage }}</template>
              <template v-if="h.avg_cspm != null"> · CSPM {{ h.avg_cspm }}</template></span
            >
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import * as echarts from 'echarts'
import { listUsers, userHeroes, MODE_OPTIONS } from '../api/http'
import ChampionIcon from '../components/ChampionIcon.vue'

const mode = ref('all')
const users = ref([])
const selection = ref('')
const best = ref(null)
const worst = ref(null)
const heroes = ref([])
const minG = 3
const chartEl = ref(null)
let chart

async function refreshUsers() {
  const res = await listUsers()
  if (res.ok) users.value = res.data || []
}

function optionLabel(u) {
  if (u.game_name && u.tag_line) return `${u.game_name}#${u.tag_line}`
  return `${u.display_name}（id ${u.id}）`
}

function optionValue(u) {
  if (u.game_name && u.tag_line) return `riot:${u.game_name}#${u.tag_line}`
  return `id:${u.id}`
}

async function load() {
  const v = selection.value
  let q
  if (v.startsWith('riot:')) q = { riot_id: v.slice(5) }
  else if (v.startsWith('id:')) q = Number(v.slice(3))
  else return
  const res = await userHeroes(q, minG, { mode: mode.value })
  if (!res.ok) return
  const d = res.data || {}
  best.value = d.best
  worst.value = d.worst
  const slice = (d.heroes || []).slice(0, 24)
  heroes.value = slice
  await nextTick()
  if (!chart && chartEl.value) chart = echarts.init(chartEl.value)
  if (chart) {
    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      xAxis: {
        type: 'category',
        data: slice.map((h) => h.champion_name),
        axisLabel: { color: '#8b9cb3', rotate: 40 }
      },
      yAxis: { type: 'value', name: '胜率%', axisLabel: { color: '#8b9cb3' } },
      series: [{ type: 'bar', data: slice.map((h) => h.win_rate), color: '#81c784' }]
    })
  }
}

function onResize() {
  chart && chart.resize()
}

watch(mode, () => {
  if (selection.value) load()
})

onMounted(() => {
  refreshUsers()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart && chart.dispose()
})
</script>

<style scoped>
.hero-highlight {
  display: flex;
  flex-wrap: wrap;
  gap: 16px 24px;
  align-items: center;
}
.hero-pair {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.h2-inline {
  margin: 0 0 12px;
  font-size: 1.05rem;
}
.hero-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 16px;
}
.hero-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.hero-chip-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.hero-chip-name {
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 120px;
}
</style>
