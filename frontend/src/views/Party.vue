<template>
  <div>
    <h1>开黑组合分析</h1>
    <p class="muted">基于已入库对局中「同队绑定玩家」整队 roster；≥{{ minG }} 场组合标注最优/最差。娱乐图语义可能与峡谷不同。</p>
    <div class="card grid">
      <label>玩法筛选</label>
      <select v-model="mode" @change="load">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label>最少场次过滤（最优最差）</label>
      <input v-model.number="minG" type="number" min="1" @change="load" />
      <label class="muted" style="display: flex; align-items: center; gap: 8px">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局（含下方双排）
      </label>
      <button @click="load">刷新</button>
    </div>
    <div class="card">
      <h2>双排同队胜率</h2>
      <p class="muted">
        从下拉框选择两名已绑定玩家（显示为游戏内 Riot ID 或备注）；默认仅统计召唤师峡谷。可在下方输入关键字筛选列表。
      </p>
      <div class="grid duo-grid">
        <label class="full-row">搜索 / 筛选名单</label>
        <input
          v-model="duoSearch"
          class="full-row"
          type="text"
          placeholder="输入游戏名、#标签或备注名以缩小下拉选项…"
          autocomplete="off"
        />
        <label>玩家 A</label>
        <select v-model.number="duoSelA">
          <option :value="0" disabled>请选择</option>
          <option v-for="u in filteredUsers" :key="'a-' + u.id" :value="u.id">{{ duoOptionLabel(u) }}</option>
        </select>
        <label>玩家 B</label>
        <select v-model.number="duoSelB">
          <option :value="0" disabled>请选择</option>
          <option v-for="u in filteredUsers" :key="'b-' + u.id" :value="u.id">{{ duoOptionLabel(u) }}</option>
        </select>
        <label>玩法</label>
        <select v-model="duoMode" @change="onDuoModeChange">
          <option value="sr_like">召唤师峡谷</option>
          <option value="all">全部</option>
          <option value="aram_like">极地大乱斗</option>
          <option value="arena_like">斗魂</option>
        </select>
        <label>英雄筛选</label>
        <select v-model="duoChampFilter" @change="onDuoChampFilterChange">
          <option value="none">不限英雄</option>
          <option value="either">同队且其中一人玩</option>
          <option value="a">同队且仅玩家 A 玩</option>
          <option value="b">同队且仅玩家 B 玩</option>
        </select>
        <label v-if="duoChampFilter !== 'none'">英雄</label>
        <select v-if="duoChampFilter !== 'none'" v-model.number="duoChampionId">
          <option :value="0" disabled>请选择英雄</option>
          <option v-for="c in duoChampions" :key="c.champion_id" :value="c.champion_id">
            {{ c.champion_name || 'id ' + c.champion_id }}（{{ c.games }} 场）
          </option>
        </select>
        <button type="button" class="full-row" @click="loadDuo">查询同队战绩</button>
      </div>
      <p v-if="duoMsg" class="muted">{{ duoMsg }}</p>
      <template v-if="duo.games != null && duo.games >= 0">
        <p v-if="duoChampFilter !== 'none' && duo.champion_filter">
          筛选：<strong>{{ duo.champion_filter.champion_name || '英雄 ' + duo.champion_filter.champion_id }}</strong>
          <span v-if="duoChampFilter === 'either'">（同队且其中一人使用）</span>
          <span v-else-if="duoChampFilter === 'a'">（同队且仅玩家 A 使用）</span>
          <span v-else-if="duoChampFilter === 'b'">（同队且仅玩家 B 使用）</span>
          <span
            v-if="duo.champion_filter.games_user_a_played != null"
            class="muted"
          >
            · A 玩 {{ duo.champion_filter.games_user_a_played }} 局，B 玩
            {{ duo.champion_filter.games_user_b_played }} 局
          </span>
        </p>
        <p>
          共同场次 <strong>{{ duo.games }}</strong>，胜 {{ duo.wins }}，负 {{ duo.losses ?? duo.games - duo.wins }}，胜率
          <strong>{{ duo.win_rate }}%</strong>
          <span v-if="duo.mode_label" class="muted"> · {{ duo.mode_label }}</span>
        </p>
        <table v-if="duo.recent_games && duo.recent_games.length" class="duo-recent">
          <thead>
            <tr>
              <th>对局</th>
              <th>结果</th>
              <th>A 英雄 / KDA</th>
              <th>B 英雄 / KDA</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="g in duo.recent_games" :key="g.game_id">
              <td>{{ fmtGameTime(g.game_creation) }}</td>
              <td>{{ g.win ? '胜' : '负' }}</td>
              <td>{{ g.champion_a?.name || ('#' + g.champion_a?.id) }} {{ g.champion_a?.kda }}</td>
              <td>{{ g.champion_b?.name || ('#' + g.champion_b?.id) }} {{ g.champion_b?.kda }}</td>
            </tr>
          </tbody>
        </table>
      </template>
    </div>
    <div v-if="best" class="card muted">
      最优：{{ fmt(best) }}（{{ best.win_rate }}% / {{ best.games }} 场） — 最差：{{ worst && fmt(worst) }}（{{
        worst && worst.win_rate
      }}%）
    </div>
    <div class="card">
      <table>
        <thead>
          <tr>
            <th>成员</th>
            <th>人数</th>
            <th>场次</th>
            <th>胜率</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(c, i) in combos" :key="i">
            <td>{{ c.members.map((m) => m.display_name).join(' + ') }}</td>
            <td>{{ c.size }}</td>
            <td>{{ c.games }}</td>
            <td>{{ c.win_rate }}%</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import {
  partyStats,
  duoStats,
  championsPlayed,
  listUsers,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const minG = ref(5)
const mode = ref('all')
const combos = ref([])
const best = ref(null)
const worst = ref(null)

const users = ref([])
const duoSearch = ref('')
const duoSelA = ref(0)
const duoSelB = ref(0)
const duoMode = ref('sr_like')
const duoChampFilter = ref('none')
const duoChampionId = ref(0)
const duoChampions = ref([])
const duo = ref({})
const duoMsg = ref('')

function duoOptionLabel(u) {
  if (u.game_name && u.tag_line) return `${u.game_name}#${u.tag_line}`
  return `${u.display_name || '玩家'}（id ${u.id}）`
}

const filteredUsers = computed(() => {
  const q = duoSearch.value.trim().toLowerCase()
  const list = !q
    ? users.value
    : users.value.filter((u) => {
        const riot = u.game_name && u.tag_line ? `${u.game_name}#${u.tag_line}`.toLowerCase() : ''
        const dn = String(u.display_name || '').toLowerCase()
        const gn = String(u.game_name || '').toLowerCase()
        const tl = String(u.tag_line || '').toLowerCase()
        return riot.includes(q) || dn.includes(q) || gn.includes(q) || tl.includes(q)
      })
  const pinned = []
  for (const id of [duoSelA.value, duoSelB.value]) {
    if (!id) continue
    const u = users.value.find((x) => x.id === id)
    if (u && !list.some((x) => x.id === id)) pinned.push(u)
  }
  return [...pinned, ...list]
})

function fmt(c) {
  if (!c) return ''
  return c.members.map((m) => m.display_name).join(' + ')
}

function fmtGameTime(ms) {
  if (ms == null) return '—'
  const d = new Date(Number(ms))
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`
}

async function loadDuoChampions() {
  duoChampionId.value = 0
  const res = await championsPlayed(statsQuery({ mode: duoMode.value }))
  if (res.ok) duoChampions.value = res.data?.champions || res.data || []
  else duoChampions.value = []
}

function onDuoModeChange() {
  if (duoChampFilter.value !== 'none') loadDuoChampions()
}

function onDuoChampFilterChange() {
  if (duoChampFilter.value !== 'none') loadDuoChampions()
}

async function refreshUsers() {
  const res = await listUsers()
  if (res.ok) users.value = res.data || []
}

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  load()
  if (duoSelA.value && duoSelB.value) loadDuo()
}

async function load() {
  const res = await partyStats(minG.value, statsQuery({ mode: mode.value }))
  if (!res.ok) return
  const d = res.data || {}
  combos.value = d.combinations || []
  best.value = d.best
  worst.value = d.worst
}

async function loadDuo() {
  duoMsg.value = ''
  duo.value = {}
  const a = duoSelA.value
  const b = duoSelB.value
  if (!a || !b) {
    duoMsg.value = '请在下拉框中选择两名玩家'
    return
  }
  if (a === b) {
    duoMsg.value = '请选择两名不同的玩家'
    return
  }
  const extra = statsQuery({ mode: duoMode.value, recent_limit: 20 })
  if (duoChampFilter.value !== 'none') {
    if (!duoChampionId.value) {
      duoMsg.value = '请选择要筛选的英雄'
      return
    }
    if (duoChampFilter.value === 'either') extra.champion_id = duoChampionId.value
    else if (duoChampFilter.value === 'a') extra.champion_id_a = duoChampionId.value
    else if (duoChampFilter.value === 'b') extra.champion_id_b = duoChampionId.value
  }
  const res = await duoStats(a, b, extra)
  if (!res.ok) {
    duoMsg.value = res.error || '请求失败'
    return
  }
  duo.value = res.data || {}
}

async function onStatsQueryChanged() {
  await refreshUsers()
  await load()
  if (duoSelA.value && duoSelB.value) loadDuo()
}

useStatsQueryReload(onStatsQueryChanged)

onMounted(async () => {
  await refreshUsers()
  await load()
})
</script>

<style scoped>
.duo-grid {
  display: grid;
  grid-template-columns: 120px 1fr;
  gap: 10px 12px;
  align-items: center;
  max-width: 520px;
}
.duo-grid .full-row {
  grid-column: 1 / -1;
}
.duo-recent {
  margin-top: 12px;
  font-size: 13px;
}
</style>
