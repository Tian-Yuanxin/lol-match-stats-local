<template>
  <div class="me-page">
    <section class="me-hero">
      <div class="me-hero-map" aria-hidden="true">
        <svg viewBox="0 0 760 360" role="img">
          <path class="lane lane-top" d="M82 86 C190 42 316 56 420 116 C520 174 630 144 690 88" />
          <path class="lane lane-mid" d="M98 290 C232 218 346 172 438 128 C536 82 622 66 696 58" />
          <path class="lane lane-bot" d="M70 292 C190 330 316 314 432 254 C548 194 632 214 706 298" />
          <path class="river" d="M104 180 C200 126 278 150 362 190 C454 234 546 224 674 164" />
          <circle cx="108" cy="94" r="6" />
          <circle cx="438" cy="128" r="7" />
          <circle cx="706" cy="298" r="6" />
        </svg>
      </div>

      <div class="me-identity">
        <div class="me-avatar">
          <ChampionIcon
            v-if="signatureChampion"
            :champion-id="signatureChampion.champion_id"
            :champion-name="signatureChampion.champion_name"
            :size="72"
            :round="false"
          />
          <span v-else>{{ avatarLetters }}</span>
        </div>
        <div>
          <p class="me-kicker">Player Home</p>
          <h1>{{ displayName }}</h1>
          <p class="muted">{{ playerLine }}</p>
        </div>
      </div>

      <div class="me-hero-verdict">
        <span :class="['verdict-dot', verdictTone]"></span>
        <div>
          <strong>{{ verdictTitle }}</strong>
          <p>{{ verdictLine }}</p>
        </div>
      </div>

      <div class="me-controls">
        <label>
          <span>玩法口径</span>
          <select v-model="mode" :disabled="loading" @change="load">
            <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
          </select>
        </label>
        <label class="me-cache-switch">
          <input v-model="includeCacheStats" type="checkbox" :disabled="loading" @change="onCacheToggle" />
          <span>计入会话缓存局</span>
        </label>
        <button type="button" :disabled="loading" @click="load">{{ loading ? '加载中' : '刷新' }}</button>
      </div>
    </section>

    <div v-if="err" class="card me-error">
      {{ err }}
    </div>

    <template v-else>
      <section class="me-metric-strip card">
        <article v-for="metric in summaryMetrics" :key="metric.label" class="me-metric">
          <span>{{ metric.label }}</span>
          <strong>{{ metric.value }}</strong>
          <small>{{ metric.meta }}</small>
        </article>
      </section>

      <section class="card activity-panel">
        <div class="panel-head">
          <div>
            <p class="me-kicker">Match Activity</p>
            <h2>对局活动</h2>
          </div>
          <div class="activity-tabs" role="group" aria-label="活动视图">
            <button
              v-for="option in activityOptions"
              :key="option.value"
              type="button"
              :class="{ active: activityMode === option.value }"
              @click="activityMode = option.value"
            >
              {{ option.label }}
            </button>
          </div>
        </div>

        <div ref="activityScrollEl" class="activity-scroll" :style="{ '--activity-weeks': activity.weeks }">
          <div class="activity-track">
            <div class="activity-grid" aria-label="全部历史每日对局数量">
              <span
                v-for="cell in activity.cells"
                :key="cell.key"
                class="activity-cell"
                :class="cellClass(cell)"
                :style="{ gridColumn: cell.week + 1, gridRow: cell.day + 1 }"
                :title="cell.title"
              ></span>
            </div>
            <div class="activity-months">
              <span
                v-for="month in activity.months"
                :key="month.key"
                :style="{ gridColumn: month.week + 1 }"
              >
                {{ month.label }}
              </span>
            </div>
          </div>
        </div>

        <div class="activity-footer">
          <span>{{ activitySummary }}</span>
          <div class="activity-legend" aria-label="强度图例">
            <span>少</span>
            <i v-for="n in 5" :key="n" :class="`lv-${n - 1}`"></i>
            <span>多</span>
          </div>
        </div>
      </section>

      <section class="me-grid">
        <article class="card me-panel">
          <div class="panel-head">
            <div>
              <p class="me-kicker">Recent Form</p>
              <h2>最近状态</h2>
            </div>
            <span class="muted">最近 {{ recentMatches.length }} 局</span>
          </div>
          <div class="form-line" aria-label="最近胜负">
            <span
              v-for="match in recentMatches"
              :key="match.battle.game_id"
              :class="{ win: isWin(match), loss: !isWin(match) }"
              :title="matchTitle(match)"
            >
              {{ isWin(match) ? 'W' : 'L' }}
            </span>
          </div>
          <dl class="me-detail-list">
            <div>
              <dt>近期胜率</dt>
              <dd>{{ recentWinRate }}</dd>
            </div>
            <div>
              <dt>平均伤害</dt>
              <dd>{{ formatCompact(recentAvgDamage) }}</dd>
            </div>
            <div>
              <dt>平均参团</dt>
              <dd>{{ formatPct(recentAvgKp) }}</dd>
            </div>
          </dl>
          <div class="recent-heroes">
            <div class="recent-heroes-head">
              <strong>最近 7 天常用英雄</strong>
              <span>{{ recent7HeroHint }}</span>
            </div>
            <div v-if="recent7Heroes.length" class="recent-hero-row">
              <div v-for="hero in recent7Heroes" :key="hero.champion_id" class="recent-hero-chip">
                <ChampionIcon :champion-id="hero.champion_id" :champion-name="hero.champion_name" :size="30" />
                <span>{{ hero.champion_name || `英雄 ${hero.champion_id}` }}</span>
                <em>{{ hero.games }} 场</em>
              </div>
            </div>
            <p v-else class="muted empty-text">最近 7 天没有可统计英雄。</p>
          </div>
        </article>

        <article class="card me-panel">
          <div class="panel-head">
            <div>
              <p class="me-kicker">Champion Pool</p>
              <h2>常用英雄</h2>
            </div>
            <span class="muted">按场次排序</span>
          </div>
          <ol v-if="topHeroes.length" class="hero-list">
            <li v-for="hero in topHeroes" :key="hero.champion_id">
              <ChampionIcon :champion-id="hero.champion_id" :champion-name="hero.champion_name" :size="34" />
              <div>
                <strong>{{ hero.champion_name || `英雄 ${hero.champion_id}` }}</strong>
                <span>{{ hero.games }} 场 · {{ formatPct(hero.win_rate) }}</span>
              </div>
              <em>{{ formatCompact(hero.avg_total_damage) }}</em>
            </li>
          </ol>
          <p v-else class="muted empty-text">暂无英雄样本。</p>
        </article>

        <article class="card me-panel highlight-panel">
          <div class="panel-head">
            <div>
              <p class="me-kicker">Highlights</p>
              <h2>个人洞察</h2>
            </div>
          </div>
          <dl class="highlight-list">
            <div v-for="item in highlights" :key="item.label">
              <dt>{{ item.label }}</dt>
              <dd>{{ item.value }}</dd>
              <small>{{ item.meta }}</small>
            </div>
          </dl>
        </article>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  getCurrentActor,
  getCurrentActorUserId,
  listUsers,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  userActivity,
  userHeroes,
  userRecentMatches,
  userStats,
  userTrends
} from '../api/http'
import ChampionIcon from '../components/ChampionIcon.vue'
import { gameModeLabel } from '../utils/gameMode'
import { formatStatCompact } from '../utils/formatStatCompact'

const DAY_MS = 24 * 60 * 60 * 1000

const activityOptions = [
  { value: 'daily', label: '每日' },
  { value: 'weekly', label: '每周' },
  { value: 'total', label: '累计' }
]

const activityScrollEl = ref(null)
const mode = ref('all')
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const loading = ref(false)
const err = ref('')
const currentUserId = ref(getCurrentActorUserId())
const currentUser = ref(null)
const users = ref([])
const stats = ref({})
const trends = ref({})
const heroes = ref([])
const activityData = ref({})
const playerMatches = ref([])
const activityMode = ref('daily')

const displayName = computed(() => currentUser.value?.person_name || currentUser.value?.display_name || getCurrentActor() || '未选择玩家')

const avatarLetters = computed(() => {
  const s = String(displayName.value || '').trim()
  return s ? s.slice(0, 2).toUpperCase() : 'LOL'
})

const playerLine = computed(() => {
  const accounts = boundAccounts.value
  if (!accounts.length) return `未绑定游戏名 · ${modeLabel.value}`
  const visible = accounts.slice(0, 3).map(accountLabel)
  const more = accounts.length > visible.length ? ` 等 ${accounts.length} 个账号` : ''
  return `${visible.join(' / ')}${more} · 合并统计 · ${modeLabel.value}`
})

const boundAccounts = computed(() => {
  const u = currentUser.value
  if (!u) return []
  const personId = Number(u.person_id || 0)
  const personName = String(u.person_name || u.display_name || '').trim()
  const rows = users.value.filter((row) => {
    if (personId && Number(row.person_id || 0) === personId) return true
    return personName && String(row.person_name || row.display_name || '').trim() === personName
  })
  return rows.length ? rows : [u]
})

const modeLabel = computed(() => {
  return stats.value.mode_label || MODE_OPTIONS.find((m) => m.value === mode.value)?.label || mode.value
})

const signatureChampion = computed(() => topHeroes.value[0] || null)

const verdictTone = computed(() => {
  const wr = Number(stats.value.win_rate)
  if (!Number.isFinite(wr) || Number(stats.value.games) <= 0) return 'idle'
  if (wr >= 55) return 'good'
  if (wr < 48) return 'bad'
  return 'even'
})

const verdictTitle = computed(() => {
  const games = Number(stats.value.games) || 0
  const wr = Number(stats.value.win_rate)
  if (!games) return '等待更多样本'
  if (wr >= 55) return '最近手感在线'
  if (wr >= 51) return '状态稳定'
  if (wr >= 48) return '局势五五开'
  return '需要稳住节奏'
})

const verdictLine = computed(() => {
  const games = Number(stats.value.games) || 0
  if (!games) return '同步或选择当前玩家后，这里会展示个人战况。'
  return `${games} 场样本 · 胜率 ${formatPct(stats.value.win_rate)} · 平均 KDA ${fmt(stats.value.avg_kda)}`
})

const summaryMetrics = computed(() => [
  {
    label: '累计对局',
    value: fmtInt(stats.value.games),
    meta: `${fmtInt(stats.value.wins)} 胜 / ${fmtInt(stats.value.losses)} 负`
  },
  {
    label: '胜率',
    value: formatPct(stats.value.win_rate),
    meta: `MVP 率 ${formatPct(stats.value.mvp_rate)}`
  },
  {
    label: '7日场次',
    value: fmtInt(recent7.value.games),
    meta: `${fmtInt(recent7.value.active_days)} 个活跃日`
  },
  {
    label: '当前连胜/败',
    value: formatStreak(trends.value.current_streak),
    meta: `最长连胜 ${fmtInt(trends.value.best_win_streak)}`
  },
  {
    label: '7日常用英雄',
    value: topRecentHero.value ? topRecentHero.value.champion_name || `英雄 ${topRecentHero.value.champion_id}` : '暂无',
    meta: topRecentHero.value ? `${fmtInt(topRecentHero.value.games)} 场` : '最近 7 天'
  }
])

const topHeroes = computed(() => {
  return [...heroes.value]
    .sort((a, b) => Number(b.games || 0) - Number(a.games || 0))
    .slice(0, 5)
})

const recentMatches = computed(() => playerMatches.value.slice(0, 10))

const recentWinRate = computed(() => {
  const rows = recentMatches.value
  if (!rows.length) return '—'
  const wins = rows.filter(isWin).length
  return formatPct((wins / rows.length) * 100)
})

const recentAvgDamage = computed(() => average(recentMatches.value.map((row) => row.focus_participant?.total_damage)))

const recentAvgKp = computed(() => average(recentMatches.value.map((row) => Number(row.focus_participant?.kill_participation) * 100)))

const recent7 = computed(() => activityData.value.recent_7_days || {})

const recent7Heroes = computed(() => {
  return Array.isArray(recent7.value.heroes) ? recent7.value.heroes : []
})

const topRecentHero = computed(() => recent7Heroes.value[0] || null)

const recent7HeroHint = computed(() => {
  if (!recent7.value.from_date || !recent7.value.to_date) return '按最新对局往前 7 天'
  return `${formatDateKey(recent7.value.from_date)} - ${formatDateKey(recent7.value.to_date)}`
})

const dailyBuckets = computed(() => {
  const map = new Map()
  const rows = Array.isArray(activityData.value.days) ? activityData.value.days : []
  for (const row of rows) {
    if (!row?.date) continue
    map.set(row.date, {
      games: Number(row.games) || 0,
      wins: Number(row.wins) || 0,
      losses: Number(row.losses) || 0,
      kills: Number(row.kills) || 0,
      deaths: Number(row.deaths) || 0,
      assists: Number(row.assists) || 0,
      damage: Number(row.total_damage) || 0
    })
  }
  return map
})

const activity = computed(() => {
  const firstDate = activityData.value.first_date
  const lastDate = activityData.value.last_date
  const fallbackEnd = startOfDay(Date.now())
  const rangeStart = firstDate ? dateKeyToMs(firstDate) : fallbackEnd - 27 * DAY_MS
  const rangeEnd = lastDate ? dateKeyToMs(lastDate) : fallbackEnd
  const gridStart = rangeStart - new Date(rangeStart).getDay() * DAY_MS
  const totalCells = Math.ceil((rangeEnd - gridStart) / DAY_MS) + 1
  const weeks = Math.ceil(totalCells / 7)
  const weekTotals = new Map()
  const rawCells = []

  for (let i = 0; i < weeks * 7; i += 1) {
    const ms = gridStart + i * DAY_MS
    const key = dateKey(ms)
    const week = Math.floor(i / 7)
    const day = new Date(ms).getDay()
    const inRange = ms >= rangeStart && ms <= rangeEnd
    const bucket = dailyBuckets.value.get(key) || { games: 0, wins: 0, kills: 0, deaths: 0, assists: 0, damage: 0 }
    if (inRange) weekTotals.set(week, (weekTotals.get(week) || 0) + bucket.games)
    rawCells.push({ key, ms, week, day, inRange, ...bucket })
  }

  let cumulative = 0
  const values = rawCells.map((cell) => {
    if (cell.inRange) cumulative += cell.games
    if (activityMode.value === 'weekly') return cell.inRange ? (weekTotals.get(cell.week) || 0) : 0
    if (activityMode.value === 'total') return cell.inRange ? cumulative : 0
    return cell.inRange ? cell.games : 0
  })
  const maxValue = Math.max(1, ...values)

  const cells = rawCells.map((cell, index) => {
    const value = values[index]
    return {
      ...cell,
      value,
      level: activityLevel(value, maxValue),
      title: activityTitle(cell, value)
    }
  })

  return { cells, months: monthLabels(rangeStart, rangeEnd, gridStart), weeks }
})

const activeDays = computed(() => {
  return Array.from(dailyBuckets.value.values()).filter((bucket) => bucket.games > 0).length
})

const bestActivityDay = computed(() => {
  let best = null
  dailyBuckets.value.forEach((bucket, key) => {
    if (!best || bucket.games > best.games) best = { key, ...bucket }
  })
  return best
})

const activitySummary = computed(() => {
  const best = bestActivityDay.value
  if (!best) return '暂无个人对局活动。'
  const totalGames = Array.from(dailyBuckets.value.values()).reduce((sum, bucket) => sum + bucket.games, 0)
  return `全量 ${activeDays.value} 个活跃日 · ${totalGames} 把；最活跃：${formatDateKey(best.key)} 打了 ${best.games} 把。`
})

const bestKdaMatch = computed(() => {
  let best = null
  for (const row of playerMatches.value) {
    const ratio = kdaRatio(row.focus_participant)
    if (!best || ratio > best.ratio) best = { row, ratio }
  }
  return best
})

const bestDamageMatch = computed(() => {
  let best = null
  for (const row of playerMatches.value) {
    const damage = Number(row.focus_participant?.total_damage) || 0
    if (!best || damage > best.damage) best = { row, damage }
  }
  return best
})

const highlights = computed(() => {
  const bestHero = topHeroes.value[0]
  const bestDay = bestActivityDay.value
  return [
    {
      label: '高光英雄',
      value: bestHero ? bestHero.champion_name || `英雄 ${bestHero.champion_id}` : '暂无',
      meta: bestHero ? `${bestHero.games} 场 · ${formatPct(bestHero.win_rate)} 胜率` : '继续同步更多战绩'
    },
    {
      label: '最多对局日',
      value: bestDay ? `${bestDay.games} 把` : '暂无',
      meta: bestDay ? formatDateKey(bestDay.key) : '最近一年未发现活动'
    },
    {
      label: '单局最高伤害',
      value: bestDamageMatch.value ? formatCompact(bestDamageMatch.value.damage) : '暂无',
      meta: bestDamageMatch.value ? matchBrief(bestDamageMatch.value.row) : '等待更多战绩'
    },
    {
      label: '最佳 KDA',
      value: bestKdaMatch.value ? `${bestKdaMatch.value.ratio.toFixed(2)}` : '暂无',
      meta: bestKdaMatch.value ? matchBrief(bestKdaMatch.value.row) : '等待更多战绩'
    }
  ]
})

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  load()
}

async function load() {
  const userId = getCurrentActorUserId()
  currentUserId.value = userId
  err.value = ''
  if (!userId) {
    err.value = '请先在顶部选择一个已添加玩家。'
    return
  }
  loading.value = true
  try {
    const query = personalStatsQuery({ mode: mode.value })
    const [usersRes, statsRes, trendsRes, heroesRes, activityRes, battlesRes] = await Promise.all([
      listUsers(),
      userStats(userId, query),
      userTrends(userId, { ...query, window: 20 }),
      userHeroes(userId, 1, query),
      userActivity(userId, { ...query, recent_days: 7 }),
      userRecentMatches(userId, 40, query)
    ])

    users.value = usersRes.ok ? usersRes.data || [] : []
    currentUser.value = users.value.find((u) => Number(u.id) === Number(userId)) || null

    if (!statsRes.ok) throw new Error(statsRes.error || '个人统计加载失败')
    stats.value = statsRes.data || {}
    trends.value = trendsRes.ok ? trendsRes.data || {} : {}
    heroes.value = heroesRes.ok ? heroesRes.data?.heroes || [] : []
    activityData.value = activityRes.ok ? activityRes.data || {} : {}

    const rows = battlesRes.ok ? battlesRes.data?.items || [] : []
    playerMatches.value = rows.sort((a, b) => Number(b.battle?.game_creation || 0) - Number(a.battle?.game_creation || 0))
  } catch (e) {
    err.value = String(e.message || e)
  } finally {
    loading.value = false
    await scrollActivityToLatest()
  }
}

function personalStatsQuery(extra = {}) {
  const query = { ...extra }
  if (includeCacheStats.value) query.include_ephemeral = true
  return query
}

function accountLabel(user) {
  if (!user?.game_name) return '未绑定游戏名'
  return user.tag_line ? `${user.game_name}#${user.tag_line}` : user.game_name
}

function handleActorChanged() {
  if (getCurrentActorUserId() === currentUserId.value) return
  load()
}

function cellClass(cell) {
  return {
    empty: !cell.inRange,
    active: cell.value > 0,
    [`lv-${cell.level}`]: true
  }
}

function activityLevel(value, maxValue) {
  if (!value) return 0
  const pct = value / Math.max(maxValue, 1)
  if (pct >= 0.82) return 4
  if (pct >= 0.55) return 3
  if (pct >= 0.28) return 2
  return 1
}

function activityTitle(cell, value) {
  if (!cell.inRange) return ''
  const label = new Date(cell.ms).toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' })
  if (activityMode.value === 'weekly') return `${label} 所在周：${value} 把`
  if (activityMode.value === 'total') return `${label} 累计：${value} 把`
  return `${label}：${cell.games} 把，胜 ${cell.wins} 把`
}

function monthLabels(rangeStart, rangeEnd, gridStart) {
  const labels = []
  const cursor = new Date(rangeStart)
  cursor.setDate(1)
  if (cursor.getTime() < rangeStart) cursor.setMonth(cursor.getMonth() + 1)
  let first = true
  while (cursor.getTime() <= rangeEnd) {
    const ms = startOfDay(cursor.getTime())
    const month = cursor.getMonth() + 1
    labels.push({
      key: `${cursor.getFullYear()}-${cursor.getMonth()}`,
      label: first || month === 1 ? `${cursor.getFullYear()}年${month}月` : `${month}月`,
      week: Math.floor((ms - gridStart) / DAY_MS / 7)
    })
    first = false
    cursor.setMonth(cursor.getMonth() + 1)
  }
  return labels
}

function startOfDay(ms) {
  const d = new Date(ms)
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
}

function dateKey(ms) {
  const d = new Date(ms)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function dateKeyToMs(key) {
  const t = new Date(`${key}T00:00:00`).getTime()
  return Number.isFinite(t) ? t : startOfDay(Date.now())
}

function pad(n) {
  return String(n).padStart(2, '0')
}

function formatDateKey(key) {
  const d = new Date(`${key}T00:00:00`)
  return d.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' })
}

function isWin(row) {
  return Number(row?.focus_participant?.win) === 1
}

function matchTitle(row) {
  const focus = row?.focus_participant || {}
  return `${isWin(row) ? '胜利' : '失败'} · ${focus.kills || 0}/${focus.deaths || 0}/${focus.assists || 0} · ${matchBrief(row)}`
}

function matchBrief(row) {
  const battle = row?.battle || {}
  const focus = row?.focus_participant || {}
  const champ = focus.champion_name || '未知英雄'
  return `${champ} · ${gameModeLabel(battle.game_mode)}`
}

function kdaRatio(focus) {
  if (!focus) return 0
  const k = Number(focus.kills) || 0
  const d = Math.max(Number(focus.deaths) || 0, 0.01)
  const a = Number(focus.assists) || 0
  return (k + a) / d
}

function average(values) {
  const nums = values.map(Number).filter(Number.isFinite)
  if (!nums.length) return null
  return nums.reduce((sum, n) => sum + n, 0) / nums.length
}

function fmt(v) {
  const n = Number(v)
  return Number.isFinite(n) ? n.toFixed(2).replace(/\.?0+$/, '') : '—'
}

function fmtInt(v) {
  const n = Number(v)
  return Number.isFinite(n) ? Math.round(n).toLocaleString('zh-CN') : '—'
}

function formatCompact(v) {
  return formatStatCompact(v)
}

function formatPct(v) {
  const n = Number(v)
  return Number.isFinite(n) ? `${n.toFixed(1).replace(/\.0$/, '')}%` : '—'
}

function formatStreak(v) {
  const n = Number(v)
  if (!Number.isFinite(n) || n === 0) return '—'
  return n > 0 ? `${n} 连胜` : `${Math.abs(n)} 连败`
}

async function scrollActivityToLatest() {
  await nextTick()
  const el = activityScrollEl.value
  if (!el) return
  el.scrollLeft = el.scrollWidth
}

watch(activityMode, () => {
  scrollActivityToLatest()
})

onMounted(() => {
  load()
  window.addEventListener('lol-stats-actor-changed', handleActorChanged)
})

onBeforeUnmount(() => {
  window.removeEventListener('lol-stats-actor-changed', handleActorChanged)
})
</script>

<style scoped>
.me-page {
  display: grid;
  gap: 18px;
}

.me-hero {
  position: relative;
  overflow: hidden;
  min-height: 250px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 0.62fr);
  grid-template-areas:
    'identity verdict'
    'controls verdict';
  gap: 22px;
  align-items: end;
  padding: 28px;
  border: 1px solid var(--glass-border);
  border-radius: 8px;
  background:
    radial-gradient(84% 160% at 12% 0%, rgba(255, 255, 255, 0.95), rgba(255, 255, 255, 0.18) 48%, rgba(255, 255, 255, 0) 72%),
    linear-gradient(145deg, rgba(255, 255, 255, 0.78), rgba(239, 248, 252, 0.5) 54%, rgba(214, 233, 244, 0.72)),
    linear-gradient(34deg, rgba(63, 127, 168, 0.2), rgba(255, 255, 255, 0) 46%, rgba(166, 132, 55, 0.16));
  box-shadow:
    28px 42px 132px -48px rgba(38, 48, 64, 0.26),
    -14px 24px 82px -58px rgba(63, 127, 168, 0.18),
    0 0 0 1px rgba(31, 47, 69, 0.14),
    var(--glass-highlight);
  backdrop-filter: blur(54px) saturate(1.95) contrast(1.06) brightness(1.04);
  -webkit-backdrop-filter: blur(54px) saturate(1.95) contrast(1.06) brightness(1.04);
}

.me-hero::before,
.me-hero::after {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
}

.me-hero::before {
  background:
    linear-gradient(118deg, rgba(255, 255, 255, 0.96), rgba(255, 255, 255, 0.1) 24%, rgba(255, 255, 255, 0) 36%),
    linear-gradient(292deg, rgba(255, 255, 255, 0) 42%, rgba(255, 255, 255, 0.62) 50%, rgba(255, 255, 255, 0) 59%),
    repeating-linear-gradient(116deg, rgba(255, 255, 255, 0) 0 32px, rgba(255, 255, 255, 0.3) 33px, rgba(255, 255, 255, 0) 37px);
  opacity: 0.86;
  mix-blend-mode: screen;
  animation: meGlassSweep 15s ease-in-out infinite alternate;
}

.me-hero::after {
  inset: 1px;
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.52),
    inset 0 24px 42px rgba(255, 255, 255, 0.28),
    inset 0 -22px 34px rgba(63, 127, 168, 0.09);
}

.me-hero > * {
  position: relative;
  z-index: 1;
}

.me-hero-map {
  position: absolute;
  inset: 8px 14px;
  z-index: 0;
  opacity: 0.56;
}

.me-hero-map svg {
  width: 100%;
  height: 100%;
  overflow: visible;
  filter: drop-shadow(0 20px 48px rgba(38, 48, 64, 0.1));
}

.me-hero-map .lane,
.me-hero-map .river {
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.me-hero-map .lane {
  stroke: rgba(63, 127, 168, 0.24);
  stroke-width: 5;
  stroke-dasharray: 10 16;
  animation: mePathMove 16s linear infinite;
}

.me-hero-map .lane-mid {
  stroke: rgba(36, 91, 134, 0.32);
  stroke-width: 6;
}

.me-hero-map .lane-bot {
  stroke: rgba(166, 132, 55, 0.26);
}

.me-hero-map .river {
  stroke: rgba(63, 127, 168, 0.12);
  stroke-width: 24;
}

.me-hero-map circle {
  fill: rgba(255, 255, 255, 0.8);
  stroke: rgba(63, 127, 168, 0.34);
  stroke-width: 2;
  animation: meNodePulse 4.6s ease-in-out infinite;
  transform-box: fill-box;
  transform-origin: center;
}

.me-identity {
  grid-area: identity;
  display: flex;
  align-items: center;
  gap: 18px;
}

.me-avatar {
  width: 82px;
  height: 82px;
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.9);
  border-radius: 18px;
  background:
    linear-gradient(150deg, rgba(255, 255, 255, 0.88), rgba(230, 244, 250, 0.5)),
    rgba(255, 255, 255, 0.5);
  color: var(--button-ink);
  font-size: 26px;
  font-weight: 800;
  box-shadow:
    0 20px 48px rgba(38, 48, 64, 0.16),
    inset 0 1px 0 rgba(255, 255, 255, 0.94);
}

.me-kicker {
  margin: 0 0 6px;
  color: var(--button-ink, #245b86);
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.me-hero h1 {
  margin: 0 0 8px;
  font-size: clamp(36px, 5vw, 64px);
  line-height: 0.96;
  font-weight: 780;
}

.me-hero-verdict {
  grid-area: verdict;
  align-self: stretch;
  display: flex;
  align-items: flex-end;
  gap: 12px;
  padding: 18px;
  border: 1px solid rgba(255, 255, 255, 0.78);
  border-radius: 8px;
  background:
    linear-gradient(150deg, rgba(255, 255, 255, 0.62), rgba(255, 255, 255, 0.22)),
    rgba(255, 255, 255, 0.28);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.84),
    0 18px 42px rgba(38, 48, 64, 0.11);
}

.me-hero-verdict strong {
  display: block;
  margin-bottom: 6px;
  font-size: 24px;
}

.me-hero-verdict p {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}

.verdict-dot {
  width: 12px;
  height: 12px;
  flex: 0 0 auto;
  border-radius: 50%;
  margin-bottom: 10px;
  background: rgba(106, 113, 122, 0.4);
  box-shadow: 0 0 0 5px rgba(106, 113, 122, 0.08);
}

.verdict-dot.good {
  background: #248a3d;
  box-shadow: 0 0 0 5px rgba(36, 138, 61, 0.12);
}

.verdict-dot.even {
  background: var(--accent-gold);
  box-shadow: 0 0 0 5px rgba(166, 132, 55, 0.13);
}

.verdict-dot.bad {
  background: var(--danger);
  box-shadow: 0 0 0 5px rgba(215, 0, 21, 0.1);
}

.me-controls {
  grid-area: controls;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.me-controls label {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}

.me-cache-switch {
  min-height: 38px;
  padding: 0 10px;
  border: 1px solid rgba(52, 67, 86, 0.12);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.44);
}

.me-error {
  color: var(--danger);
}

.me-metric-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 0;
  padding: 0;
}

.me-metric {
  min-height: 92px;
  display: grid;
  align-content: center;
  gap: 4px;
  padding: 18px;
  text-align: center;
  border-right: 1px solid rgba(52, 67, 86, 0.1);
}

.me-metric:last-child {
  border-right: 0;
}

.me-metric span,
.me-metric small {
  color: var(--muted);
  font-size: 13px;
}

.me-metric strong {
  color: var(--text);
  font-size: clamp(21px, 2.4vw, 30px);
  line-height: 1.05;
  font-weight: 760;
}

.activity-panel,
.me-panel {
  margin: 0;
}

.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}

.panel-head h2 {
  margin: 0;
  color: var(--text);
  font-size: 20px;
  font-weight: 730;
}

.activity-tabs {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  border: 1px solid rgba(52, 67, 86, 0.1);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.45);
}

.activity-tabs button {
  min-height: 30px;
  padding: 4px 12px;
  border: 0;
  background: transparent;
  color: var(--muted);
  box-shadow: none;
  font-size: 13px;
}

.activity-tabs button.active {
  background: var(--button-glass);
  color: var(--button-ink);
  box-shadow:
    0 8px 18px rgba(38, 48, 64, 0.1),
    inset 0 1px 0 rgba(255, 255, 255, 0.82);
}

.activity-scroll {
  overflow-x: auto;
  padding-bottom: 4px;
}

.activity-track {
  width: max-content;
  min-width: max-content;
  margin-inline: auto;
  padding-inline: 2px;
}

.activity-grid {
  display: grid;
  grid-template-columns: repeat(var(--activity-weeks), 14px);
  grid-template-rows: repeat(7, 14px);
  grid-auto-flow: column;
  gap: 5px;
  min-width: max-content;
}

.activity-cell {
  width: 14px;
  height: 14px;
  border-radius: 4px;
  background: rgba(52, 67, 86, 0.065);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.68),
    0 1px 0 rgba(255, 255, 255, 0.36);
}

.activity-cell.empty {
  opacity: 0.35;
}

.activity-cell.lv-1 {
  background: rgba(74, 151, 216, 0.24);
}

.activity-cell.lv-2 {
  background: rgba(74, 151, 216, 0.42);
}

.activity-cell.lv-3 {
  background: rgba(50, 121, 177, 0.64);
}

.activity-cell.lv-4 {
  background: rgba(29, 91, 134, 0.86);
}

.activity-months {
  display: grid;
  grid-template-columns: repeat(var(--activity-weeks), 14px);
  gap: 5px;
  min-width: max-content;
  margin-top: 10px;
  color: var(--muted);
  font-size: 12px;
}

.activity-months span {
  white-space: nowrap;
}

.activity-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
  color: var(--muted);
  font-size: 13px;
}

.activity-legend {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.activity-legend i {
  width: 12px;
  height: 12px;
  border-radius: 4px;
  background: rgba(52, 67, 86, 0.065);
}

.activity-legend .lv-1 {
  background: rgba(74, 151, 216, 0.24);
}

.activity-legend .lv-2 {
  background: rgba(74, 151, 216, 0.42);
}

.activity-legend .lv-3 {
  background: rgba(50, 121, 177, 0.64);
}

.activity-legend .lv-4 {
  background: rgba(29, 91, 134, 0.86);
}

.me-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  overflow-x: clip;
}

.form-line {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 16px;
}

.form-line span {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  color: #fff;
  font-size: 12px;
  font-weight: 800;
}

.form-line .win {
  background: linear-gradient(145deg, #3b82f6, #70b8ff);
}

.form-line .loss {
  background: linear-gradient(145deg, #d70015, #ff7a88);
}

.me-detail-list {
  display: grid;
  gap: 10px;
  margin: 0;
}

.me-detail-list div {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr);
  gap: 12px;
  padding: 9px 0;
  border-bottom: 1px solid rgba(52, 67, 86, 0.1);
}

.me-detail-list div:last-child {
  border-bottom: 0;
}

.me-detail-list dt {
  color: var(--muted);
  font-size: 13px;
}

.me-detail-list dd {
  margin: 0;
  color: var(--text);
  font-weight: 700;
}

.recent-heroes {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid rgba(52, 67, 86, 0.1);
}

.recent-heroes-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.recent-heroes-head strong {
  color: var(--text);
  font-size: 14px;
}

.recent-heroes-head span {
  color: var(--muted);
  font-size: 12px;
}

.recent-hero-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.recent-hero-chip {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 42px;
  max-width: 100%;
  padding: 6px 9px 6px 6px;
  border: 1px solid rgba(52, 67, 86, 0.1);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.42);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.7);
}

.recent-hero-chip span {
  max-width: 86px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 700;
}

.recent-hero-chip em {
  color: var(--button-ink);
  font-size: 12px;
  font-style: normal;
  font-weight: 800;
}

.hero-list {
  list-style: none;
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
}

.hero-list li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  min-height: 46px;
  padding: 7px 9px;
  border: 1px solid rgba(52, 67, 86, 0.1);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.38);
}

.hero-list strong,
.hero-list span {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hero-list span {
  color: var(--muted);
  font-size: 12px;
}

.hero-list em {
  color: var(--button-ink);
  font-size: 13px;
  font-style: normal;
  font-weight: 800;
}

.highlight-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}

.highlight-list div {
  min-height: 102px;
  display: grid;
  align-content: center;
  gap: 5px;
  padding: 13px;
  border: 1px solid rgba(52, 67, 86, 0.1);
  border-radius: 8px;
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.58), rgba(255, 255, 255, 0.25)),
    rgba(255, 255, 255, 0.32);
}

.highlight-list dt {
  color: var(--muted);
  font-size: 12px;
}

.highlight-list dd {
  margin: 0;
  color: var(--text);
  font-size: 22px;
  font-weight: 780;
}

.highlight-list small {
  color: var(--muted);
  line-height: 1.35;
}

.empty-text {
  margin: 0;
}

.highlight-panel {
  grid-column: 1 / -1;
}

@keyframes meGlassSweep {
  from {
    background-position: 0% 0%;
  }
  to {
    background-position: 100% 58%;
  }
}

@keyframes mePathMove {
  from {
    stroke-dashoffset: 0;
  }
  to {
    stroke-dashoffset: -104;
  }
}

@keyframes meNodePulse {
  0%,
  100% {
    opacity: 0.58;
    transform: scale(1);
  }
  50% {
    opacity: 1;
    transform: scale(1.22);
  }
}

@media (max-width: 1060px) {
  .me-hero {
    grid-template-columns: 1fr;
    grid-template-areas:
      'identity'
      'verdict'
      'controls';
  }

  .me-metric-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .me-metric:nth-child(2n) {
    border-right: 0;
  }

  .me-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 720px) {
  .me-hero {
    min-height: auto;
    padding: 20px;
  }

  .me-identity {
    align-items: flex-start;
  }

  .me-avatar {
    width: 64px;
    height: 64px;
    border-radius: 14px;
  }

  .me-metric-strip {
    grid-template-columns: 1fr;
  }

  .me-metric,
  .me-metric:nth-child(2n) {
    border-right: 0;
    border-bottom: 1px solid rgba(52, 67, 86, 0.1);
  }

  .me-metric:last-child {
    border-bottom: 0;
  }

  .panel-head,
  .activity-footer {
    flex-direction: column;
    align-items: flex-start;
  }

  .highlight-list {
    grid-template-columns: 1fr;
  }

  .me-detail-list div {
    grid-template-columns: 1fr;
    gap: 4px;
  }
}
</style>
