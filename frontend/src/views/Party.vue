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
        <select v-model="duoMode">
          <option value="sr_like">召唤师峡谷</option>
          <option value="all">全部</option>
          <option value="aram_like">大乱斗</option>
          <option value="arena_like">斗魂</option>
        </select>
        <button type="button" class="full-row" @click="loadDuo">查询双排胜率</button>
      </div>
      <p v-if="duoMsg" class="muted">{{ duoMsg }}</p>
      <p v-if="duo.games != null && duo.games >= 0">
        共同场次 <strong>{{ duo.games }}</strong>，胜 {{ duo.wins }}，胜率 <strong>{{ duo.win_rate }}%</strong>
      </p>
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
  const res = await duoStats(a, b, statsQuery({ mode: duoMode.value }))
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
</style>
