<template>
  <div class="rank-page">
    <h1>队内排行榜</h1>
    <div class="card grid">
      <label>玩法筛选</label>
      <select v-model="mode" @change="fetch">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label class="muted" style="display: flex; align-items: center; gap: 8px">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局
      </label>
    </div>
    <div class="card">
      <div class="rank-toolbar">
        <button
          v-for="opt in RANK_KINDS"
          :key="opt.value"
          type="button"
          :class="{ muted: kind !== opt.value }"
          :title="opt.hint || undefined"
          @click="kind = opt.value; fetch()"
        >
          {{ opt.label }}
        </button>
      </div>
      <p v-if="kindHint" class="muted rank-hint">{{ kindHint }}</p>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>玩家</th>
            <th>{{ metricColumnLabel }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in tableRows" :key="r.user_id">
            <td>{{ i + 1 }}</td>
            <td>{{ r.display_name }}</td>
            <td>{{ formatMetricCell(r) }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <h2 class="box-section-title">单场指标分布</h2>
      <p class="muted rank-hint">
        与上方相同玩法筛选；每位玩家须在当前口径下至少有
        <strong>{{ boxMinGames }}</strong>
        场才会出现。{{ distTypeHint }}
      </p>
      <div class="box-min-row muted">
        <label>
          分布图类型
          <select v-model="distChartType" class="box-min-select">
            <option value="boxplot">箱线图</option>
            <option value="violin">小提琴图</option>
          </select>
        </label>
        <label>
          玩家显示
          <select v-model="playerRangeMode" class="box-min-select">
            <option value="all">全部</option>
            <option value="top">前 N 名</option>
            <option value="bottom">后 N 名</option>
          </select>
        </label>
        <label v-if="playerRangeMode !== 'all'">
          N
          <select v-model.number="playerRangeN" class="box-min-select">
            <option :value="3">3</option>
            <option :value="5">5</option>
            <option :value="10">10</option>
            <option :value="15">15</option>
          </select>
        </label>
        <label>
          分布图最少场次
          <select v-model.number="boxMinGames" class="box-min-select" @change="fetch">
            <option :value="1">1</option>
            <option :value="3">3</option>
            <option :value="5">5</option>
            <option :value="10">10</option>
          </select>
        </label>
      </div>
      <p v-if="boxHint" class="muted rank-hint">{{ boxHint }}</p>
      <div v-show="!boxHint" ref="boxChartEl" class="rank-box-chart"></div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import * as echarts from 'echarts'
import {
  rankings,
  rankingsMetricBoxplots,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

/** value 与后端 analysis.rankings / api_rankings 一致 */
const RANK_KINDS = [
  { value: 'winrate', label: '胜率' },
  { value: 'mvp', label: 'MVP' },
  { value: 'kda', label: 'KDA' },
  { value: 'avg_damage', label: '场均伤害' },
  { value: 'avg_gold', label: '场均金钱' },
  { value: 'avg_damage_taken', label: '场均承伤' },
  { value: 'avg_kills', label: '场均击杀' },
  { value: 'avg_deaths', label: '场均死亡' },
  { value: 'avg_assists', label: '场均助攻' }
]

const AVG_KIND_HINT =
  '承伤来自对局 stats_json；若早期记录未存明细，承伤可能为 0。场均死亡榜为「死得少靠前」。'

const kind = ref('winrate')
const mode = ref('all')
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const rows = ref([])
const boxMinGames = ref(3)
const distChartType = ref('boxplot')
const playerRangeMode = ref('all')
const playerRangeN = ref(5)
const boxMetrics = ref([])
const boxHint = ref('')
const boxChartEl = ref(null)
let boxChart = null

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  fetch()
}

const kindHint = computed(() => {
  if (kind.value === 'avg_damage_taken' || kind.value === 'avg_deaths') {
    return AVG_KIND_HINT
  }
  return ''
})

const tableRows = computed(() => rows.value.slice(0, 30))

const distTypeHint = computed(() =>
  distChartType.value === 'boxplot'
    ? '箱须为 Tukey 围栏内最值，箱体为四分位距，线为中位数。'
    : '小提琴图展示核密度形状，中心点表示中位数。'
)

const filteredBoxMetrics = computed(() => {
  const metrics = boxMetrics.value || []
  if (!metrics.length) return []
  if (playerRangeMode.value === 'all') return metrics

  const ranked = rows.value || []
  if (!ranked.length) return metrics
  const n = Math.max(1, Number(playerRangeN.value) || 5)
  const chosen =
    playerRangeMode.value === 'top' ? ranked.slice(0, n) : ranked.slice(Math.max(0, ranked.length - n))
  const orderedIds = chosen.map((r) => Number(r.user_id)).filter((x) => Number.isFinite(x))
  if (!orderedIds.length) return metrics
  const order = new Map(orderedIds.map((id, idx) => [id, idx]))

  return metrics.map((m) => {
    const arr = (m.players || [])
      .filter((p) => order.has(Number(p.user_id)))
      .sort((a, b) => (order.get(Number(a.user_id)) ?? 0) - (order.get(Number(b.user_id)) ?? 0))
    return { ...m, players: arr }
  })
})

const metricColumnLabel = computed(() => {
  const k = kind.value
  if (k === 'winrate') return '场次 / 胜率'
  if (k === 'mvp') return 'MVP / 率'
  if (k === 'kda') return '场次 / 场均 KDA'
  const avgMap = {
    avg_damage: '场次 / 场均伤害',
    avg_gold: '场次 / 场均金钱',
    avg_damage_taken: '场次 / 场均承伤',
    avg_kills: '场次 / 场均击杀',
    avg_deaths: '场次 / 场均死亡（少为佳）',
    avg_assists: '场次 / 场均助攻'
  }
  return avgMap[k] || '数据'
})

function formatMetricCell(r) {
  const k = kind.value
  if (k === 'winrate') return `${r.games} / ${r.win_rate}%`
  if (k === 'mvp') return `${r.mvp_count} / ${r.mvp_rate}%`
  if (k === 'kda') return `${r.games} / ${r.avg_kda}`
  if (r.avg_value != null && Number.isFinite(Number(r.avg_value))) {
    return `${r.games} / ${r.avg_value}`
  }
  return '—'
}

function _metricLayout(metrics) {
  const n = metrics.length
  const cols = 2
  const rowsCount = Math.ceil(n / cols)
  const rowHeightPct = 88 / rowsCount
  const grids = []
  const titles = []
  for (let i = 0; i < n; i++) {
    const col = i % cols
    const row = Math.floor(i / cols)
    const left = col === 0 ? '7%' : '55%'
    const top = `${6 + row * rowHeightPct}%`
    const height = `${rowHeightPct - 8}%`
    grids.push({ left, top, width: '38%', height, containLabel: false })
    const titleLeft = col === 0 ? '26%' : '74%'
    const titleTop = `${1 + row * rowHeightPct}%`
    titles.push({
      text: metrics[i].label,
      left: titleLeft,
      top: titleTop,
      textAlign: 'center',
      textStyle: { fontSize: 12, color: '#aabbd4', fontWeight: 600 }
    })
  }
  return { grids, titles }
}

function formatAxisValue(v) {
  const n = Number(v)
  if (!Number.isFinite(n)) return ''
  const a = Math.abs(n)
  if (a >= 1000) return n.toLocaleString('en-US', { maximumFractionDigits: 0 })
  if (a >= 100) return n.toFixed(0)
  if (a >= 10) return n.toFixed(1).replace(/\.0$/, '')
  if (a >= 1) return n.toFixed(2).replace(/0+$/, '').replace(/\.$/, '')
  return n.toFixed(3).replace(/0+$/, '').replace(/\.$/, '')
}

function niceBounds(minV, maxV) {
  let min = Number(minV)
  let max = Number(maxV)
  if (!Number.isFinite(min) || !Number.isFinite(max) || min >= max) return [0, 1]
  const span = max - min
  const rough = span / 5
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(rough, 1e-9))))
  const d = rough / p
  const niceMul = d <= 1 ? 1 : d <= 2 ? 2 : d <= 5 ? 5 : 10
  const step = niceMul * p
  const lo = Math.floor(min / step) * step
  const hi = Math.ceil(max / step) * step
  if (lo === hi) return [lo, lo + step]
  return [lo, hi]
}

function buildBoxplotOption(metrics) {
  if (!metrics?.length || !metrics[0].players?.length) return null
  const n = metrics.length
  const { grids, titles } = _metricLayout(metrics)
  const xAxes = []
  const yAxes = []
  const series = []
  for (let i = 0; i < n; i++) {
    const names = metrics[i].players.map((p) => p.display_name)
    xAxes.push({
      type: 'category',
      gridIndex: i,
      data: names,
      axisLabel: { color: '#6e6e73', rotate: names.length > 4 ? 22 : 0, interval: 0 },
      axisLine: { lineStyle: { color: 'rgba(0, 0, 0, 0.12)' } }
    })
    yAxes.push({
      type: 'value',
      gridIndex: i,
      splitLine: { lineStyle: { color: 'rgba(0, 0, 0, 0.08)' } },
      axisLabel: { color: '#6e6e73', formatter: (v) => formatAxisValue(v) }
    })
    series.push({
      type: 'boxplot',
      name: metrics[i].label,
      xAxisIndex: i,
      yAxisIndex: i,
      data: metrics[i].players.map((p) => p.box),
      itemStyle: {
        color: 'rgba(79, 195, 247, 0.25)',
        borderColor: '#4fc3f7'
      }
    })
  }
  return {
    backgroundColor: 'transparent',
    title: titles,
    grid: grids,
    xAxis: xAxes,
    yAxis: yAxes,
    tooltip: {
      trigger: 'item',
      formatter(params) {
        const si = params.seriesIndex
        const di = params.dataIndex
        const m = metrics[si]
        const pl = m?.players?.[di]
        if (!pl || !Array.isArray(params.value)) return ''
        const [lo, q1, med, q3, hi] = params.value
        return [
          `${pl.display_name}`,
          `${m.label}`,
          `场次 ${pl.games}`,
          `须: ${lo} ~ ${hi}`,
          `四分位: ${q1} ~ ${q3}`,
          `中位数: ${med}`
        ].join('\n')
      }
    },
    series
  }
}

function kdeProfile(values) {
  const arr = (values || []).map((x) => Number(x)).filter((x) => Number.isFinite(x))
  if (!arr.length) return []
  if (arr.length === 1) {
    const v = arr[0]
    return [
      [v - 0.5, 0],
      [v, 1],
      [v + 0.5, 0]
    ]
  }
  let min = Math.min(...arr)
  let max = Math.max(...arr)
  if (min === max) {
    min -= 1
    max += 1
  }
  const n = arr.length
  const mean = arr.reduce((s, v) => s + v, 0) / n
  const variance = arr.reduce((s, v) => s + (v - mean) * (v - mean), 0) / Math.max(1, n - 1)
  const std = Math.sqrt(variance)
  const range = max - min
  const h = Math.max((std > 0 ? 1.06 * std * Math.pow(n, -0.2) : range / 10), 1e-3)
  const lower = min - range * 0.03
  const upper = max + range * 0.03
  const steps = 36
  const root2pi = Math.sqrt(2 * Math.PI)
  const pts = []
  let maxD = 0
  for (let i = 0; i <= steps; i++) {
    const y = lower + ((upper - lower) * i) / steps
    let d = 0
    for (const v of arr) {
      const u = (y - v) / h
      d += Math.exp(-0.5 * u * u) / (root2pi * h)
    }
    d /= n
    if (d > maxD) maxD = d
    pts.push([y, d])
  }
  if (maxD <= 0) return pts.map(([y]) => [y, 0])
  return pts.map(([y, d]) => [y, d / maxD])
}

function buildViolinOption(metrics) {
  if (!metrics?.length || !metrics[0].players?.length) return null
  const n = metrics.length
  const { grids, titles } = _metricLayout(metrics)
  const xAxes = []
  const yAxes = []
  const series = []
  for (let i = 0; i < n; i++) {
    const players = metrics[i].players || []
    const names = players.map((p) => p.display_name)
    const profiles = players.map((p) => kdeProfile(p.values || []))
    let yMin = Number.POSITIVE_INFINITY
    let yMax = Number.NEGATIVE_INFINITY
    for (const prof of profiles) {
      if (!prof.length) continue
      const lo = Number(prof[0][0])
      const hi = Number(prof[prof.length - 1][0])
      if (Number.isFinite(lo) && lo < yMin) yMin = lo
      if (Number.isFinite(hi) && hi > yMax) yMax = hi
    }
    ;[yMin, yMax] = niceBounds(yMin, yMax)
    xAxes.push({
      type: 'value',
      min: -0.5,
      max: Math.max(names.length - 0.5, 0.5),
      interval: 1,
      gridIndex: i,
      axisLabel: {
        color: '#6e6e73',
        formatter(v) {
          const idx = Math.round(v)
          if (idx < 0 || idx >= names.length) return ''
          return names[idx]
        }
      },
      axisLine: { lineStyle: { color: 'rgba(0, 0, 0, 0.12)' } }
    })
    yAxes.push({
      type: 'value',
      gridIndex: i,
      min: yMin,
      max: yMax,
      splitLine: { lineStyle: { color: 'rgba(0, 0, 0, 0.08)' } },
      axisLabel: { color: '#6e6e73', formatter: (v) => formatAxisValue(v) }
    })
    series.push({
      type: 'custom',
      coordinateSystem: 'cartesian2d',
      clip: true,
      name: metrics[i].label,
      xAxisIndex: i,
      yAxisIndex: i,
      renderItem(params, api) {
        const di = params.dataIndex
        const idx = di
        const profile = profiles[di] || []
        if (!profile.length) return null
        const half = 0.36
        const right = []
        const left = []
        for (const [y, d] of profile) {
          right.push(api.coord([idx + d * half, y]))
          left.push(api.coord([idx - d * half, y]))
        }
        const poly = right.concat(left.reverse())
        return {
          type: 'polygon',
          shape: { points: poly },
          style: {
            fill: 'rgba(79, 195, 247, 0.24)',
            stroke: '#4fc3f7',
            lineWidth: 1.2
          }
        }
      },
      data: players.map((p, idx) => ({
        value: [idx],
        display_name: p.display_name,
        games: p.games,
        box: p.box
      }))
    })
    series.push({
      type: 'scatter',
      xAxisIndex: i,
      yAxisIndex: i,
      symbolSize: 6,
      itemStyle: { color: '#e8f1ff' },
      data: players.map((p, idx) => ({
        value: [idx, Array.isArray(p.box) ? p.box[2] : 0],
        display_name: p.display_name,
        games: p.games,
        box: p.box
      }))
    })
  }
  return {
    backgroundColor: 'transparent',
    title: titles,
    grid: grids,
    xAxis: xAxes,
    yAxis: yAxes,
    tooltip: {
      trigger: 'item',
      formatter(params) {
        const d = params.data || {}
        const b = Array.isArray(d.box) ? d.box : null
        if (!b) return ''
        const [lo, q1, med, q3, hi] = b
        return [
          `${d.display_name || ''}`,
          `${params.seriesName || ''}`,
          `场次 ${d.games ?? '-'}`,
          `须: ${lo} ~ ${hi}`,
          `四分位: ${q1} ~ ${q3}`,
          `中位数: ${med}`
        ].join('\n')
      }
    },
    series
  }
}

function disposeBoxChart() {
  if (boxChart) {
    boxChart.dispose()
    boxChart = null
  }
}

function renderBoxChart(metrics) {
  disposeBoxChart()
  const opt = distChartType.value === 'violin' ? buildViolinOption(metrics) : buildBoxplotOption(metrics)
  if (!opt || !boxChartEl.value) return
  boxChart = echarts.init(boxChartEl.value)
  boxChart.setOption(opt, true)
}

function onResize() {
  boxChart && boxChart.resize()
}

async function fetch() {
  const q = statsQuery({ mode: mode.value, min_games: boxMinGames.value })
  const [rankRes, boxRes] = await Promise.all([
    rankings(kind.value, 200, statsQuery({ mode: mode.value })),
    rankingsMetricBoxplots(q)
  ])
  if (rankRes.ok) rows.value = rankRes.data.rows || []

  boxHint.value = ''
  boxMetrics.value = []
  if (!boxRes.ok) {
    boxHint.value = boxRes.error || '分布图数据加载失败'
    await nextTick()
    disposeBoxChart()
    return
  }
  const data = boxRes.data || {}
  const metrics = data.metrics || []
  boxMetrics.value = metrics
  const first = filteredBoxMetrics.value[0]
  if (!first?.players?.length) {
    boxHint.value = `暂无满足「至少 ${data.min_games ?? boxMinGames.value} 场」的玩家，可调低「分布图最少场次」或先同步更多对局。`
    await nextTick()
    disposeBoxChart()
    return
  }
  await nextTick()
  if (!boxChartEl.value) return
  renderBoxChart(filteredBoxMetrics.value)
}

useStatsQueryReload(fetch)

watch(distChartType, async () => {
  if (boxHint.value || !filteredBoxMetrics.value?.length) return
  await nextTick()
  renderBoxChart(filteredBoxMetrics.value)
})

watch([playerRangeMode, playerRangeN], async () => {
  if (boxHint.value || !filteredBoxMetrics.value?.length) return
  await nextTick()
  renderBoxChart(filteredBoxMetrics.value)
})

onMounted(() => {
  fetch()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  disposeBoxChart()
})
</script>

<style scoped>
.rank-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 10px;
  margin-bottom: 10px;
}

.rank-toolbar button {
  padding: 6px 12px;
  font-size: 13px;
  border-radius: 8px;
  color: var(--button-ink, #155a9b);
}

.rank-toolbar button.muted {
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  border-color: rgba(0, 113, 227, 0.2);
  color: var(--accent, #0071e3);
}

.rank-toolbar button.muted:hover:not(:disabled) {
  background: rgba(0, 113, 227, 0.16);
  color: var(--accent, #0071e3);
}

.rank-hint {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.45;
}

.box-section-title {
  font-size: 1.05rem;
  margin: 0 0 8px;
  color: var(--muted, #6e6e73);
  font-weight: 600;
}

.box-min-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 13px;
}

.box-min-select {
  max-width: 120px;
}

.rank-box-chart {
  width: 100%;
  height: 920px;
  min-height: 760px;
}

.rank-page table {
  font-size: 14px;
}

.rank-page th,
.rank-page td {
  padding: 8px 10px;
}
</style>
