<template>
  <div class="fun-page">
    <h1>开黑趣味整活</h1>
    <p class="muted disclaimer">
      以下榜单与评分均为<strong>娱乐口径</strong>，基于已入库开黑局统计；不构成对任何人的真实评价。较真你就输了。
    </p>

    <div class="card grid tools">
      <label>玩法筛选</label>
      <select v-model="mode" @change="reloadRankings">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label class="muted" style="display: flex; align-items: center; gap: 8px">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局
      </label>
      <button type="button" @click="reloadAll">刷新全部</button>
    </div>

    <section class="card lb-section">
      <h2 class="lb-section-title">战犯榜 / 躺神榜 / 下饭指数</h2>
      <p class="muted lb-section-intro">三榜并列对比；口径说明置于各列顶部灰色框内，高度对齐。</p>
      <div class="lb-grid">
        <div class="lb-panel">
          <h3 class="lb-panel-title">战犯榜</h3>
          <div class="lb-formula muted">{{ war.legend }}</div>
          <div class="lb-scroll">
            <table class="lb-table lb-table-war">
              <colgroup>
                <col class="col-rank" />
                <col class="col-name" />
                <col class="col-num" />
                <col class="col-num" />
                <col class="col-num" />
                <col class="col-num" />
              </colgroup>
              <thead>
                <tr>
                  <th>#</th>
                  <th>玩家</th>
                  <th>场</th>
                  <th>胜率</th>
                  <th>均死</th>
                  <th>分</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(r, i) in war.ranking" :key="'w-' + r.user_id">
                  <td class="td-center">{{ i + 1 }}</td>
                  <td class="td-name" :title="r.label">{{ r.label }}</td>
                  <td class="td-num">{{ r.party_games }}</td>
                  <td class="td-num">{{ r.win_rate }}%</td>
                  <td class="td-num">{{ r.avg_deaths }}</td>
                  <td class="td-num">{{ r.war_criminal_score }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="lb-panel">
          <h3 class="lb-panel-title">躺神榜</h3>
          <div class="lb-formula muted">{{ carry.legend }}</div>
          <div class="lb-scroll">
            <table class="lb-table lb-table-carry">
              <colgroup>
                <col class="col-rank" />
                <col class="col-name" />
                <col class="col-num" />
                <col class="col-num" />
                <col class="col-num" />
              </colgroup>
              <thead>
                <tr>
                  <th>#</th>
                  <th>玩家</th>
                  <th>胜场</th>
                  <th>疑似躺</th>
                  <th>分</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(r, i) in carry.ranking" :key="'c-' + r.user_id">
                  <td class="td-center">{{ i + 1 }}</td>
                  <td class="td-name" :title="r.label">{{ r.label }}</td>
                  <td class="td-num">{{ r.party_wins }}</td>
                  <td class="td-num">{{ r.carry_me_games_est }}</td>
                  <td class="td-num">{{ r.carry_god_score }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="lb-panel">
          <h3 class="lb-panel-title">下饭指数</h3>
          <div class="lb-formula muted">{{ feed.legend }}</div>
          <div class="lb-scroll">
            <table class="lb-table lb-table-feed">
              <colgroup>
                <col class="col-rank" />
                <col class="col-name" />
                <col class="col-num" />
                <col class="col-num" />
                <col class="col-num" />
              </colgroup>
              <thead>
                <tr>
                  <th>#</th>
                  <th>玩家</th>
                  <th>场</th>
                  <th>均死</th>
                  <th>下饭率</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(r, i) in feed.ranking" :key="'f-' + r.user_id">
                  <td class="td-center">{{ i + 1 }}</td>
                  <td class="td-name" :title="r.label">{{ r.label }}</td>
                  <td class="td-num">{{ r.party_games }}</td>
                  <td class="td-num">{{ r.avg_deaths }}</td>
                  <td class="td-num">{{ r.feed_rate_pct }}%</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>

    <section class="card">
      <h2>抢位置冲突（仅召唤师峡谷）</h2>
      <p v-if="lane.message" class="muted">{{ lane.message }}</p>
      <p class="muted">{{ lane.legend }}</p>
      <p>冲突涉及场次（估算）：<strong>{{ lane.conflict_games }}</strong></p>
      <table>
        <thead>
          <tr>
            <th>玩家 A</th>
            <th>玩家 B</th>
            <th>冲突局</th>
            <th>胜率</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in lane.pair_counts" :key="p.user_a + '-' + p.user_b">
            <td>{{ userLabel(p.user_a) }}</td>
            <td>{{ userLabel(p.user_b) }}</td>
            <td>{{ p.conflict_games }}</td>
            <td>{{ p.win_rate_pct }}%</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="card">
      <h2>全员同队连胜 / 连败</h2>
      <p class="muted">{{ streak.legend }}</p>
      <div class="streak-users">
        <span v-for="u in users" :key="'st-' + u.id" class="chk">
          <label>
            <input v-model="streakSel" type="checkbox" :value="u.id" />
            {{ duoOptionLabel(u) }}
          </label>
        </span>
      </div>
      <button type="button" @click="loadStreak">计算</button>
      <template v-if="Number.isFinite(streak.data.games_together)">
        <p>
          同队场次 <strong>{{ streak.data.games_together }}</strong>，胜率
          <strong>{{ streak.data.win_rate_pct }}%</strong>；当前 streak：
          <strong>{{ streak.data.current_streak }}</strong>
        </p>
        <p class="muted">
          最长连胜 {{ streak.data.best_win_streak }} / 最长连败 {{ streak.data.worst_loss_streak }}
        </p>
        <p v-if="streak.data.last_break" class="culprit">
          娱乐归咎（最近一败）：uid {{ streak.data.last_break.culprit_user_id }}，死亡
          {{ streak.data.last_break.culprit_deaths }}
        </p>
      </template>
    </section>

    <section class="card">
      <h2>双排默契 / 上分债</h2>
      <div class="grid duo-grid">
        <label>玩家 A</label>
        <select v-model.number="duoA">
          <option :value="0">请选择</option>
          <option v-for="u in users" :key="'da-' + u.id" :value="u.id">{{ duoOptionLabel(u) }}</option>
        </select>
        <label>玩家 B</label>
        <select v-model.number="duoB">
          <option :value="0">请选择</option>
          <option v-for="u in users" :key="'db-' + u.id" :value="u.id">{{ duoOptionLabel(u) }}</option>
        </select>
        <label>默契玩法</label>
        <select v-model="duoSynergyMode">
          <option value="sr_like">召唤师峡谷</option>
          <option value="all">全部</option>
          <option value="aram_like">大乱斗</option>
        </select>
        <button type="button" class="full-row" @click="loadDuoFun">查询</button>
      </div>
      <template v-if="Number.isFinite(synergy.games)">
        <p>
          场次 {{ synergy.games }}，胜率 {{ synergy.win_rate_pct }}%，默契分
          <strong>{{ synergy.synergy_score }}</strong>，同位置重合 {{ synergy.same_lane_ratio_pct }}%
        </p>
        <p class="muted">{{ synergy.legend }}</p>
      </template>
      <template v-if="Number.isFinite(debt.mutual_int_games)">
        <p>
          互坑局 {{ debt.mutual_int_games }}；A 带飞 B {{ debt.a_carried_b }} 次，B 带飞 A
          {{ debt.b_carried_a }} 次；A 的粗糙上分债 {{ debt.debt_score_for_a }}（正数≈欠带飞）
        </p>
        <p class="muted">{{ debt.legend }}</p>
      </template>
    </section>

    <section class="card">
      <h2>固定车队（3–5 人）</h2>
      <div class="squad-create">
        <input v-model="newSquadName" placeholder="车队名" />
        <div class="streak-users">
          <span v-for="u in users" :key="'sq-' + u.id" class="chk">
            <label>
              <input v-model="newSquadMembers" type="checkbox" :value="u.id" />
              {{ duoOptionLabel(u) }}
            </label>
          </span>
        </div>
        <button type="button" @click="createNewSquad">创建车队</button>
      </div>
      <ul class="squad-list">
        <li v-for="s in squads" :key="s.id">
          <strong>{{ s.name }}</strong> — {{ s.user_ids.map(userLabel).join(' · ') }}
          <button type="button" class="linkish" @click="loadSquadStat(s.id)">战力</button>
          <button type="button" class="linkish danger" @click="removeSquad(s.id)">删</button>
        </li>
      </ul>
      <template v-if="Number.isFinite(squadStat.games)">
        <p>
          全员同队 {{ squadStat.games }} 场，胜率 {{ squadStat.win_rate_pct }}%，评级
          <strong>{{ squadStat.power_tier }}</strong>
        </p>
        <p class="muted">
          最长连胜 {{ squadStat.best_win_streak }} / 最长连败 {{ squadStat.worst_loss_streak }}，场均
          {{ squadStat.avg_duration_min }} 分钟
        </p>
      </template>
    </section>

    <section class="card">
      <h2>玄学运势签</h2>
      <select v-model.number="omenUser">
        <option :value="0">选择玩家</option>
        <option v-for="u in users" :key="'om-' + u.id" :value="u.id">{{ duoOptionLabel(u) }}</option>
      </select>
      <button type="button" @click="loadOmen">抽签</button>
      <p class="muted">{{ omen.disclaimer }}</p>
      <ul v-if="omen.lines.length">
        <li v-for="(line, i) in omen.lines" :key="'l-' + i">{{ line }}</li>
      </ul>
    </section>

    <section class="card">
      <h2>名场面（手动 + 自动多杀）</h2>
      <div class="hl-form">
        <input v-model.number="hlGameId" type="number" placeholder="game_id 对局 ID" />
        <input v-model="hlTag" placeholder="标签" />
        <input v-model="hlNote" placeholder="备注（可选）" />
        <input v-model.number="hlUserId" type="number" placeholder="主角 user id 可选" />
        <button type="button" @click="submitHighlight">添加</button>
        <button type="button" @click="loadHighlights">刷新列表</button>
      </div>
      <h3>手动</h3>
      <table>
        <thead>
          <tr>
            <th>id</th>
            <th>game_id</th>
            <th>标签</th>
            <th>备注</th>
            <th />
          </tr>
        </thead>
        <tbody>
          <tr v-for="h in hl.manual" :key="'hm-' + h.id">
            <td>{{ h.id }}</td>
            <td>{{ h.game_id }}</td>
            <td>{{ h.tag }}</td>
            <td>{{ h.note }}</td>
            <td><button type="button" class="linkish danger" @click="rmHighlight(h.id)">删</button></td>
          </tr>
        </tbody>
      </table>
      <h3>自动扫描（多杀）</h3>
      <table>
        <thead>
          <tr>
            <th>game_id</th>
            <th>玩家</th>
            <th>标签</th>
            <th>kills</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(a, i) in hl.auto_multikills" :key="'au-' + i">
            <td>{{ a.game_id }}</td>
            <td>{{ a.label }}</td>
            <td>{{ a.multikill_label }}</td>
            <td>{{ a.kills }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="card muted">
      <h2>逆风翻盘自动识别（规划）</h2>
      <p>{{ comeback.message }}</p>
    </section>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import {
  MODE_OPTIONS,
  funWarCriminal,
  funCarryMe,
  funFeedIndex,
  funLaneConflicts,
  funStreaks,
  funDuoSynergy,
  funDuoDebt,
  funSquadStatsById,
  listSquads,
  createSquad,
  deleteSquad,
  funDailyOmen,
  funHighlights,
  createHighlight,
  deleteHighlight,
  funComebackStatus,
  listUsers,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const mode = ref('all')
const users = ref([])

const war = ref({ ranking: [], legend: '' })
const carry = ref({ ranking: [], legend: '' })
const feed = ref({ ranking: [], legend: '' })
const lane = ref({ pair_counts: [], conflict_games: 0, legend: '' })

const streakSel = ref([])
const streak = ref({ data: {} })

const duoA = ref(0)
const duoB = ref(0)
const duoSynergyMode = ref('sr_like')
const synergy = ref({})
const debt = ref({})

const squads = ref([])
const newSquadName = ref('快乐车队')
const newSquadMembers = ref([])
const squadStat = ref({})

const omenUser = ref(0)
const omen = ref({ lines: [], disclaimer: '' })

const hl = ref({ manual: [], auto_multikills: [] })
const hlGameId = ref(null)
const hlTag = ref('名场面')
const hlNote = ref('')
const hlUserId = ref(null)

const comeback = ref({ message: '' })

function duoOptionLabel(u) {
  if (u.game_name && u.tag_line) return `${u.game_name}#${u.tag_line}`
  return `${u.display_name || '玩家'}（id ${u.id}）`
}

function userLabel(uid) {
  const u = users.value.find((x) => x.id === uid)
  return u ? duoOptionLabel(u) : `id ${uid}`
}

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  reloadAll()
}

async function reloadRankings() {
  const q = statsQuery({ mode: mode.value })
  const laneQ = statsQuery({ mode: 'sr_like' })
  const [rw, rc, rf, rl] = await Promise.all([
    funWarCriminal(q),
    funCarryMe(q),
    funFeedIndex(q),
    funLaneConflicts(laneQ)
  ])
  if (rw.ok) war.value = rw.data || {}
  if (rc.ok) carry.value = rc.data || {}
  if (rf.ok) feed.value = rf.data || {}
  if (rl.ok) lane.value = rl.data || {}
}

async function loadStreak() {
  const ids = streakSel.value.slice().sort((a, b) => a - b)
  const res = await funStreaks(ids, statsQuery({ mode: mode.value }))
  if (res.ok) streak.value.data = res.data || {}
}

async function loadDuoFun() {
  synergy.value = {}
  debt.value = {}
  const a = duoA.value
  const b = duoB.value
  if (!a || !b || a === b) return
  const base = statsQuery({ mode: mode.value })
  const [rs, rsy] = await Promise.all([
    funDuoDebt(a, b, base),
    funDuoSynergy(a, b, statsQuery({ mode: duoSynergyMode.value }))
  ])
  if (rs.ok) debt.value = rs.data || {}
  if (rsy.ok) synergy.value = rsy.data || {}
}

async function refreshSquads() {
  const res = await listSquads()
  if (res.ok) squads.value = res.data?.squads || []
}

async function createNewSquad() {
  const ids = newSquadMembers.value.slice().sort((a, b) => a - b)
  if (ids.length < 2) return
  const res = await createSquad({ name: newSquadName.value || '车队', user_ids: ids })
  if (res.ok) await refreshSquads()
}

async function removeSquad(id) {
  await deleteSquad(id)
  await refreshSquads()
}

async function loadSquadStat(squadId) {
  const res = await funSquadStatsById(squadId, statsQuery({ mode: mode.value }))
  if (res.ok) squadStat.value = res.data || {}
}

async function loadOmen() {
  if (!omenUser.value) return
  const res = await funDailyOmen(omenUser.value, statsQuery({}))
  if (res.ok) omen.value = res.data || {}
}

async function loadHighlights() {
  const res = await funHighlights(statsQuery({ merge: true, limit: 40 }))
  if (res.ok) hl.value = res.data || { manual: [], auto_multikills: [] }
}

async function submitHighlight() {
  const gid = hlGameId.value
  if (!gid) return
  const body = { game_id: gid, tag: hlTag.value || '名场面', note: hlNote.value || undefined }
  if (hlUserId.value) body.user_id = hlUserId.value
  const res = await createHighlight(body)
  if (res.ok) await loadHighlights()
}

async function rmHighlight(id) {
  await deleteHighlight(id)
  await loadHighlights()
}

async function reloadAll() {
  await reloadRankings()
  await refreshSquads()
  await loadHighlights()
  const cb = await funComebackStatus()
  if (cb.ok) comeback.value = cb.data || {}
}

useStatsQueryReload(reloadAll)

onMounted(async () => {
  const ur = await listUsers()
  if (ur.ok) users.value = ur.data || []
  await reloadAll()
})
</script>

<style scoped>
.fun-page {
  max-width: 1220px;
  margin: 0 auto;
}
.disclaimer {
  background: rgba(255, 180, 80, 0.12);
  padding: 10px 12px;
  border-radius: 8px;
}

/* —— 三榜对齐布局 —— */
.lb-section-title {
  margin-top: 0;
}
.lb-section-intro {
  margin: 0 0 14px;
  font-size: 13px;
}
.lb-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-items: stretch;
}
@media (max-width: 1024px) {
  .lb-grid {
    grid-template-columns: 1fr;
  }
}
.lb-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 12px 12px 10px;
  border-radius: 8px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  background: rgba(255, 255, 255, 0.48);
  box-shadow: var(--glass-highlight, inset 0 1px 0 rgba(255, 255, 255, 0.9));
}
.lb-panel-title {
  margin: 0 0 8px;
  font-size: 1rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  flex-shrink: 0;
}
/* 统一公式区高度，三表 thead 水平对齐 */
.lb-formula {
  flex-shrink: 0;
  min-height: 5.25rem;
  max-height: 6.5rem;
  overflow-y: auto;
  margin-bottom: 10px;
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.5;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.36);
  border: 1px solid rgba(255, 255, 255, 0.62);
}
.lb-scroll {
  flex: 1;
  min-height: 0;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.lb-table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: 13px;
}
.lb-table th,
.lb-table td {
  padding: 7px 8px;
  vertical-align: middle;
}
.lb-table thead th {
  font-weight: 600;
  font-size: 12px;
  color: var(--muted, #6e6e73);
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  white-space: nowrap;
}
.lb-table tbody tr:hover {
  background: var(--row-hover, rgba(0, 113, 227, 0.05));
}
.col-rank {
  width: 2.25rem;
}
.col-name {
  width: 38%;
}
.col-num {
  width: 15%;
}
.lb-table .td-center {
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.lb-table .td-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 0;
}
.lb-table .td-num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.lb-table thead th:first-child {
  text-align: center;
}
.lb-table thead th:not(:first-child):not(:nth-child(2)) {
  text-align: right;
}
.lb-table thead th:nth-child(2) {
  text-align: left;
}
.lb-table-war col.col-name {
  width: 28%;
}
.lb-table-war col.col-num {
  width: 12.5%;
}
.lb-table-carry col.col-name,
.lb-table-feed col.col-name {
  width: 34%;
}
.lb-table-carry col.col-num,
.lb-table-feed col.col-num {
  width: 14.5%;
}

.small {
  font-size: 12px;
}
.streak-users {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin: 10px 0;
}
.chk label {
  cursor: pointer;
}
.culprit {
  color: var(--danger, #d70015);
}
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
.squad-list {
  list-style: none;
  padding: 0;
}
.squad-list li {
  margin: 6px 0;
}
.linkish {
  margin-left: 8px;
  background: none;
  border: none;
  color: var(--accent, #0071e3);
  cursor: pointer;
  text-decoration: underline;
}
.linkish.danger {
  color: var(--danger, #d70015);
}
.hl-form {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.hl-form input {
  min-width: 120px;
}
</style>
