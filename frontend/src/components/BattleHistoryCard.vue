<template>
  <article class="mhc" :class="cardToneClass">
    <div class="mhc-row">
      <div class="mhc-left">
        <ChampionIcon
          v-if="focus"
          class="mhc-champ"
          :champion-id="focus.champion_id"
          :champion-name="focus.champion_name"
          :size="56"
          :round="false"
        />
        <div v-else class="mhc-champ-fallback muted">—</div>
        <div class="mhc-meta">
          <div class="mhc-result">{{ resultText }}</div>
          <div class="mhc-mode">
            {{ modeText }} · {{ durationText }}
            <span v-if="isEphemeralBattle" class="mhc-cache-pill" title="会话缓存，关闭后端会删除">缓存</span>
          </div>
          <div class="mhc-sub muted" :title="absoluteTimeFull">{{ relativeLabel }} · {{ mapText }}</div>
        </div>
      </div>

      <div class="mhc-build-col">
        <div class="mhc-spells-row">
          <template v-if="focusHasSpells">
            <GameSpellIcon :spell-id="focusStats.spell1Id" :size="22" />
            <GameSpellIcon :spell-id="focusStats.spell2Id" :size="22" />
          </template>
          <span v-else class="muted tiny">法术未入库</span>
        </div>
        <div v-if="focusHasPerks" class="mhc-perks-row">
          <GamePerkIcon :perk-id="focusStats.perk0 || focusStats.perkPrimaryStyle" :size="22" />
          <GamePerkIcon :perk-id="focusStats.perkSubStyle" :size="22" />
        </div>
        <div v-else-if="focus" class="muted tiny">符文未识别</div>
      </div>

      <div class="mhc-kda" v-if="focus">
        <div class="kda-line">
          <span>{{ focus.kills }}</span>
          <span class="sep">/</span>
          <span class="deaths">{{ focus.deaths }}</span>
          <span class="sep">/</span>
          <span>{{ focus.assists }}</span>
        </div>
        <div class="muted small">KDA {{ kdaRatio }} · 参团 {{ kpPercent }}%</div>
      </div>
      <div v-else class="mhc-kda muted small">无焦点玩家</div>

      <div class="mhc-dmg" v-if="focus">
        <div class="dmg-pct">{{ damageShareText }}</div>
        <div class="muted small">{{ damageNum }} 伤害</div>
      </div>
      <div v-else class="mhc-dmg muted small">—</div>

      <div class="mhc-items-row">
        <template v-if="focusHasItems">
          <GameItemIcon v-for="(it, idx) in focusItemSlots.slice(0, 6)" :key="'it' + idx" :item-id="it" :size="22" />
          <GameItemIcon
            :item-id="focusItemSlots[6]"
            :size="22"
            trinket
            class="mhc-trinket"
          />
        </template>
        <span v-else-if="focus" class="muted tiny">装备未入库</span>
        <span v-else class="muted tiny">—</span>
      </div>

      <div class="mhc-teams">
        <div v-for="block in teamBlocks" :key="block.teamId" class="mhc-team">
          <div
            v-for="p in block.players"
            :key="p.puuid + '-' + p.champion_id"
            class="mhc-ply"
            :class="{ focus: isFocusRow(p) }"
          >
            <ChampionIcon :champion-id="p.champion_id" :champion-name="p.champion_name" :size="22" />
            <span class="mhc-ply-name" :title="p.summoner_display">{{ truncateName(p.summoner_display) }}</span>
          </div>
        </div>
      </div>

      <button
        type="button"
        class="mhc-toggle"
        :aria-expanded="expanded"
        :title="expanded ? '收起' : '展开详情'"
        @click="toggleExpand"
      >
        <span class="chev" :class="{ open: expanded }">▼</span>
      </button>
    </div>

    <Transition name="mhc-panel-reveal">
    <div v-if="expanded" class="mhc-panel">
      <div class="mhc-tabs" role="tablist">
        <button type="button" role="tab" :aria-selected="expandTab === 'overview'" :class="{ active: expandTab === 'overview' }" @click="expandTab = 'overview'">
          总览
        </button>
        <button type="button" role="tab" :aria-selected="expandTab === 'table'" :class="{ active: expandTab === 'table' }" @click="expandTab = 'table'">
          详尽表格
        </button>
      </div>

      <div v-show="expandTab === 'overview'" class="mhc-overview">
        <section
          v-for="team in teamsOverview"
          :key="team.teamId"
          class="mhc-teamsec"
          :class="{ win: team.win, lose: !team.win }"
        >
          <header class="mhc-teamsec-head">
            <span class="team-title">{{ team.labelWin }} {{ team.sideLabel }}</span>
            <span class="muted">{{ team.kdaStr }}</span>
            <span class="muted">{{ team.goldStr }}</span>
          </header>
          <table class="mhc-ov-table">
            <thead>
              <tr>
                <th class="col-info">召唤师</th>
                <th class="col-kda">KDA</th>
                <th class="col-dmg">伤害</th>
                <th class="col-gold">经济</th>
                <th class="col-items">出装</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="p in team.players"
                :key="p.puuid + '-' + p.champion_id"
                :class="{ hilite: isFocusRow(p) }"
              >
                <td class="col-info">
                  <div class="ov-info">
                    <div class="ov-champ-wrap">
                      <ChampionIcon :champion-id="p.champion_id" :champion-name="p.champion_name" :size="36" :round="false" />
                      <span v-if="champLevel(p._stats) != null" class="ov-lvl">{{ champLevel(p._stats) }}</span>
                    </div>
                    <div class="ov-sp-perk">
                      <div class="ov-spells">
                        <GameSpellIcon :spell-id="p._stats.spell1Id" :size="18" />
                        <GameSpellIcon :spell-id="p._stats.spell2Id" :size="18" />
                      </div>
                      <div v-if="perkRowIds(p._stats).length" class="ov-perks">
                        <GamePerkIcon v-for="pid in perkRowIds(p._stats)" :key="pid" :perk-id="pid" :size="18" />
                      </div>
                    </div>
                    <div class="ov-name" :title="p.summoner_display">{{ p.summoner_display || '—' }}</div>
                  </div>
                </td>
                <td class="col-kda">
                  <div class="ov-kda-main">{{ p.kills }}/{{ p.deaths }}/{{ p.assists }}</div>
                  <div class="muted tiny">{{ formatPct(p.kill_participation) }} · {{ rowKdaRatio(p) }} KDA</div>
                </td>
                <td class="col-dmg">
                  <div class="ov-dmg-num">
                    <span class="dmg-dealt">{{ formatNum(p.total_damage) }}</span>
                    <span class="muted tiny">承伤 {{ formatNum(damageTaken(p._stats)) }}</span>
                  </div>
                  <div class="bar-stack">
                    <div class="bar-track">
                      <div
                        class="bar-fill dealt"
                        :style="{ width: barPct(Number(p.total_damage) || 0, maxDamageDealt) + '%' }"
                      />
                    </div>
                    <div class="bar-track">
                      <div
                        class="bar-fill taken"
                        :style="{ width: barPct(damageTaken(p._stats), maxDamageTaken) + '%' }"
                      />
                    </div>
                  </div>
                </td>
                <td class="col-gold">
                  <div>{{ formatGoldK(p.gold_earned) }}</div>
                  <div class="muted tiny">{{ goldPerMin(p.gold_earned) }} / 分</div>
                </td>
                <td class="col-items">
                  <div class="ov-items">
                    <GameItemIcon v-for="(it, idx) in participantItems(p._stats).slice(0, 6)" :key="'o' + idx" :item-id="it" :size="20" />
                    <GameItemIcon :item-id="participantItems(p._stats)[6]" :size="20" trinket />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <div v-show="expandTab === 'table'" class="mhc-matrix-wrap">
        <div class="mhc-matrix-toolbar">
          <span class="muted tiny">全队对比 · 指标来自入库 stats；缺失字段显示 — · 可横向滑动</span>
        </div>
        <div class="mhc-matrix-scroll">
          <table class="mhc-matrix">
            <thead>
              <tr>
                <th class="mhc-matrix-corner sticky-left">指标</th>
                <th
                  v-for="p in enrichedParticipants"
                  :key="matrixColKey(p)"
                  class="mhc-matrix-phead"
                  :class="{ hilite: isFocusRow(p) }"
                >
                  <div class="mhc-matrix-head-inner">
                    <ChampionIcon
                      :champion-id="p.champion_id"
                      :champion-name="p.champion_name"
                      :size="36"
                      :round="false"
                    />
                    <span class="mhc-matrix-pname" :title="p.summoner_display">{{ truncateName(p.summoner_display, 7) }}</span>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              <template v-for="(grp, gi) in detailMatrixGroups" :key="'g' + gi">
                <tr class="mhc-matrix-section">
                  <td class="sticky-left" :colspan="matrixColspan">{{ grp.title }}</td>
                </tr>
                <tr v-for="(row, ri) in grp.rows" :key="'g' + gi + 'r' + ri">
                  <th class="mhc-matrix-label sticky-left" scope="row">{{ row.label }}</th>
                  <td
                    v-for="p in enrichedParticipants"
                    :key="matrixColKey(p)"
                    class="mhc-matrix-cell num"
                    :class="{ hilite: isFocusRow(p) }"
                  >
                    {{ matrixCellDisplay(p, row, matrixCtx) }}
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </div>
    </div>
    </Transition>
  </article>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import ChampionIcon from './ChampionIcon.vue'
import GameItemIcon from './GameItemIcon.vue'
import GameSpellIcon from './GameSpellIcon.vue'
import GamePerkIcon from './GamePerkIcon.vue'
import { gameModeLabel } from '../utils/gameMode'
import { mapLabel } from '../utils/mapLabels'
import {
  champLevel,
  damageTaken,
  enrichParticipantRow,
  participantItems
} from '../utils/participantStats'
import { DETAIL_MATRIX_GROUPS, matrixCellDisplay } from '../utils/battleDetailMatrix'

const props = defineProps({
  item: {
    type: Object,
    required: true
  }
})

const expanded = ref(false)
const expandTab = ref('overview')

const battle = computed(() => props.item.battle || {})
const isEphemeralBattle = computed(() => Number(battle.value.ephemeral) === 1)
const participants = computed(() => props.item.participants || [])
const focus = computed(() => props.item.focus_participant || null)

const focusRowEnriched = computed(() => enrichParticipantRow(focus.value || {}))
const focusStats = computed(() => focusRowEnriched.value._stats || {})

const focusItemSlots = computed(() => participantItems(focusStats.value))

const focusHasItems = computed(() => {
  if (!focus.value) return false
  return focusItemSlots.value.some((id) => id > 0)
})

const focusHasSpells = computed(() => {
  if (!focus.value) return false
  const s = focusStats.value
  const a = Number(s.spell1Id) || 0
  const b = Number(s.spell2Id) || 0
  return a > 0 && b > 0
})

const focusHasPerks = computed(() => {
  if (!focus.value) return false
  const s = focusStats.value
  const primary = Number(s.perk0) > 0 || Number(s.perkPrimaryStyle) > 0
  const sub = Number(s.perkSubStyle) > 0
  return primary && sub
})

/** 总览 / 表格共用：带解析后的 _stats */
const enrichedParticipants = computed(() => {
  return [...participants.value].map(enrichParticipantRow).sort((a, b) => {
    const ta = Number(a.team_id) - Number(b.team_id)
    if (ta !== 0) return ta
    return Number(a.champion_id) - Number(b.champion_id)
  })
})

const gameDurationSec = computed(() => Math.max(Number(battle.value.game_duration) || 0, 1))

const maxDamageDealt = computed(() => {
  let m = 1
  for (const p of enrichedParticipants.value) {
    const v = Number(p.total_damage) || 0
    if (v > m) m = v
  }
  return m
})

const maxDamageTaken = computed(() => {
  let m = 1
  for (const p of enrichedParticipants.value) {
    const v = damageTaken(p._stats)
    if (v > m) m = v
  }
  return m
})

const detailMatrixGroups = DETAIL_MATRIX_GROUPS

const matrixColspan = computed(() => Math.max(1, enrichedParticipants.value.length + 1))

/** 详尽表格：每分钟金币等依赖对局时长（秒） */
const matrixCtx = computed(() => ({
  gameDurationSec: Number(battle.value.game_duration) || 0
}))

function matrixColKey(p) {
  return `${p.puuid}-${p.champion_id}`
}

const teamsOverview = computed(() => {
  const by = new Map()
  for (const p of enrichedParticipants.value) {
    const t = Number(p.team_id)
    if (!by.has(t)) by.set(t, [])
    by.get(t).push(p)
  }
  const order = [...by.keys()].sort((a, b) => a - b)
  return order.map((teamId) => {
    const players = by.get(teamId) || []
    const win = players.length ? Number(players[0].win) === 1 : false
    let k = 0
    let d = 0
    let a = 0
    let g = 0
    for (const p of players) {
      k += Number(p.kills) || 0
      d += Number(p.deaths) || 0
      a += Number(p.assists) || 0
      g += Number(p.gold_earned) || 0
    }
    return {
      teamId,
      win,
      players,
      kdaStr: `${k} / ${d} / ${a}`,
      goldStr: `${formatGoldK(g)} 金币`,
      labelWin: win ? '胜利' : '失败',
      sideLabel: teamId === 100 ? '蓝队' : teamId === 200 ? '红队' : `队伍 ${teamId}`
    }
  })
})

watch(expanded, (on) => {
  if (on) expandTab.value = 'overview'
})

function toggleExpand() {
  expanded.value = !expanded.value
}

const cardToneClass = computed(() => {
  const f = focus.value
  if (!f) return 'mhc-neutral'
  return Number(f.win) === 1 ? 'mhc-win' : 'mhc-loss'
})

const resultText = computed(() => {
  const f = focus.value
  if (!f) return '战绩'
  return Number(f.win) === 1 ? '胜利' : '失败'
})

const modeText = computed(() => gameModeLabel(battle.value.game_mode))
const mapText = computed(() => mapLabel(battle.value.map_id))

const durationText = computed(() => {
  const sec = Number(battle.value.game_duration) || 0
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${m}:${String(s).padStart(2, '0')}`
})

const gameCreationMs = computed(() => Number(battle.value.game_creation) || 0)

const absoluteTimeFull = computed(() => {
  const ms = gameCreationMs.value
  if (!ms) return '—'
  const d = new Date(ms)
  return d.toLocaleString('zh-CN', { hour12: false })
})

const relativeLabel = computed(() => {
  const ms = gameCreationMs.value
  if (!ms) return '—'
  const diff = Date.now() - ms
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return '刚刚'
  if (mins < 60) return `${mins} 分钟前`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs} 小时前`
  const days = Math.floor(hrs / 24)
  if (days < 30) return `${days} 天前`
  return absoluteTimeFull.value.split(' ')[0] || '较早'
})

const kdaRatio = computed(() => {
  const f = focus.value
  if (!f) return '—'
  const k = Number(f.kills) || 0
  const d = Math.max(Number(f.deaths) || 0, 0.01)
  const a = Number(f.assists) || 0
  return ((k + a) / d).toFixed(2)
})

const kpPercent = computed(() => {
  const f = focus.value
  if (!f) return '—'
  const kp = Number(f.kill_participation)
  if (!Number.isFinite(kp)) return '—'
  return (kp * 100).toFixed(0)
})

const damageShareText = computed(() => {
  const f = focus.value
  const parts = participants.value
  if (!f || !parts.length) return '—'
  const tid = f.team_id
  let sum = 0
  for (const p of parts) {
    if (Number(p.team_id) === Number(tid)) sum += Number(p.total_damage) || 0
  }
  if (sum <= 0) return '—'
  const pct = ((Number(f.total_damage) || 0) / sum) * 100
  return `${pct.toFixed(1)}%`
})

const damageNum = computed(() => {
  const f = focus.value
  if (!f) return '—'
  const n = Number(f.total_damage) || 0
  return n.toLocaleString('zh-CN')
})

const teamBlocks = computed(() => {
  const parts = participants.value
  const by = {}
  for (const p of parts) {
    const t = String(p.team_id)
    if (!by[t]) by[t] = []
    by[t].push(p)
  }
  const keys = Object.keys(by).sort((a, b) => Number(a) - Number(b))
  return keys.map((k) => ({ teamId: Number(k), players: by[k] }))
})

function isFocusRow(p) {
  const f = focus.value
  if (!f || !p) return false
  if (f.puuid && p.puuid && f.puuid === p.puuid) return true
  if (f.user_row_id != null && p.user_row_id === f.user_row_id) return true
  return false
}

function truncateName(s, maxLen = 9) {
  const t = (s || '').trim() || '?'
  const m = Math.max(4, maxLen)
  return t.length > m ? `${t.slice(0, m - 1)}…` : t
}

function formatPct(kp) {
  const n = Number(kp)
  if (!Number.isFinite(n)) return '—'
  return `${(n * 100).toFixed(0)}%`
}

function formatNum(n) {
  const v = Number(n) || 0
  return v.toLocaleString('zh-CN')
}

function formatGoldK(g) {
  const v = Number(g) || 0
  return `${(v / 1000).toFixed(2)} k`
}

function goldPerMin(gold) {
  const min = gameDurationSec.value / 60
  const v = (Number(gold) || 0) / min
  return v.toFixed(1)
}

function rowKdaRatio(p) {
  const k = Number(p.kills) || 0
  const d = Math.max(Number(p.deaths) || 0, 0.01)
  const a = Number(p.assists) || 0
  return ((k + a) / d).toFixed(2)
}

function barPct(value, max) {
  const v = Number(value) || 0
  const m = Number(max) || 1
  return Math.min(100, Math.round((v / m) * 1000) / 10)
}

/** 展开表「符文」列缩小展示：主系基石 + 附属树；其余格子略 */
function perkRowIds(st) {
  if (!st || typeof st !== 'object') return []
  const ids = []
  const p0 = Number(st.perk0)
  const p1 = Number(st.perk1)
  const p2 = Number(st.perk2)
  const p3 = Number(st.perk3)
  const sub = Number(st.perkSubStyle)
  if (p0) ids.push(p0)
  if (p1) ids.push(p1)
  if (p2) ids.push(p2)
  if (p3) ids.push(p3)
  if (sub) ids.push(sub)
  return [...new Set(ids)].slice(0, 4)
}
</script>

<style scoped>
.mhc {
  --tone-strip: rgba(100, 116, 139, 0.36);
  --tone-rim: rgba(100, 116, 139, 0.14);
  --scroll-card-shadow-alpha: 0.14;
  --scroll-reveal-sheen-opacity: 0.74;
  --scroll-reveal-sheen-position: 0% 0%;
  --scroll-reveal-lens-position: 28% 14%;
  position: relative;
  isolation: isolate;
  border-radius: 8px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  border-left: 4px solid var(--tone-strip);
  margin-bottom: 12px;
  overflow: hidden;
  background:
    linear-gradient(148deg, rgba(255, 255, 255, 0.78), rgba(255, 255, 255, 0.28) 45%, rgba(238, 248, 252, 0.56) 78%, rgba(255, 255, 255, 0.68)),
    linear-gradient(34deg, var(--tone-rim), rgba(255, 255, 255, 0) 38%, rgba(166, 132, 55, 0.08));
  box-shadow:
    inset 4px 0 0 var(--tone-strip),
    18px 30px 92px -40px rgba(38, 48, 64, var(--scroll-card-shadow-alpha)),
    -10px 18px 58px -46px rgba(38, 48, 64, 0.09),
    0 4px 16px -10px rgba(31, 47, 69, 0.1),
    0 0 0 1px rgba(31, 47, 69, 0.1),
    var(--glass-highlight, inset 0 1px 0 rgba(255, 255, 255, 0.9));
  backdrop-filter: blur(38px) saturate(1.72) contrast(1.06) brightness(1.03);
  -webkit-backdrop-filter: blur(38px) saturate(1.72) contrast(1.06) brightness(1.03);
  transition:
    border-color 180ms ease,
    box-shadow 180ms ease,
    transform 180ms ease;
}

.mhc::before,
.mhc::after {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  z-index: 0;
}

.mhc::before {
  background:
    radial-gradient(120% 150% at var(--scroll-reveal-lens-position), rgba(255, 255, 255, 0.82), rgba(255, 255, 255, 0.16) 24%, rgba(255, 255, 255, 0) 48%),
    linear-gradient(112deg, rgba(255, 255, 255, 0.82), rgba(255, 255, 255, 0.08) 22%, rgba(255, 255, 255, 0) 34%),
    linear-gradient(286deg, rgba(255, 255, 255, 0) 42%, rgba(255, 255, 255, 0.42) 50%, rgba(255, 255, 255, 0) 60%),
    linear-gradient(34deg, var(--tone-rim), rgba(255, 255, 255, 0) 34%, rgba(255, 255, 255, 0.2));
  mix-blend-mode: screen;
  opacity: var(--scroll-reveal-sheen-opacity);
  background-position: var(--scroll-reveal-sheen-position);
  background-size: 145% 145%;
}

.mhc::after {
  inset: 1px;
  background:
    radial-gradient(92% 160% at var(--scroll-reveal-lens-position), rgba(255, 255, 255, 0.34), rgba(255, 255, 255, 0) 46%),
    linear-gradient(144deg, rgba(255, 255, 255, 0.22), rgba(255, 255, 255, 0) 34%),
    linear-gradient(324deg, rgba(63, 127, 168, 0.06), rgba(255, 255, 255, 0) 42%);
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.48),
    inset 0 18px 30px rgba(255, 255, 255, 0.22),
    inset 0 -18px 28px rgba(63, 127, 168, 0.07);
}

.mhc > * {
  position: relative;
  z-index: 1;
}

.mhc:hover {
  border-color: rgba(255, 255, 255, 0.95);
  box-shadow:
    inset 4px 0 0 var(--tone-strip),
    22px 36px 108px -42px rgba(38, 48, 64, 0.2),
    -12px 22px 68px -50px rgba(38, 48, 64, 0.1),
    0 5px 18px -10px rgba(31, 47, 69, 0.11),
    0 0 0 1px var(--tone-rim),
    var(--glass-highlight, inset 0 1px 0 rgba(255, 255, 255, 0.9));
  transform: translateY(-1px);
}

.mhc-win {
  --tone-strip: rgba(59, 130, 246, 0.58);
  --tone-rim: rgba(59, 130, 246, 0.18);
}

.mhc-loss {
  --tone-strip: rgba(215, 0, 21, 0.46);
  --tone-rim: rgba(215, 0, 21, 0.13);
}

.mhc-neutral {
  --tone-strip: rgba(100, 116, 139, 0.4);
  --tone-rim: rgba(100, 116, 139, 0.14);
}

.mhc-row {
  display: grid;
  grid-template-columns: minmax(140px, 1.35fr) 88px minmax(96px, 1fr) minmax(72px, 0.85fr) minmax(168px, 1.5fr) minmax(160px, 1.5fr) 36px;
  gap: 10px;
  align-items: center;
  padding: 12px 14px;
}

@media (max-width: 900px) {
  .mhc-row {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
  }
  .mhc-toggle {
    align-self: flex-end;
  }
}

.mhc-left {
  display: flex;
  gap: 12px;
  align-items: center;
  min-width: 0;
}

.mhc-build-col {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: center;
  justify-content: center;
}

.mhc-spells-row,
.mhc-perks-row {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: center;
}

.mhc-champ-fallback {
  width: 56px;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--surface-muted, #f5f5f7);
  border-radius: 8px;
}

.mhc-meta {
  min-width: 0;
}

.mhc-result {
  font-weight: 700;
  font-size: 15px;
}

.mhc-mode {
  font-size: 13px;
  margin-top: 2px;
}

.mhc-cache-pill {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 8px;
  font-size: 11px;
  font-weight: 600;
  vertical-align: middle;
  border-radius: 999px;
  background: rgba(191, 106, 2, 0.1);
  color: var(--warning, #bf6a02);
  border: 1px solid rgba(191, 106, 2, 0.24);
}

.mhc-sub {
  font-size: 12px;
  margin-top: 2px;
}

.tiny {
  font-size: 10px;
  line-height: 1.2;
  text-align: center;
}

.kda-line {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.kda-line .deaths {
  color: var(--danger, #d70015);
}

.kda-line .sep {
  color: var(--muted, #6e6e73);
  font-weight: 500;
  margin: 0 2px;
}

.small {
  font-size: 12px;
  margin-top: 4px;
}

.dmg-pct {
  font-weight: 600;
  font-size: 15px;
}

.mhc-items-row {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  align-items: center;
  min-width: 0;
}

.mhc-trinket {
  margin-left: 2px;
}

.mhc-teams {
  display: flex;
  gap: 16px;
  min-width: 0;
}

.mhc-team {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.mhc-ply {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.mhc-ply.focus {
  outline: 1px solid rgba(0, 113, 227, 0.45);
  border-radius: 6px;
  padding: 1px 4px;
}

.mhc-ply-name {
  font-size: 11px;
  color: var(--muted, #6e6e73);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mhc-toggle {
  border: none;
  background: transparent;
  color: var(--muted, #6e6e73);
  padding: 8px;
  cursor: pointer;
  border-radius: 8px;
}

.mhc-toggle:hover {
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  color: var(--accent, #0071e3);
}

.chev {
  display: inline-block;
  transition: transform 0.2s ease;
  font-size: 12px;
}

.chev.open {
  transform: rotate(-180deg);
}

.mhc-panel {
  border-top: 1px solid rgba(52, 67, 86, 0.1);
  padding: 0 0 14px;
  overflow: hidden;
  background:
    linear-gradient(180deg, rgba(248, 251, 254, 0.7), rgba(255, 255, 255, 0.36)),
    rgba(246, 249, 252, 0.5);
  backdrop-filter: blur(24px) saturate(1.35);
  -webkit-backdrop-filter: blur(24px) saturate(1.35);
}

.mhc-panel-reveal-enter-active,
.mhc-panel-reveal-leave-active {
  transition:
    opacity 220ms ease,
    transform 260ms cubic-bezier(0.2, 0.8, 0.2, 1),
    clip-path 260ms cubic-bezier(0.2, 0.8, 0.2, 1);
}

.mhc-panel-reveal-enter-from,
.mhc-panel-reveal-leave-to {
  opacity: 0;
  transform: translateY(-8px) scale(0.992);
  clip-path: inset(0 0 100% 0 round 0 0 8px 8px);
}

.mhc-panel-reveal-enter-to,
.mhc-panel-reveal-leave-from {
  opacity: 1;
  transform: translateY(0) scale(1);
  clip-path: inset(0 0 0 0 round 0 0 8px 8px);
}

.mhc-tabs {
  display: flex;
  gap: 0;
  padding: 0 12px;
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
}

.mhc-tabs button {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--muted, #6e6e73);
  padding: 10px 16px;
  cursor: pointer;
  font-size: 13px;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
}

.mhc-tabs button:hover {
  color: var(--accent, #0071e3);
}

.mhc-tabs button.active {
  color: var(--accent, #0071e3);
  border-bottom-color: var(--accent, #0071e3);
  font-weight: 600;
}

.mhc-overview {
  padding: 12px 14px 0;
}

.mhc-teamsec {
  margin-bottom: 16px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  background:
    linear-gradient(150deg, rgba(255, 255, 255, 0.72), rgba(255, 255, 255, 0.34)),
    rgba(255, 255, 255, 0.5);
  box-shadow:
    0 12px 30px rgba(38, 48, 64, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.74);
  backdrop-filter: blur(22px) saturate(1.35);
  -webkit-backdrop-filter: blur(22px) saturate(1.35);
}

.mhc-teamsec.win {
  box-shadow:
    inset 3px 0 0 rgba(59, 130, 246, 0.55),
    0 12px 30px rgba(38, 48, 64, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.74);
}

.mhc-teamsec.lose {
  box-shadow:
    inset 3px 0 0 rgba(215, 0, 21, 0.22),
    0 12px 30px rgba(38, 48, 64, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.74);
}

.mhc-teamsec-head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: baseline;
  padding: 10px 12px;
  background: rgba(255, 255, 255, 0.38);
  font-size: 13px;
}

.team-title {
  font-weight: 700;
}

.mhc-ov-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.mhc-ov-table th {
  text-align: left;
  padding: 8px 10px;
  color: var(--muted, #6e6e73);
  font-weight: 600;
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  background: rgba(255, 255, 255, 0.42);
}

.mhc-ov-table td {
  padding: 10px;
  vertical-align: middle;
  border-bottom: 1px solid rgba(0, 0, 0, 0.06);
}

.mhc-ov-table tr.hilite td {
  background: rgba(0, 122, 255, 0.09);
}

.col-info {
  min-width: 200px;
}
.col-kda {
  width: 92px;
}
.col-dmg {
  min-width: 140px;
}
.col-gold {
  width: 88px;
}
.col-items {
  min-width: 168px;
}

.ov-info {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.ov-champ-wrap {
  position: relative;
  flex-shrink: 0;
}

.ov-lvl {
  position: absolute;
  right: -2px;
  bottom: -2px;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: 4px;
  background: rgba(29, 29, 31, 0.86);
  color: #fff;
  border: 1px solid rgba(255, 255, 255, 0.55);
  font-size: 10px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}

.ov-sp-perk {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex-shrink: 0;
}

.ov-spells,
.ov-perks {
  display: flex;
  gap: 3px;
}

.ov-name {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  line-height: 1.25;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ov-kda-main {
  font-weight: 600;
}

.ov-dmg-num {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.dmg-dealt {
  color: #b85c00;
  font-weight: 600;
}

.bar-stack {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.bar-track {
  height: 6px;
  border-radius: 3px;
  background: rgba(0, 0, 0, 0.06);
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  border-radius: 3px;
  transform-origin: left center;
  animation: mhcBarFill 420ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
  transition: width 0.2s ease;
}

.bar-fill.dealt {
  background: linear-gradient(90deg, #ea580c, #fb923c);
}

.bar-fill.taken {
  background: linear-gradient(90deg, #2563eb, #60a5fa);
}

@keyframes mhcBarFill {
  from {
    transform: scaleX(0);
    opacity: 0.42;
  }
  to {
    transform: scaleX(1);
    opacity: 1;
  }
}

.ov-items {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
}

.mhc-matrix-wrap {
  padding: 8px 0 0;
}

.mhc-matrix-toolbar {
  padding: 4px 14px 8px;
}

.mhc-matrix-scroll {
  overflow-x: auto;
  padding: 0 14px 12px;
  -webkit-overflow-scrolling: touch;
}

.mhc-matrix {
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12px;
  min-width: max-content;
}

.mhc-matrix-corner {
  width: 132px;
  min-width: 132px;
  text-align: left;
  padding: 10px 12px;
  font-weight: 600;
  color: var(--muted, #6e6e73);
  vertical-align: bottom;
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  background: rgba(255, 255, 255, 0.76);
}

.mhc-matrix-phead {
  padding: 8px 10px 10px;
  text-align: center;
  vertical-align: bottom;
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  min-width: 72px;
  background: rgba(255, 255, 255, 0.76);
}

.mhc-matrix-phead.hilite {
  box-shadow: inset 0 -2px 0 rgba(0, 122, 255, 0.8);
}

.mhc-matrix-head-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.mhc-matrix-pname {
  font-size: 10px;
  color: var(--muted, #6e6e73);
  max-width: 72px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  line-height: 1.2;
}

.mhc-matrix-section td {
  padding: 8px 12px;
  font-weight: 700;
  font-size: 12px;
  color: var(--text, #1d1d1f);
  background: rgba(255, 255, 255, 0.36);
  border-bottom: 1px solid rgba(0, 0, 0, 0.06);
}

.mhc-matrix-label {
  width: 132px;
  min-width: 132px;
  max-width: 132px;
  text-align: left;
  padding: 8px 12px;
  font-weight: 500;
  color: var(--muted, #6e6e73);
  border-bottom: 1px solid rgba(0, 0, 0, 0.06);
  background: rgba(255, 255, 255, 0.76);
}

.mhc-matrix-cell {
  padding: 8px 10px;
  text-align: center;
  white-space: nowrap;
  border-bottom: 1px solid rgba(0, 0, 0, 0.06);
  background: rgba(255, 255, 255, 0.52);
}

.mhc-matrix-cell.num {
  font-variant-numeric: tabular-nums;
}

.mhc-matrix-cell.hilite {
  background: var(--accent-soft, rgba(0, 122, 255, 0.11));
}

.sticky-left {
  position: sticky;
  left: 0;
  z-index: 2;
  box-shadow: 4px 0 8px rgba(0, 0, 0, 0.06);
}

.mhc-matrix-corner.sticky-left {
  z-index: 3;
}
</style>
