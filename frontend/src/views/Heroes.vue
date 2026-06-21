<template>
  <div class="heroes-page">
    <h1>英雄数据分析</h1>
    <p class="muted heroes-lead">
      头像走 LCU / CDN；中文名来自本地缓存。玩法筛选对下列两项同时生效。
    </p>
    <p v-if="includeCacheStats" class="muted heroes-lead heroes-cache-hint">
      当前英雄统计已计入会话缓存局（与总览等页的勾选共用设置）。
    </p>

    <div class="card heroes-toolbar">
      <div class="heroes-toolbar-row">
        <span class="t-label">玩法</span>
        <select v-model="mode" class="t-select t-mode">
          <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
        </select>

        <label class="t-label muted-cache">
          <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
          统计包含会话缓存局
        </label>

        <span class="t-gap" />

        <span class="t-label">按玩家</span>
        <select v-model="selection" class="t-select t-wide">
          <option disabled value="">玩家</option>
          <option v-for="u in users" :key="u.id" :value="optionValue(u)">{{ optionLabel(u) }}</option>
        </select>
        <button type="button" class="t-btn" :disabled="!selection || playerLoading" @click="load">
          {{ playerLoading ? '…' : '加载' }}
        </button>

        <span class="t-gap" />

        <span class="t-label">按英雄</span>
        <select v-model="byChampionId" class="t-select t-wide">
          <option value="">英雄</option>
          <option v-for="c in championsPlayedList" :key="c.champion_id" :value="String(c.champion_id)">
            {{ c.champion_name }}（{{ c.games }}）
          </option>
        </select>
        <span class="t-label t-subtle">≥</span>
        <input v-model.number="byChampionMinG" class="t-num" type="number" min="1" max="999" title="最少场次" />
        <button type="button" class="t-btn" :disabled="!byChampionId || byChampionLoading" @click="loadByChampion">
          {{ byChampionLoading ? '…' : '查询' }}
        </button>
      </div>
    </div>

    <div class="card heroes-results">
      <div class="results-head">
        <span v-if="playerLoading || byChampionLoading" class="muted">加载中…</span>
        <template v-else>
          <span v-if="resultsSource === 'player'" class="results-title">
            按玩家 · {{ playerCaption }} · 样本≥{{ minG }}
          </span>
          <span v-else-if="resultsSource === 'champion'" class="results-title">
            按英雄 · {{ byChampionMeta.champion_name || '—' }} · {{ byChampionPlayers.length }} 名玩家
          </span>
          <span v-else class="muted">选择玩家「加载」或英雄「查询」，结果在下面展示</span>
        </template>
      </div>

      <p v-if="playerMessage" class="muted msg-line">{{ playerMessage }}</p>
      <p v-if="resultsSource === 'champion' && byChampionMessage" class="muted msg-line">{{ byChampionMessage }}</p>

      <!-- 按玩家 -->
      <div v-show="resultsSource === 'player'" class="panel-player">
        <div v-if="best" class="hero-highlight compact">
          <span class="hero-pair">
            <ChampionIcon :champion-id="best.champion_id" :champion-name="best.champion_name" :size="34" />
            <span
              >最强 <strong>{{ best.champion_name }}</strong> {{ formatPercentFixed(best.win_rate, 2) }}</span
            >
          </span>
          <span v-if="worst" class="hero-pair">
            <ChampionIcon :champion-id="worst.champion_id" :champion-name="worst.champion_name" :size="34" />
            <span
              >最弱 <strong>{{ worst.champion_name }}</strong> {{ formatPercentFixed(worst.win_rate, 2) }}</span
            >
          </span>
        </div>
        <div ref="chartEl" class="chart chart-compact"></div>
        <div v-if="heroes.length" class="hero-strip">
          <div v-for="h in heroes" :key="h.champion_id" class="hero-chip">
            <ChampionIcon :champion-id="h.champion_id" :champion-name="h.champion_name" :size="32" />
            <div class="hero-chip-meta">
              <span class="hero-chip-name">{{ h.champion_name }}</span>
              <div class="chip-stat-row muted">
                <div class="chip-seg chip-seg-gw">
                  <span class="chip-games">{{ h.games }}场</span>
                  <span class="chip-num chip-num-wr">{{ formatPercentTwoDecimals(h.win_rate) }}</span>
                </div>
                <div class="chip-seg chip-seg-dmg">
                  <span class="chip-lbl">均伤</span>
                  <span class="chip-num chip-num-dmg">{{
                    h.avg_total_damage != null ? formatStatCompact(h.avg_total_damage) : '—'
                  }}</span>
                </div>
                <div class="chip-seg chip-seg-cspm">
                  <span class="chip-lbl">CSPM</span>
                  <span class="chip-num chip-num-cspm">{{
                    h.avg_cspm != null ? formatStatCompact(h.avg_cspm) : '—'
                  }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
        <p v-if="resultsSource === 'player' && !playerLoading && !heroes.length && !playerMessage" class="muted msg-line">
          暂无达到样本阈值的英雄数据
        </p>
      </div>

      <!-- 按英雄 -->
      <div v-show="resultsSource === 'champion'" class="panel-champion">
        <div class="table-scroll">
          <table v-if="byChampionPlayers.length" class="by-champ-table">
            <thead>
              <tr>
                <th>#</th>
                <th>玩家</th>
                <th class="col-num">场次</th>
                <th class="col-num">胜</th>
                <th class="col-num">胜率</th>
                <th class="col-kda-triple">场均K/D/A</th>
                <th class="col-kda-ratio">KDA</th>
                <th class="col-num">均伤</th>
                <th class="col-num">均金</th>
                <th class="col-num">视野</th>
                <th class="col-num">CSPM</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in byChampionPlayers" :key="r.user_id">
                <td class="col-num">{{ i + 1 }}</td>
                <td>{{ r.label }}</td>
                <td class="col-num">{{ formatStatCompact(r.games) }}</td>
                <td class="col-num">{{ formatStatCompact(r.wins) }}</td>
                <td class="col-num">{{ formatPercentFixed(r.win_rate, 2) }}</td>
                <td class="col-kda-triple">{{ fmtAvgKdaTriple(r) }}</td>
                <td class="col-kda-ratio">{{ fmtAvgKdaRatio(r.avg_kda) }}</td>
                <td class="col-num">{{ formatStatCompact(r.avg_total_damage) }}</td>
                <td class="col-num">{{ formatStatCompact(r.avg_gold) }}</td>
                <td class="col-num">{{ formatStatCompact(r.avg_vision_score) }}</td>
                <td class="col-num">{{ r.avg_cspm != null ? formatStatCompact(r.avg_cspm) : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p
          v-if="resultsSource === 'champion' && !byChampionLoading && !byChampionPlayers.length && !byChampionMessage"
          class="muted msg-line"
        >
          无满足场次的数据
        </p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import * as echarts from 'echarts'
import {
  listUsers,
  userHeroes,
  championsPlayed,
  heroesByChampion,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'
import ChampionIcon from '../components/ChampionIcon.vue'
import { formatStatCompact, formatPercentFixed, formatPercentTwoDecimals } from '../utils/formatStatCompact'

const mode = ref('all')
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const users = ref([])
const selection = ref('')
const best = ref(null)
const worst = ref(null)
const heroes = ref([])
const minG = 3
const chartEl = ref(null)
let chart

const resultsSource = ref(null)
const playerLoading = ref(false)
const playerMessage = ref('')

const playerCaption = computed(() => {
  const v = selection.value
  if (!v) return ''
  if (v.startsWith('riot:')) return v.slice(5)
  if (v.startsWith('id:')) {
    const id = v.slice(3)
    const u = users.value.find((x) => String(x.id) === id)
    return u ? optionLabel(u) : `id ${id}`
  }
  return ''
})

const championsPlayedList = ref([])
const byChampionId = ref('')
const byChampionMinG = ref(1)
const byChampionPlayers = ref([])
const byChampionMeta = ref({ champion_name: '' })
const byChampionMessage = ref('')
const byChampionLoading = ref(false)

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  refreshChampionsPlayed().then(() => {
    if (selection.value) load()
    if (byChampionId.value) loadByChampion()
  })
}

async function refreshChampionsPlayed() {
  try {
    const res = await championsPlayed(statsQuery({ mode: mode.value }))
    if (res.ok) championsPlayedList.value = res.data || []
    else championsPlayedList.value = []
  } catch {
    championsPlayedList.value = []
  }
}

async function loadByChampion() {
  if (!byChampionId.value) return
  resultsSource.value = 'champion'
  byChampionLoading.value = true
  byChampionMessage.value = ''
  try {
    const minGChamp = Math.max(1, Number(byChampionMinG.value) || 1)
    const res = await heroesByChampion(
      Number(byChampionId.value),
      statsQuery({ mode: mode.value, min_games: minGChamp })
    )
    if (!res.ok) {
      byChampionPlayers.value = []
      byChampionMeta.value = {}
      byChampionMessage.value = res.error || '加载失败'
      return
    }
    const d = res.data || {}
    byChampionMeta.value = { champion_name: d.champion_name || '' }
    byChampionPlayers.value = d.players || []
    byChampionMessage.value =
      d.message || (byChampionPlayers.value.length ? '' : '无满足场次条件的玩家')
  } catch (e) {
    byChampionPlayers.value = []
    byChampionMeta.value = {}
    byChampionMessage.value = e?.response?.data?.error || '请求失败'
  } finally {
    byChampionLoading.value = false
  }
}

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

/** 场均 K/D/A：固定一位小数 + 等宽数字，便于纵向对齐 */
function fmtAvgKdaTriple(r) {
  const k = Number(r.avg_kills)
  const d = Number(r.avg_deaths)
  const a = Number(r.avg_assists)
  if (![k, d, a].every(Number.isFinite)) return '—'
  return `${k.toFixed(1)} / ${d.toFixed(1)} / ${a.toFixed(1)}`
}

function fmtAvgKdaRatio(v) {
  const x = Number(v)
  return Number.isFinite(x) ? x.toFixed(2) : '—'
}

async function load() {
  const v = selection.value
  let q
  if (v.startsWith('riot:')) q = { riot_id: v.slice(5) }
  else if (v.startsWith('id:')) q = Number(v.slice(3))
  else return

  resultsSource.value = 'player'
  playerLoading.value = true
  playerMessage.value = ''
  try {
    const res = await userHeroes(q, minG, statsQuery({ mode: mode.value }))
    if (!res.ok) {
      best.value = worst.value = null
      heroes.value = []
      playerMessage.value = res.error || '加载失败'
      return
    }
    const d = res.data || {}
    if (d.message) playerMessage.value = d.message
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
        grid: { left: 48, right: 16, top: 28, bottom: 72 },
        xAxis: {
          type: 'category',
          data: slice.map((h) => h.champion_name),
          axisLabel: { color: '#6e6e73', rotate: 36, fontSize: 11 }
        },
        yAxis: { type: 'value', name: '胜率%', axisLabel: { color: '#6e6e73', fontSize: 11 } },
        series: [{ type: 'bar', data: slice.map((h) => h.win_rate), color: '#81c784' }]
      })
      chart.resize()
    }
  } catch (e) {
    best.value = worst.value = null
    heroes.value = []
    playerMessage.value = e?.response?.data?.error || '请求失败'
  } finally {
    playerLoading.value = false
    await nextTick()
    chart?.resize()
  }
}

function onResize() {
  chart && chart.resize()
}

async function onStatsQueryChanged() {
  await refreshUsers()
  await refreshChampionsPlayed()
  if (selection.value) await load()
  if (byChampionId.value) await loadByChampion()
}

useStatsQueryReload(onStatsQueryChanged)

watch(mode, () => {
  if (selection.value) load()
  refreshChampionsPlayed().then(() => {
    if (byChampionId.value) loadByChampion()
  })
})

watch(resultsSource, async (s) => {
  await nextTick()
  if (s === 'player') chart?.resize()
})

onMounted(() => {
  refreshUsers()
  refreshChampionsPlayed()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart && chart.dispose()
})
</script>

<style scoped>
.heroes-page {
  max-width: 1100px;
}

.heroes-lead {
  margin: 0 0 10px;
  font-size: 0.88rem;
  line-height: 1.45;
}

.heroes-toolbar {
  padding: 10px 14px;
}

.heroes-toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
}

.t-label {
  font-size: 12px;
  color: var(--muted, #6e6e73);
  white-space: nowrap;
}

.t-label.muted-cache {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: normal;
}

.heroes-cache-hint {
  margin-top: -6px;
}

.t-label.t-subtle {
  margin-left: -4px;
  margin-right: -2px;
}

.t-gap {
  width: 1px;
  height: 18px;
  background: var(--border, rgba(0, 0, 0, 0.1));
  margin: 0 4px;
  flex-shrink: 0;
}

.t-select {
  min-width: 0;
  padding: 5px 8px;
  font-size: 13px;
  border-radius: 6px;
}

.t-mode {
  width: 118px;
}

.t-wide {
  flex: 1 1 140px;
  max-width: 220px;
}

.t-num {
  width: 52px;
  padding: 5px 6px;
  font-size: 13px;
  border-radius: 6px;
}

.t-btn {
  padding: 5px 12px;
  font-size: 13px;
  border-radius: 6px;
  flex-shrink: 0;
}

.heroes-results {
  padding: 10px 14px 14px;
}

.results-head {
  min-height: 22px;
  margin-bottom: 8px;
  font-size: 13px;
}

.results-title {
  font-weight: 600;
}

.msg-line {
  margin: 0 0 8px;
  font-size: 12px;
}

.panel-player,
.panel-champion {
  margin-top: 4px;
}

.hero-highlight.compact {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 18px;
  align-items: center;
  margin-bottom: 8px;
  font-size: 13px;
}

.hero-pair {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.chart-compact {
  height: 240px;
  margin-bottom: 10px;
}

.hero-strip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(272px, 1fr));
  gap: 10px 14px;
  align-items: start;
}

.hero-chip {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  column-gap: 8px;
  align-items: start;
  min-width: 0;
}

.hero-chip-meta {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.hero-chip-name {
  font-weight: 500;
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}

/*
 * 第一列须容纳「NNN场」+ 胜率，不能用三等分否则场次会被裁成「2.」。
 * minmax(7.25rem, …) 保证三位数场次 + 「场」完整显示。
 */
.chip-stat-row {
  display: grid;
  grid-template-columns: minmax(7.25rem, 1.35fr) minmax(0, 1fr) minmax(0, 1fr);
  column-gap: 14px;
  row-gap: 6px;
  width: 100%;
  font-size: 11px;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
  font-family: ui-monospace, 'Cascadia Mono', 'Segoe UI Mono', monospace;
}

/* key/value 靠近：勿用 space-between（会把数值甩到格子里侧，和下一列标签挨太近） */
.chip-seg {
  display: flex;
  align-items: baseline;
  justify-content: flex-start;
  flex-wrap: nowrap;
  gap: 4px;
  min-width: 0;
}

/* 场次与胜率之间略宽一点 */
.chip-seg-gw {
  gap: 8px;
}

/* 场次禁止省略：曾被挤成「2.」实为「22场」被截断 */
.chip-games {
  flex: 0 0 auto;
  white-space: nowrap;
}

.chip-lbl {
  flex: 0 0 auto;
  opacity: 0.88;
}

.chip-num {
  flex: 0 0 auto;
  text-align: left;
}

.chip-num-wr {
  min-width: 3.45rem;
}

.table-scroll {
  overflow-x: auto;
  margin-top: 4px;
}

.by-champ-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.by-champ-table th,
.by-champ-table td {
  padding: 6px 8px;
  text-align: left;
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
}

.by-champ-table th {
  color: var(--muted, #6e6e73);
  font-weight: 600;
  white-space: nowrap;
}

.by-champ-table td:nth-child(n + 3),
.by-champ-table th:nth-child(n + 3) {
  text-align: right;
}

.by-champ-table td:nth-child(2),
.by-champ-table th:nth-child(2) {
  text-align: left;
}

.col-kda-triple,
.col-kda-ratio {
  font-variant-numeric: tabular-nums;
  font-family: ui-monospace, 'Cascadia Mono', 'Segoe UI Mono', monospace;
  font-size: 11px;
}

.col-num {
  font-variant-numeric: tabular-nums;
  font-family: ui-monospace, 'Cascadia Mono', 'Segoe UI Mono', monospace;
  font-size: 11px;
}
</style>
