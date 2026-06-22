<template>
  <div class="home-page">
    <section class="home-hero" data-reveal>
      <div class="rift-map" aria-hidden="true">
        <svg viewBox="0 0 680 360" role="img">
          <path class="rift-terrain" d="M76 70 C168 34 268 40 378 92 C486 142 570 124 624 74" />
          <path class="rift-terrain" d="M54 286 C160 316 260 306 360 252 C470 194 548 202 626 286" />
          <path class="rift-lane rift-top" d="M70 88 C174 54 286 60 390 116 C494 170 576 138 626 86" />
          <path class="rift-lane rift-mid" d="M88 286 C204 234 286 194 358 166 C444 132 528 104 606 76" />
          <path class="rift-lane rift-bot" d="M64 292 C168 324 282 318 384 260 C486 202 570 214 628 292" />
          <path class="rift-river" d="M90 184 C166 128 244 150 314 184 C386 220 456 222 594 166" />
          <g class="rift-nodes">
            <circle cx="82" cy="92" r="5" />
            <circle cx="358" cy="166" r="6" />
            <circle cx="626" cy="292" r="5" />
            <circle cx="314" cy="184" r="4" />
            <circle cx="486" cy="202" r="4" />
          </g>
        </svg>
        <div class="lane-markers">
          <span>上路</span>
          <span>打野</span>
          <span>中路</span>
          <span>射手</span>
          <span>辅助</span>
        </div>
      </div>

      <div class="hero-copy">
        <p class="home-kicker">Rift State</p>
        <h1>{{ battleVerdict }}</h1>
        <p class="muted">{{ heroLine }}</p>
      </div>

      <div class="hero-status-strip" aria-label="当前战况摘要">
        <div v-for="item in heroStats" :key="item.label" class="hero-status" :class="item.tone">
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
        </div>
      </div>

      <div class="home-actions">
        <label>
          <span>玩法口径</span>
          <select v-model="mode" @change="load">
            <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
          </select>
        </label>
        <label class="cache-switch">
          <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
          <span>计入会话缓存局</span>
        </label>
        <button type="button" @click="load">刷新</button>
      </div>
    </section>

    <div v-if="err" class="card home-error" data-reveal>{{ err }}</div>

    <template v-else>
      <section class="metric-grid">
        <article
          v-for="(card, i) in summaryCards"
          :key="card.label"
          class="metric-card card"
          :class="{ primary: card.primary }"
          :style="{ '--reveal-delay': `${(i + 1) * 55}ms` }"
          data-reveal
        >
          <span class="metric-label">{{ card.label }}</span>
          <strong>{{ card.value }}</strong>
          <span class="metric-meta">{{ card.meta }}</span>
        </article>
      </section>

      <section class="home-grid">
        <article class="card insight-card" data-reveal>
          <div class="section-head">
            <div>
              <p class="home-kicker">Scope</p>
              <h2>当前统计口径</h2>
            </div>
          </div>
          <dl class="detail-list">
            <div>
              <dt>玩法</dt>
              <dd>{{ modeLabel }}</dd>
            </div>
            <div>
              <dt>时间范围</dt>
              <dd>{{ rangeText }}</dd>
            </div>
            <div>
              <dt>缓存状态</dt>
              <dd>{{ overview.stats_include_ephemeral ? '已计入会话缓存局' : '仅统计永久入库' }}</dd>
            </div>
          </dl>
          <p v-if="overview.stats_include_ephemeral" class="muted insight-note">
            会话缓存局会在后端关闭后清空，取消勾选后只看永久入库数据。
          </p>
        </article>

        <article class="card fun-card" data-reveal>
          <div class="section-head">
            <div>
              <p class="home-kicker">Fun Board</p>
              <h2>场均阵亡榜</h2>
            </div>
            <span class="muted">≥3 场</span>
          </div>
          <ol v-if="topDeaths.length" class="fun-list">
            <li v-for="(r, i) in topDeaths" :key="r.user_id || r.display_name">
              <span class="rank-index">{{ i + 1 }}</span>
              <span class="rank-name">{{ r.display_name }}</span>
              <strong>{{ r.avg_deaths }}</strong>
            </li>
          </ol>
          <p v-else class="muted empty-text">暂无足够样本。</p>
        </article>
      </section>

      <section class="card chart-card" data-reveal>
        <div class="section-head">
          <div>
            <p class="home-kicker">Trend</p>
            <h2>胜率累积曲线</h2>
          </div>
          <span class="muted">虚线为 50% 基准线</span>
        </div>
        <div ref="chartEl" class="chart"></div>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, onMounted, onBeforeUnmount } from 'vue'
import {
  getOverview,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'
import { useScrollReveal } from '../composables/useScrollReveal'

const mode = ref('all')
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const overview = ref({})
const fun = ref({})
const err = ref('')
const chartEl = ref(null)
let chart
let echartsModule
const { refreshReveal } = useScrollReveal()

const topDeaths = computed(() => (fun.value.most_deaths_avg || []).slice(0, 5))
const modeLabel = computed(() => overview.value.mode_label || MODE_OPTIONS.find((m) => m.value === mode.value)?.label || mode.value)
const winRate = computed(() => Number(overview.value.overall_win_rate))
const totalBattles = computed(() => Number(overview.value.total_battles_in_db))

const battleVerdict = computed(() => {
  if (!Number.isFinite(totalBattles.value) || totalBattles.value <= 0) return '等待战绩同步'
  if (!Number.isFinite(winRate.value)) return '战况待计算'
  if (winRate.value >= 55) return '手感在线'
  if (winRate.value >= 51) return '状态稳定'
  if (winRate.value >= 48) return '局势五五开'
  return '需要稳住节奏'
})

const heroLine = computed(() => {
  const scope = overview.value.time_filter ? '当前筛选' : '全量战况'
  return `${scope} · ${modeLabel.value} · ${fmtCount(overview.value.total_battles_in_db)} 局样本`
})

const heroStats = computed(() => [
  { label: '胜率', value: fmtPct(overview.value.overall_win_rate), tone: 'accent' },
  { label: '开黑样本', value: fmtCount(overview.value.bound_party_battles), tone: 'gold' },
  { label: '缓存局', value: fmtCount(overview.value.ephemeral_cached_battles), tone: '' }
])

const rangeText = computed(() => {
  const filter = overview.value.time_filter
  if (!filter) return '未限制'
  return `${fmtTs(filter.game_creation_from)} 至 ${fmtTs(filter.game_creation_to)}`
})

const summaryCards = computed(() => [
  {
    label: '永久入库',
    value: fmtCount(overview.value.total_battles_in_db),
    meta: '稳定保存的对局',
    primary: true
  },
  {
    label: '当前胜率',
    value: fmtPct(overview.value.overall_win_rate),
    meta: modeLabel.value
  },
  {
    label: '开黑对局',
    value: fmtCount(overview.value.bound_party_battles),
    meta: '当前口径去重'
  },
  {
    label: '会话缓存',
    value: fmtCount(overview.value.ephemeral_cached_battles),
    meta: includeCacheStats.value ? '已计入统计' : '未计入统计'
  }
])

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
    renderChart(d.winrate_series || []).catch(() => {})
  } catch (e) {
    err.value = String(e.message || e)
  } finally {
    await refreshReveal()
  }
}

async function loadEcharts() {
  if (!echartsModule) {
    echartsModule = await import('echarts')
  }
  return echartsModule
}

async function renderChart(series) {
  const echarts = await loadEcharts()
  if (!chart && chartEl.value) {
    chart = echarts.init(chartEl.value)
  }
  if (!chart) return
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  chart.setOption({
    backgroundColor: 'transparent',
    animation: !reduceMotion,
    animationDuration: reduceMotion ? 0 : 900,
    animationEasing: 'cubicOut',
    grid: { left: 36, right: 18, top: 34, bottom: 30 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(255, 255, 255, 0.92)',
      borderColor: 'rgba(52, 67, 86, 0.12)',
      textStyle: { color: '#1d1d1f' },
      extraCssText: 'box-shadow: 0 18px 45px rgba(38,48,64,.16); border-radius: 8px;'
    },
    xAxis: {
      type: 'category',
      data: series.map((_, i) => i + 1),
      boundaryGap: false,
      axisLine: { lineStyle: { color: 'rgba(52, 67, 86, 0.14)' } },
      axisTick: { show: false },
      axisLabel: { color: '#6e6e73' }
    },
    yAxis: {
      type: 'value',
      name: '累积胜率%',
      nameTextStyle: { color: '#6e6e73' },
      splitLine: { lineStyle: { color: 'rgba(52, 67, 86, 0.09)' } },
      axisLabel: { color: '#6e6e73' }
    },
    series: [
      {
        type: 'line',
        smooth: true,
        showSymbol: false,
        animationDuration: reduceMotion ? 0 : 900,
        animationDelay: reduceMotion ? 0 : 160,
        data: series.map((p) => p.win_rate_cumulative),
        color: '#3f7fa8',
        lineStyle: { width: 3 },
        markLine: {
          symbol: 'none',
          label: { color: '#8a7a45', formatter: '50%' },
          lineStyle: { color: 'rgba(166, 132, 55, 0.44)', type: 'dashed' },
          data: [{ yAxis: 50 }]
        },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(63, 127, 168, 0.24)' },
              { offset: 1, color: 'rgba(63, 127, 168, 0.02)' }
            ]
          }
        }
      }
    ]
  })
}

function onResize() {
  chart && chart.resize()
}

function fmtCount(v) {
  const n = Number(v)
  return Number.isFinite(n) ? n.toLocaleString() : '—'
}

function fmtPct(v) {
  const n = Number(v)
  return Number.isFinite(n) ? `${n}%` : '0%'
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

<style scoped>
.home-page {
  display: grid;
  gap: 18px;
}

.home-hero {
  position: relative;
  overflow: hidden;
  min-height: 214px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(320px, 0.72fr);
  grid-template-areas:
    'copy status'
    'actions status';
  gap: 22px;
  align-items: end;
  padding: 28px;
  border: 1px solid var(--glass-border);
  border-radius: 8px;
  background:
    linear-gradient(140deg, rgba(255, 255, 255, 0.88), rgba(255, 255, 255, 0.38) 54%, rgba(224, 244, 251, 0.74)),
    linear-gradient(36deg, rgba(63, 127, 168, 0.13), rgba(255, 255, 255, 0) 48%, rgba(166, 132, 55, 0.1));
  box-shadow:
    0 30px 74px rgba(38, 48, 64, 0.14),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(38px) saturate(1.62);
  -webkit-backdrop-filter: blur(38px) saturate(1.62);
}

.home-hero::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    linear-gradient(118deg, rgba(255, 255, 255, 0.86), rgba(255, 255, 255, 0) 30%),
    repeating-linear-gradient(116deg, rgba(255, 255, 255, 0) 0 28px, rgba(255, 255, 255, 0.22) 29px, rgba(255, 255, 255, 0) 32px);
  opacity: 0.82;
  animation: heroGlassDrift 12s ease-in-out infinite alternate;
}

.home-hero > * {
  position: relative;
  z-index: 1;
}

.home-hero > .rift-map {
  position: absolute;
  inset: 10px 22px 8px 22px;
  z-index: 0;
  pointer-events: none;
}

.rift-map svg {
  position: absolute;
  inset: 0 0 0 auto;
  width: min(58%, 640px);
  height: 100%;
  opacity: 0.56;
  filter: drop-shadow(0 18px 42px rgba(38, 48, 64, 0.08));
}

.rift-terrain,
.rift-lane,
.rift-river {
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.rift-terrain {
  stroke: rgba(255, 255, 255, 0.54);
  stroke-width: 28;
}

.rift-lane {
  stroke: rgba(63, 127, 168, 0.22);
  stroke-width: 4;
  stroke-dasharray: 8 14;
  animation: riftPathFlow 13s linear infinite;
}

.rift-mid {
  stroke: rgba(36, 91, 134, 0.28);
  stroke-width: 5;
}

.rift-bot {
  stroke: rgba(166, 132, 55, 0.2);
}

.rift-river {
  stroke: rgba(63, 127, 168, 0.16);
  stroke-width: 18;
}

.rift-nodes circle {
  fill: rgba(255, 255, 255, 0.74);
  stroke: rgba(63, 127, 168, 0.3);
  stroke-width: 2;
  transform-box: fill-box;
  transform-origin: center;
  animation: riftNodePulse 4.8s ease-in-out infinite;
}

.rift-nodes circle:nth-child(2),
.rift-nodes circle:nth-child(5) {
  stroke: rgba(166, 132, 55, 0.34);
  animation-delay: 1.2s;
}

.lane-markers {
  position: absolute;
  right: 10px;
  bottom: 16px;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 7px;
  max-width: 330px;
  opacity: 0.62;
}

.lane-markers span {
  min-width: 42px;
  padding: 5px 8px;
  border: 1px solid rgba(63, 127, 168, 0.16);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.36);
  color: rgba(36, 91, 134, 0.86);
  font-size: 12px;
  font-weight: 700;
  text-align: center;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.72);
  backdrop-filter: blur(14px) saturate(1.2);
  -webkit-backdrop-filter: blur(14px) saturate(1.2);
}

.hero-copy {
  grid-area: copy;
}

.home-kicker {
  margin: 0 0 6px;
  color: var(--button-ink, #245b86);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.home-hero h1 {
  margin: 0 0 8px;
  font-size: clamp(38px, 5vw, 68px);
  line-height: 0.95;
  font-weight: 780;
}

.hero-status-strip {
  grid-area: status;
  display: grid;
  grid-template-columns: 1fr;
  gap: 10px;
}

.hero-status {
  min-height: 58px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
  padding: 12px 14px;
  border: 1px solid rgba(52, 67, 86, 0.1);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.5);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.72),
    0 10px 24px rgba(38, 48, 64, 0.08);
  transition:
    border-color 180ms ease,
    box-shadow 180ms ease,
    transform 180ms ease,
    background 180ms ease;
}

.hero-status:hover {
  background: rgba(255, 255, 255, 0.62);
  border-color: rgba(63, 127, 168, 0.2);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.82),
    0 14px 30px rgba(38, 48, 64, 0.1);
  transform: translateY(-1px);
}

.hero-status span {
  color: var(--muted);
  font-size: 13px;
}

.hero-status strong {
  color: var(--text);
  font-size: 26px;
  line-height: 1;
}

.hero-status.accent strong {
  color: var(--button-ink, #245b86);
}

.hero-status.gold strong {
  color: var(--accent-gold, #9b7628);
}

.home-actions {
  grid-area: actions;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.home-actions label {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}

.cache-switch {
  min-height: 38px;
  padding: 0 10px;
  border: 1px solid rgba(52, 67, 86, 0.12);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.42);
}

.cache-switch input {
  width: 16px;
  height: 16px;
}

.home-error {
  color: var(--danger);
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.metric-card {
  min-height: 118px;
  margin: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.92), rgba(247, 250, 252, 0.78)),
    rgba(255, 255, 255, 0.72);
  backdrop-filter: blur(20px) saturate(1.24);
  -webkit-backdrop-filter: blur(20px) saturate(1.24);
  transition:
    border-color 180ms ease,
    box-shadow 180ms ease,
    transform 180ms ease;
}

.metric-card:hover {
  border-color: rgba(63, 127, 168, 0.18);
  box-shadow:
    0 22px 56px rgba(38, 48, 64, 0.14),
    0 1px 0 rgba(255, 255, 255, 0.72),
    0 0 0 1px rgba(255, 255, 255, 0.16),
    var(--glass-highlight);
  transform: translateY(-2px);
}

.metric-card.primary {
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.95), rgba(234, 246, 251, 0.72) 52%, rgba(225, 241, 247, 0.82)),
    linear-gradient(32deg, rgba(63, 127, 168, 0.14), rgba(255, 255, 255, 0) 55%);
}

.metric-label,
.metric-meta {
  color: var(--muted);
  font-size: 13px;
}

.metric-card strong {
  font-size: clamp(30px, 4vw, 46px);
  line-height: 1;
  color: var(--text);
  font-weight: 760;
}

.home-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(320px, 0.9fr);
  gap: 14px;
}

.insight-card,
.fun-card,
.chart-card {
  margin: 0;
}

.section-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}

.section-head h2 {
  margin: 0;
  color: var(--text);
  font-size: 20px;
  font-weight: 720;
}

.detail-list {
  display: grid;
  gap: 10px;
  margin: 0;
}

.detail-list div {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
  padding: 10px 0;
  border-bottom: 1px solid rgba(52, 67, 86, 0.1);
}

.detail-list div:last-child {
  border-bottom: 0;
}

.detail-list dt {
  color: var(--muted);
  font-size: 13px;
}

.detail-list dd {
  margin: 0;
  color: var(--text);
  font-weight: 600;
}

.insight-note {
  margin: 14px 0 0;
}

.fun-list {
  list-style: none;
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
}

.fun-list li {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  padding: 8px 10px;
  border: 1px solid rgba(52, 67, 86, 0.1);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.38);
  transition:
    border-color 160ms ease,
    background 160ms ease,
    transform 160ms ease;
}

.fun-list li:hover {
  border-color: rgba(63, 127, 168, 0.2);
  background: rgba(255, 255, 255, 0.58);
  transform: translateX(2px);
}

.rank-index {
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  color: var(--button-ink, #245b86);
  background: var(--button-glass, rgba(255, 255, 255, 0.64));
  font-size: 12px;
  font-weight: 700;
}

.rank-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 650;
}

.fun-list strong {
  color: var(--button-ink, #245b86);
}

.empty-text {
  margin: 0;
}

.chart-card {
  padding-bottom: 12px;
}

.chart-card .chart {
  height: 310px;
}

@keyframes heroGlassDrift {
  from {
    transform: translateX(-18px);
    opacity: 0.72;
  }
  to {
    transform: translateX(18px);
    opacity: 0.9;
  }
}

@keyframes riftPathFlow {
  from {
    stroke-dashoffset: 0;
  }
  to {
    stroke-dashoffset: -88;
  }
}

@keyframes riftNodePulse {
  0%,
  100% {
    opacity: 0.62;
    transform: scale(1);
  }
  50% {
    opacity: 1;
    transform: scale(1.24);
  }
}

@media (max-width: 1060px) {
  .home-hero {
    grid-template-columns: 1fr;
    grid-template-areas:
      'copy'
      'status'
      'actions';
  }

  .hero-status-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .rift-map svg {
    width: 100%;
    opacity: 0.36;
  }

  .lane-markers {
    right: 12px;
    bottom: 12px;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .home-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 720px) {
  .home-hero {
    padding: 20px;
  }

  .home-hero > .rift-map {
    inset: 4px;
  }

  .rift-map svg {
    width: 118%;
    transform: translateX(12%);
    opacity: 0.26;
  }

  .lane-markers {
    display: none;
  }

  .hero-status-strip {
    grid-template-columns: 1fr;
  }

  .home-actions {
    justify-content: flex-start;
  }

  .metric-grid {
    grid-template-columns: 1fr;
  }

  .detail-list div {
    grid-template-columns: 1fr;
    gap: 4px;
  }
}
</style>
