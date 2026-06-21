<template>
  <div class="random-draft-page">
    <h1>随机开黑</h1>

    <section class="card draft-toolbar">
      <label>
        基础英雄池
        <select v-model="source" @change="fetchPools">
          <option value="static">全英雄分路池</option>
          <option value="history">历史英雄池</option>
        </select>
      </label>
      <label>
        每路抽取
        <input v-model.number="pickCount" class="num-input" type="number" min="1" max="10" />
      </label>
      <label>
        随机模式
        <select v-model="draftMode">
          <option value="random">纯随机</option>
          <option value="handicap">让高手</option>
        </select>
      </label>
      <label class="check-line">
        <input v-model="includeCustomAdditions" type="checkbox" @change="fetchPools" />
        应用自定义添加
      </label>
      <label class="check-line">
        <input v-model="includeCustomBans" type="checkbox" @change="fetchPools" />
        应用自定义 ban
      </label>
      <label class="check-line">
        <input v-model="showLastPerformance" type="checkbox" />
        显示上把表现
      </label>
      <label class="check-line">
        <input v-model="showChampionTier" type="checkbox" />
        显示英雄 T 级
      </label>
      <button type="button" :disabled="rolling || selectedUserIds.length < 1 || selectedUserIds.length > 5" @click="roll">
        {{ rolling ? '随机中…' : '开始随机' }}
      </button>
      <button type="button" class="ghost-btn" :disabled="opggRefreshing" @click="refreshFromOpgg">
        {{ opggRefreshing ? 'OPGG 更新中…' : '从 OPGG 更新分路池' }}
      </button>
      <button type="button" class="ghost-btn" @click="fetchPools">刷新池</button>
    </section>

    <p v-if="message" class="muted msg-line">{{ message }}</p>

    <section class="card">
      <div class="section-head">
        <h2>玩家</h2>
        <div class="section-actions">
          <span class="muted">{{ selectedUserIds.length }} / 5</span>
          <button
            type="button"
            class="ghost-btn"
            :disabled="syncingParticipants || selectedUserIds.length < 1 || selectedUserIds.length > 5"
            @click="syncSelectedParticipants"
          >
            {{ syncingParticipants ? '同步中…' : '同步首位玩家战绩' }}
          </button>
        </div>
      </div>
      <div class="player-grid">
        <label v-for="u in users" :key="u.id" class="player-check">
          <input v-model="selectedUserIds" type="checkbox" :value="u.id" />
          <span>{{ u.display_name }}</span>
        </label>
      </div>
    </section>

    <section v-if="rollResult.assignments?.length" class="draft-grid">
      <article v-for="a in rollResult.assignments" :key="a.user_id" class="card result-card">
        <div class="result-head">
          <span class="lane-pill">{{ a.lane }}</span>
          <strong>{{ a.display_name }}</strong>
        </div>
        <p v-if="showLastPerformance && a.handicap" class="muted handicap-line">
          上把表现 #{{ a.handicap.performance_rank + 1 }} · {{ Number(a.handicap.score || 0).toFixed(1) }} 分
        </p>
        <div class="champion-list">
          <div v-for="c in a.champions" :key="a.user_id + '-' + c.champion_id" class="champion-chip">
            <ChampionIcon :champion-id="c.champion_id" :champion-name="c.champion_name" :size="36" />
            <span>{{ c.champion_name }}</span>
            <span v-if="showChampionTier && tierLabel(c)" class="tier-badge" :title="tierTitle(c)">{{ tierLabel(c) }}</span>
          </div>
        </div>
      </article>
    </section>
    <div v-if="rollResult.notes?.length" class="card note-card">
      <p v-for="n in rollResult.notes" :key="n" class="muted">{{ n }}</p>
    </div>

    <section class="card">
      <div class="section-head">
        <h2>自定义添加</h2>
        <div class="rule-editor">
          <select v-model="addLane">
            <option v-for="lane in lanes" :key="'add-lane-' + lane" :value="lane">{{ lane }}</option>
          </select>
          <input
            v-model="addChampionQuery"
            class="champion-search"
            type="search"
            list="random-draft-champions"
            placeholder="搜索英雄名 / ID"
            @keydown.enter.prevent="addRule('additions', addLane, selectedAddChampionId)"
          />
          <button type="button" :disabled="!selectedAddChampionId" @click="addRule('additions', addLane, selectedAddChampionId)">添加</button>
        </div>
      </div>
      <div class="rules-grid">
        <div v-for="lane in lanes" :key="'additions-' + lane" class="rule-lane">
          <strong>{{ lane }}</strong>
          <div class="rule-tags">
            <button
              v-for="cid in config.additions[lane]"
              :key="'additions-' + lane + '-' + cid"
              type="button"
              class="rule-tag"
              @click="removeRule('additions', lane, cid)"
            >
              <ChampionIcon :champion-id="cid" :champion-name="championName(cid)" :size="24" />
              <span>{{ championName(cid) }}</span>
              <span class="remove-mark">×</span>
            </button>
            <span v-if="!config.additions[lane]?.length" class="muted">无</span>
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="section-head">
        <h2>自定义 ban</h2>
        <div class="rule-editor">
          <select v-model="banLane">
            <option v-for="lane in lanes" :key="'ban-lane-' + lane" :value="lane">{{ lane }}</option>
          </select>
          <input
            v-model="banChampionQuery"
            class="champion-search"
            type="search"
            list="random-draft-champions"
            placeholder="搜索英雄名 / ID"
            @keydown.enter.prevent="addRule('bans', banLane, selectedBanChampionId)"
          />
          <button type="button" :disabled="!selectedBanChampionId" @click="addRule('bans', banLane, selectedBanChampionId)">Ban</button>
        </div>
      </div>
      <div class="rules-grid">
        <div v-for="lane in lanes" :key="'bans-' + lane" class="rule-lane">
          <strong>{{ lane }}</strong>
          <div class="rule-tags">
            <button
              v-for="cid in config.bans[lane]"
              :key="'bans-' + lane + '-' + cid"
              type="button"
              class="rule-tag banned"
              @click="removeRule('bans', lane, cid)"
            >
              <ChampionIcon :champion-id="cid" :champion-name="championName(cid)" :size="24" />
              <span>{{ championName(cid) }}</span>
              <span class="remove-mark">×</span>
            </button>
            <span v-if="!config.bans[lane]?.length" class="muted">无</span>
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="section-head">
        <h2>当前分路池</h2>
        <span class="muted">{{ source === 'static' ? '全英雄' : '历史' }}</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>分路</th>
            <th>数量</th>
            <th>英雄池</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="lane in lanes" :key="'pool-' + lane">
            <td>{{ lane }}</td>
            <td>{{ poolSizes[lane] || 0 }}</td>
            <td>
              <div class="pool-champion-grid">
                <div
                  v-for="c in pools[lane] || []"
                  :key="'pool-champion-' + lane + '-' + c.champion_id"
                  class="pool-champion-chip"
                  :title="c.champion_name || championName(c.champion_id)"
                >
                  <ChampionIcon
                    :champion-id="c.champion_id"
                    :champion-name="c.champion_name || championName(c.champion_id)"
                    :size="30"
                  />
                  <span>{{ c.champion_name || championName(c.champion_id) }}</span>
                  <span v-if="showChampionTier && tierLabel(c)" class="tier-badge small" :title="tierTitle(c)">{{ tierLabel(c) }}</span>
                </div>
                <span v-if="!(pools[lane] || []).length" class="muted">无</span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <datalist id="random-draft-champions">
      <option v-for="c in allChampions" :key="'champion-option-' + c.champion_id" :value="championOptionLabel(c)" />
    </datalist>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import ChampionIcon from '../components/ChampionIcon.vue'
import {
  getRandomDraftConfig,
  getRandomDraftPools,
  listUsers,
  refreshRandomDraftPoolsFromOpgg,
  rollRandomDraft,
  saveRandomDraftConfig,
  statsQuery,
  sync
} from '../api/http'

const lanes = ref(['上单', '打野', '中单', '射手', '辅助'])
const users = ref([])
const selectedUserIds = ref([])
const allChampions = ref([])
const config = ref(emptyConfig())
const source = ref('static')
const draftMode = ref('random')
const pickCount = ref(3)
const includeCustomAdditions = ref(true)
const includeCustomBans = ref(true)
const showLastPerformance = ref(true)
const showChampionTier = ref(true)
const pools = ref({})
const poolSizes = ref({})
const rollResult = ref({ assignments: [], notes: [] })
const message = ref('')
const rolling = ref(false)
const syncingParticipants = ref(false)
const opggRefreshing = ref(false)
const addLane = ref('上单')
const banLane = ref('上单')
const addChampionQuery = ref('')
const banChampionQuery = ref('')

const championById = computed(() => {
  const m = new Map()
  for (const c of allChampions.value) m.set(Number(c.champion_id), c.champion_name)
  return m
})

const selectedAddChampionId = computed(() => resolveChampionQuery(addChampionQuery.value)?.champion_id || 0)
const selectedBanChampionId = computed(() => resolveChampionQuery(banChampionQuery.value)?.champion_id || 0)

function emptyConfig() {
  const additions = {}
  const bans = {}
  for (const lane of ['上单', '打野', '中单', '射手', '辅助']) {
    additions[lane] = []
    bans[lane] = []
  }
  return { additions, bans }
}

function normalizeConfig(raw) {
  const next = emptyConfig()
  for (const section of ['additions', 'bans']) {
    for (const lane of lanes.value) {
      const arr = raw?.[section]?.[lane]
      next[section][lane] = Array.isArray(arr)
        ? Array.from(new Set(arr.map((x) => Number(x)).filter((x) => Number.isFinite(x) && x > 0)))
        : []
    }
  }
  return next
}

function championName(cid) {
  return championById.value.get(Number(cid)) || `英雄${cid}`
}

function championOptionLabel(champion) {
  return `${champion.champion_name} #${champion.champion_id}`
}

function tierLabel(champion) {
  const tier = Number(champion?.tier)
  return Number.isFinite(tier) && tier > 0 ? `T${tier}` : ''
}

function tierTitle(champion) {
  const parts = []
  if (tierLabel(champion)) parts.push(`OPGG ${tierLabel(champion)}`)
  const rank = Number(champion?.tier_rank)
  if (Number.isFinite(rank) && rank > 0) parts.push(`排名 ${rank}`)
  const pickRate = Number(champion?.pick_rate)
  if (Number.isFinite(pickRate) && pickRate > 0) parts.push(`选取率 ${(pickRate * 100).toFixed(2)}%`)
  const roleRate = Number(champion?.role_rate)
  if (Number.isFinite(roleRate) && roleRate > 0) parts.push(`分路占比 ${(roleRate * 100).toFixed(1)}%`)
  return parts.join(' · ')
}

function resolveChampionQuery(query) {
  const q = String(query || '').trim()
  if (!q) return null
  const normalized = q.toLowerCase()
  const exactId = q.match(/^#?(\d+)$/)
  if (exactId) {
    return allChampions.value.find((c) => Number(c.champion_id) === Number(exactId[1])) || null
  }
  const exact = allChampions.value.find((c) => c.champion_name === q || championOptionLabel(c) === q)
  if (exact) return exact
  const fuzzy = allChampions.value.filter((c) => {
    const id = String(c.champion_id)
    const name = String(c.champion_name || '').toLowerCase()
    return id.includes(normalized) || name.includes(normalized) || championOptionLabel(c).toLowerCase().includes(normalized)
  })
  return fuzzy.length === 1 ? fuzzy[0] : null
}

async function load() {
  message.value = ''
  const [cfgRes, userRes] = await Promise.all([getRandomDraftConfig(), listUsers()])
  if (cfgRes.ok) {
    lanes.value = cfgRes.data.lanes || lanes.value
    allChampions.value = cfgRes.data.all_champions || []
    config.value = normalizeConfig(cfgRes.data.config || {})
  }
  if (userRes.ok) {
    users.value = userRes.data || []
    selectedUserIds.value = users.value.slice(0, 5).map((u) => u.id)
  }
  await fetchPools()
}

async function fetchPools() {
  const res = await getRandomDraftPools(
    statsQuery({
      source: source.value,
      include_custom_additions: includeCustomAdditions.value,
      include_custom_bans: includeCustomBans.value
    })
  )
  if (res.ok) {
    pools.value = res.data.pools || {}
    poolSizes.value = res.data.pool_sizes || {}
  } else {
    message.value = res.error || '加载失败'
  }
}

async function persistConfig() {
  const res = await saveRandomDraftConfig(config.value)
  if (res.ok) {
    config.value = normalizeConfig(res.data.config || {})
    await fetchPools()
  } else {
    message.value = res.error || '保存失败'
  }
}

async function addRule(section, lane, championId) {
  const cid = Number(championId)
  if (!cid) return
  const arr = config.value[section][lane]
  if (!arr.includes(cid)) arr.push(cid)
  if (section === 'additions') addChampionQuery.value = ''
  else banChampionQuery.value = ''
  await persistConfig()
}

async function removeRule(section, lane, championId) {
  config.value[section][lane] = config.value[section][lane].filter((x) => Number(x) !== Number(championId))
  await persistConfig()
}

async function roll() {
  rolling.value = true
  message.value = ''
  rollResult.value = { assignments: [], notes: [] }
  try {
    const res = await rollRandomDraft({
      ...statsQuery(),
      source: source.value,
      draft_mode: draftMode.value,
      user_ids: selectedUserIds.value,
      pick_count: pickCount.value,
      include_custom_additions: includeCustomAdditions.value,
      include_custom_bans: includeCustomBans.value
    })
    if (res.ok) rollResult.value = res.data || { assignments: [], notes: [] }
    else message.value = res.error || '随机失败'
  } catch (e) {
    message.value = String(e.message || e)
  } finally {
    rolling.value = false
  }
}

async function syncSelectedParticipants() {
  const userId = selectedUserIds.value[0]
  if (!userId) {
    message.value = '请先选择参与玩家'
    return
  }

  syncingParticipants.value = true
  const user = users.value.find((u) => Number(u.id) === Number(userId))
  const name = user?.display_name || `玩家${userId}`
  message.value = `正在同步 ${name} 的最近 2 局战绩…`
  try {
    const res = await sync({
      user_id: userId,
      sync_mode: 'puuid',
      party_only: false,
      max_games: 2
    })
    const item = (res.data?.results || res.results || [])[0] || {}
    const imported = Number(item.imported_battles || 0)
    const merged = Number(item.merged_detail_into_existing_battle || 0)
    message.value = item.ok
      ? `已同步 ${name} 最近 2 局，新增 ${imported} 局，补明细 ${merged} 局。让高手模式会使用更新后的最近表现。`
      : `同步 ${name} 失败：${item.error || res.error || '未知错误'}`
  } catch (e) {
    message.value = `同步 ${name} 失败：${String(e.message || e)}`
  } finally {
    syncingParticipants.value = false
  }
}

async function refreshFromOpgg() {
  opggRefreshing.value = true
  message.value = ''
  try {
    const res = await refreshRandomDraftPoolsFromOpgg()
    if (res.ok) {
      const sizes = res.data?.pool_sizes || {}
      message.value = `OPGG 已更新 ${res.data?.version || ''}：上单 ${sizes['上单'] || 0}，打野 ${
        sizes['打野'] || 0
      }，中单 ${sizes['中单'] || 0}，射手 ${sizes['射手'] || 0}，辅助 ${sizes['辅助'] || 0}`
      await fetchPools()
    } else {
      message.value = res.error || 'OPGG 更新失败'
    }
  } catch (e) {
    message.value = String(e.message || e)
  } finally {
    opggRefreshing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.draft-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 12px;
}

.draft-toolbar label {
  display: grid;
  gap: 6px;
  color: var(--muted, #6e6e73);
  font-size: 13px;
}

.draft-toolbar select {
  min-width: 150px;
}

.num-input {
  width: 72px;
}

.check-line {
  display: inline-flex !important;
  grid-auto-flow: column;
  align-items: center;
  gap: 8px;
  min-height: 38px;
}

.ghost-btn {
  background: transparent;
  color: var(--accent, #0071e3);
  border-color: rgba(0, 113, 227, 0.2);
}

.ghost-btn:hover:not(:disabled) {
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  color: var(--accent, #0071e3);
}

.msg-line {
  margin: 0 0 12px;
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.section-head h2 {
  margin: 0;
}

.section-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

.player-grid {
  display: grid;
  gap: 8px;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
}

.player-check {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 38px;
  padding: 8px 10px;
  border: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.48);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.66);
}

.draft-grid {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
}

.result-card {
  min-height: 160px;
}

.result-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.handicap-line {
  margin: 0 0 10px;
  font-size: 12px;
}

.lane-pill {
  min-width: 44px;
  padding: 4px 8px;
  border-radius: 8px;
  text-align: center;
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  color: var(--accent, #0071e3);
  font-weight: 700;
  font-size: 13px;
}

.champion-list {
  display: grid;
  gap: 8px;
}

.champion-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.champion-chip span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tier-badge {
  flex: 0 0 auto;
  min-width: 28px;
  padding: 2px 6px;
  border: 1px solid rgba(0, 113, 227, 0.24);
  border-radius: 6px;
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  color: var(--accent, #0071e3);
  font-size: 12px;
  font-weight: 700;
  line-height: 1.2;
  text-align: center;
}

.tier-badge.small {
  min-width: 24px;
  padding: 1px 5px;
  font-size: 11px;
}

.note-card p {
  margin: 4px 0;
}

.rule-editor {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.rule-editor select {
  min-width: 128px;
}

.champion-search {
  min-width: 220px;
}

.rules-grid {
  display: grid;
  gap: 12px;
}

.rule-lane {
  display: grid;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--border, rgba(0, 0, 0, 0.1));
}

.rule-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  min-height: 32px;
  align-items: center;
}

.rule-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 180px;
  padding: 4px 8px;
  background: rgba(255, 255, 255, 0.46);
  border: 1px solid rgba(255, 255, 255, 0.64);
  border-radius: 8px;
  color: var(--text, #1d1d1f);
  font-weight: 600;
}

.rule-tag:hover:not(:disabled) {
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  color: var(--text, #1d1d1f);
}

.rule-tag.banned {
  border-color: rgba(220, 82, 82, 0.65);
}

.rule-tag span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.remove-mark {
  color: var(--muted, #6e6e73);
}

.pool-champion-grid {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  max-width: 980px;
}

.pool-champion-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: 132px;
  min-height: 34px;
  padding: 2px 6px 2px 2px;
  border: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.48);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.66);
  min-width: 0;
}

.pool-champion-chip span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}
</style>
