<template>
  <div class="layout" :class="{ 'layout-minimal': minimalLayout }">
    <div v-if="needsActor" class="login-gate">
      <div class="card login-card">
        <h1>选择使用者</h1>
        <p class="muted">从玩家管理中已添加的玩家里选择一个，用于区分日志和评论。</p>
        <div class="login-row">
          <select
            v-model.number="selectedActorUserId"
            class="login-input"
            autofocus
            @keyup.enter="saveActor"
          >
            <option :value="0" disabled>{{ actorUsers.length ? '选择已添加玩家' : '暂无已添加玩家' }}</option>
            <option v-for="user in actorUsers" :key="user.id" :value="Number(user.id)">
              {{ userOptionLabel(user) }}
            </option>
          </select>
          <button type="button" :disabled="!selectedActorUserId" @click="saveActor">进入</button>
        </div>
        <RouterLink class="login-users-link" to="/users">去玩家管理添加玩家</RouterLink>
      </div>
    </div>

    <div v-if="false && needsActor" class="login-gate">
      <div class="card login-card">
        <h1>填写使用者</h1>
        <p class="muted">用于区分日志记录，不需要密码。</p>
        <div class="login-row">
          <input
            v-model="actorDraft"
            class="login-input"
            type="text"
            maxlength="80"
            placeholder="输入你的名字"
            autofocus
            @keyup.enter="saveActor"
          />
          <button type="button" :disabled="!actorDraft.trim()" @click="saveActor">进入</button>
        </div>
      </div>
    </div>

    <RouterView v-else-if="minimalLayout" />

    <div v-else class="app-shell">
      <aside class="app-sidebar card">
        <div class="sidebar-chrome" aria-hidden="true">
          <span></span>
          <span></span>
          <span></span>
        </div>
        <div class="sidebar-brand">
          <div class="brand-mark">LOL</div>
          <div>
            <div class="brand-title">开黑控制台</div>
            <div class="brand-subtitle">{{ currentActor || '未选择使用者' }}</div>
          </div>
        </div>
        <nav class="nav" aria-label="主导航">
          <div v-for="group in navGroups" :key="group.label" class="nav-group">
            <div class="nav-group-label">{{ group.label }}</div>
            <RouterLink v-for="item in group.items" :key="item.to" :to="item.to">
              <span class="nav-dot"></span>
              <span>{{ item.label }}</span>
            </RouterLink>
          </div>
        </nav>
      </aside>

      <main class="app-main">
        <header class="app-topbar card">
          <div class="topbar-context">
            <span class="topbar-eyebrow">统计工作区</span>
            <strong>{{ routeTitle }}</strong>
          </div>

          <div class="topbar-controls">
            <div class="motion-control" role="group" aria-label="动效设置">
              <span class="motion-label">动效</span>
              <button
                v-for="option in motionOptions"
                :key="option.value"
                type="button"
                class="motion-option"
                :class="{ active: motionMode === option.value }"
                :aria-pressed="motionMode === option.value"
                @click="setMotionMode(option.value)"
              >
                {{ option.label }}
              </button>
            </div>

            <div class="time-control">
              <button type="button" class="range-pill" @click="timePanelOpen = !timePanelOpen">
                <span>统计时间</span>
                <strong>{{ rangeLabel }}</strong>
              </button>
              <Transition name="popover">
                <div v-if="timePanelOpen" class="time-panel">
                  <div class="gf-row">
                    <label>
                      <span>开始</span>
                      <input v-model="fromLocal" type="datetime-local" class="gf-dt" step="60" />
                    </label>
                    <label>
                      <span>结束</span>
                      <input v-model="toLocal" type="datetime-local" class="gf-dt" step="60" />
                    </label>
                  </div>
                  <div class="gf-actions">
                    <button type="button" class="gf-btn" @click="applyRange">应用</button>
                    <button type="button" class="gf-btn ghost" @click="clearRange">清空</button>
                  </div>
                  <div class="gf-presets">
                    <button type="button" class="gf-chip" @click="presetToday">今日</button>
                    <button type="button" class="gf-chip" @click="presetTonight">今晚</button>
                    <button type="button" class="gf-chip" @click="presetLast24h">最近24小时</button>
                  </div>
                  <p class="muted gf-hint">
                    时间按本机浏览器时区转换为毫秒；“今晚”以 18:00 为起点，凌晨 0:00-4:00 仍算昨晚延续。
                  </p>
                </div>
              </Transition>
            </div>

            <div class="actor-control">
              <button type="button" class="actor-chip" @click="actorPanelOpen = !actorPanelOpen">
                <span>使用者</span>
                <strong>{{ currentActor || '未选择' }}</strong>
              </button>
              <Transition name="popover">
                <div v-if="actorPanelOpen" class="actor-panel">
                  <select v-model.number="selectedActorUserId" class="identity-input" @keyup.enter="saveActor">
                    <option :value="0" disabled>{{ actorUsers.length ? '选择已添加玩家' : '暂无已添加玩家' }}</option>
                    <option v-for="user in actorUsers" :key="user.id" :value="Number(user.id)">
                      {{ userOptionLabel(user) }}
                    </option>
                  </select>
                  <input
                    v-if="false"
                    v-model="actorDraft"
                    class="identity-input"
                    type="text"
                    maxlength="80"
                    placeholder="输入你的名字"
                    @keyup.enter="saveActor"
                  />
                  <div class="actor-actions">
                    <button type="button" class="identity-btn" @click="saveActor">保存</button>
                    <button v-if="currentActor" type="button" class="identity-btn ghost" @click="clearActor">退出</button>
                  </div>
                </div>
              </Transition>
            </div>
          </div>
        </header>

        <RouterView />
      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  createActivityLog,
  getCurrentActor,
  getCurrentActorUserId,
  listUsers,
  setCurrentActorIdentity,
  statsTimeRangeFromStorage,
  statsTimeRangeToStorage
} from './api/http'

const MOTION_MODE_KEY = 'lol_stats_motion_mode'
const motionOptions = [
  { value: 'system', label: '跟随' },
  { value: 'on', label: '开启' },
  { value: 'off', label: '关闭' }
]

function normalizeMotionMode(mode) {
  return motionOptions.some((option) => option.value === mode) ? mode : 'system'
}

function readMotionMode() {
  try {
    const urlMode = new URLSearchParams(window.location.search).get('motion')
    if (motionOptions.some((option) => option.value === urlMode)) {
      localStorage.setItem(MOTION_MODE_KEY, urlMode)
      return urlMode
    }
    return normalizeMotionMode(localStorage.getItem(MOTION_MODE_KEY))
  } catch {
    return 'system'
  }
}

function applyMotionMode(mode) {
  try {
    document.documentElement.dataset.motion = normalizeMotionMode(mode)
  } catch {
    /* ignore */
  }
}

const navGroups = [
  {
    label: '数据',
    items: [
      { to: '/me', label: '个人主页' },
      { to: '/', label: '总览' },
      { to: '/personal', label: '个人数据' },
      { to: '/rankings', label: '排行榜' },
      { to: '/heroes', label: '英雄分析' },
      { to: '/lanes', label: '峡谷分路' },
      { to: '/battles', label: '战绩列表' }
    ]
  },
  {
    label: '开黑',
    items: [
      { to: '/random-draft', label: '随机开黑' },
      { to: '/party', label: '开黑组合' },
      { to: '/fun', label: '整活' },
      { to: '/night-report', label: '今晚报告' }
    ]
  },
  {
    label: '系统',
    items: [
      { to: '/users', label: '玩家管理' },
      { to: '/sync', label: '同步战绩' },
      { to: '/agent', label: 'AI 助手' },
      { to: '/logs', label: '日志' }
    ]
  }
]

const route = useRoute()
const router = useRouter()
const minimalLayout = computed(() => route.meta?.minimalLayout === true)
const routeTitle = computed(() => {
  if (route.name === 'night-report-share') return '今晚报告'
  const item = navGroups.flatMap((group) => group.items).find((nav) => nav.to === route.path)
  return item?.label || '开黑控制台'
})

const fromLocal = ref('')
const toLocal = ref('')
const timePanelOpen = ref(false)
const actorPanelOpen = ref(false)
const currentActorUserId = ref(getCurrentActorUserId())
const currentActor = ref(currentActorUserId.value ? getCurrentActor() : '')
const actorDraft = ref(currentActor.value)
const actorUsers = ref([])
const selectedActorUserId = ref(currentActorUserId.value || 0)
const motionMode = ref(readMotionMode())
const needsActor = computed(() => !currentActorUserId.value && route.meta?.allowAnonymous !== true)

applyMotionMode(motionMode.value)

const rangeLabel = computed(() => {
  if (!fromLocal.value && !toLocal.value) return '全部时间'
  if (fromLocal.value && toLocal.value) return `${shortDateTime(fromLocal.value)} 至 ${shortDateTime(toLocal.value)}`
  if (fromLocal.value) return `${shortDateTime(fromLocal.value)} 之后`
  return `${shortDateTime(toLocal.value)} 之前`
})

function pad(n) {
  return String(n).padStart(2, '0')
}

function msToDatetimeLocal(ms) {
  if (ms == null || !Number.isFinite(ms)) return ''
  const d = new Date(ms)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function datetimeLocalToMs(s) {
  if (!s || !String(s).trim()) return null
  const t = new Date(s).getTime()
  return Number.isFinite(t) ? t : null
}

function shortDateTime(s) {
  const t = datetimeLocalToMs(s)
  if (t == null) return '未设置'
  const d = new Date(t)
  return `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function loadRangeInputs() {
  const r = statsTimeRangeFromStorage()
  fromLocal.value = msToDatetimeLocal(r.game_creation_from)
  toLocal.value = msToDatetimeLocal(r.game_creation_to)
}

function applyRange() {
  const f = datetimeLocalToMs(fromLocal.value)
  const t = datetimeLocalToMs(toLocal.value)
  statsTimeRangeToStorage(f, t)
  timePanelOpen.value = false
}

function clearRange() {
  statsTimeRangeToStorage(null, null)
  fromLocal.value = ''
  toLocal.value = ''
  timePanelOpen.value = false
}

function findActorUser(userId) {
  const id = Number(userId || 0)
  return actorUsers.value.find((user) => Number(user.id) === id) || null
}

function userOptionLabel(user) {
  const person = user?.person_name || user?.display_name || '未命名'
  const game = [user?.game_name || user?.summoner_name || '', user?.tag_line ? `#${user.tag_line}` : ''].join('').trim()
  return game ? `${person} · ${game}` : person
}

function applyActorIdentity(user) {
  const identity = setCurrentActorIdentity(user)
  currentActorUserId.value = identity.user_id
  currentActor.value = identity.actor
  actorDraft.value = identity.actor
  selectedActorUserId.value = identity.user_id || 0
  return identity
}

async function loadActorUsers() {
  try {
    const res = await listUsers()
    actorUsers.value = res.ok ? res.data || [] : []
    const current = currentActorUserId.value ? findActorUser(currentActorUserId.value) : null
    if (current) applyActorIdentity(current)
  } catch {
    actorUsers.value = []
  }
}

async function saveActor() {
  const user = findActorUser(selectedActorUserId.value)
  if (!user) return
  const shouldEnterPersonalHome = needsActor.value || route.path === '/'
  const identity = applyActorIdentity(user)
  actorPanelOpen.value = false
  if (!identity.actor) return
  try {
    await createActivityLog({ action: 'login', detail: { actor: identity.actor, user_id: identity.user_id } })
  } catch {
    /* ignore */
  }
  if (shouldEnterPersonalHome) {
    router.push('/me').catch(() => {})
  }
}

async function clearActor() {
  const actor = currentActor.value
  const userId = currentActorUserId.value
  try {
    if (actor) await createActivityLog({ action: 'logout', detail: { actor, user_id: userId } })
  } catch {
    /* ignore */
  }
  applyActorIdentity(null)
  actorPanelOpen.value = false
}

function setMotionMode(mode) {
  const nextMode = normalizeMotionMode(mode)
  motionMode.value = nextMode
  try {
    localStorage.setItem(MOTION_MODE_KEY, nextMode)
  } catch {
    /* ignore */
  }
  applyMotionMode(nextMode)
  window.dispatchEvent(new CustomEvent('lol-stats-motion-changed', { detail: { mode: nextMode } }))
}

function presetToday() {
  const now = new Date()
  const s = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0, 0)
  fromLocal.value = msToDatetimeLocal(s.getTime())
  toLocal.value = msToDatetimeLocal(now.getTime())
  applyRange()
}

function presetTonight() {
  const now = new Date()
  const y = now.getFullYear()
  const m = now.getMonth()
  const d = now.getDate()
  const t = now.getTime()
  const todayStart = new Date(y, m, d, 0, 0, 0, 0)
  const todayFour = new Date(y, m, d, 4, 0, 0, 0)
  const todayEighteen = new Date(y, m, d, 18, 0, 0, 0)
  const yesterdayEighteen = new Date(y, m, d - 1, 18, 0, 0, 0)

  let fromMs
  let toMs
  if (t >= todayStart.getTime() && t < todayFour.getTime()) {
    fromMs = yesterdayEighteen.getTime()
    toMs = t
  } else if (t >= todayFour.getTime() && t < todayEighteen.getTime()) {
    fromMs = yesterdayEighteen.getTime()
    toMs = todayFour.getTime()
  } else {
    fromMs = todayEighteen.getTime()
    toMs = t
  }

  fromLocal.value = msToDatetimeLocal(fromMs)
  toLocal.value = msToDatetimeLocal(toMs)
  applyRange()
}

function presetLast24h() {
  const now = Date.now()
  fromLocal.value = msToDatetimeLocal(now - 24 * 3600 * 1000)
  toLocal.value = msToDatetimeLocal(now)
  applyRange()
}

onMounted(() => {
  loadRangeInputs()
  loadActorUsers()
})
</script>

<style scoped>
.layout {
  max-width: none;
  min-height: 100vh;
  padding: 0;
}

.layout-minimal {
  max-width: 1240px;
  margin: 0 auto;
  padding: 16px 18px 48px;
}

.app-shell {
  display: grid;
  grid-template-columns: 236px minmax(0, 1fr);
  gap: 18px;
  min-height: 100vh;
  padding: 18px;
}

.app-sidebar {
  position: sticky;
  top: 18px;
  align-self: start;
  height: calc(100vh - 36px);
  margin: 0;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  animation: panelMount 420ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.app-sidebar.card,
.app-topbar.card {
  background: var(--glass-bg-strong, rgba(255, 255, 255, 0.72));
  border-color: rgba(255, 255, 255, 0.9);
  box-shadow:
    0 28px 82px rgba(38, 48, 64, 0.2),
    0 0 0 1px rgba(31, 47, 69, 0.13),
    inset 0 1px 0 rgba(255, 255, 255, 0.98),
    inset 0 -1px 0 rgba(59, 94, 126, 0.11),
    inset 1px 0 0 rgba(255, 255, 255, 0.48);
  backdrop-filter: blur(52px) saturate(1.95) contrast(1.08) brightness(1.04);
  -webkit-backdrop-filter: blur(52px) saturate(1.95) contrast(1.08) brightness(1.04);
}

.sidebar-chrome {
  display: flex;
  gap: 7px;
  padding: 2px 2px 0;
}

.sidebar-chrome span {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: rgba(106, 113, 122, 0.28);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.75);
}

.sidebar-chrome span:nth-child(1) {
  background: rgba(255, 95, 86, 0.58);
}

.sidebar-chrome span:nth-child(2) {
  background: rgba(255, 189, 46, 0.58);
}

.sidebar-chrome span:nth-child(3) {
  background: rgba(39, 201, 63, 0.52);
}

.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 4px 10px;
  border-bottom: 1px solid rgba(52, 67, 86, 0.1);
}

.brand-mark {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  color: var(--button-ink, #245b86);
  font-weight: 800;
  letter-spacing: 0.02em;
  background: var(--button-glass, rgba(255, 255, 255, 0.64));
  border: 1px solid rgba(63, 127, 168, 0.2);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}

.brand-title {
  font-size: 15px;
  font-weight: 700;
}

.brand-subtitle {
  margin-top: 2px;
  color: var(--muted, #6e6e73);
  font-size: 12px;
}

.app-sidebar .nav {
  position: static;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 0;
  margin: 0;
  overflow: visible;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}

.app-sidebar .nav::before {
  display: none;
}

.nav-group {
  display: grid;
  gap: 4px;
}

.nav-group-label {
  padding: 0 10px 4px;
  color: rgba(61, 70, 82, 0.58);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.app-sidebar .nav a {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  min-height: 34px;
  padding: 8px 10px;
  border-radius: 8px;
  background: transparent;
  border: 1px solid transparent;
  color: var(--text, #1d1d1f);
  transition:
    background 160ms ease,
    border-color 160ms ease,
    color 160ms ease,
    transform 160ms ease;
}

.app-sidebar .nav a:hover {
  background: rgba(255, 255, 255, 0.42);
  color: var(--button-ink, #245b86);
  transform: translateX(2px);
}

.app-sidebar .nav a.router-link-active {
  background: var(--button-glass, rgba(255, 255, 255, 0.64));
  color: var(--button-ink, #245b86);
  border-color: rgba(63, 127, 168, 0.2);
}

.nav-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: rgba(106, 113, 122, 0.28);
  flex: 0 0 auto;
  transition: background 160ms ease, transform 160ms ease;
}

.router-link-active .nav-dot {
  background: var(--button-ink, #245b86);
  transform: scale(1.35);
}

.app-main {
  min-width: 0;
  max-width: 1180px;
  width: 100%;
  margin: 0 auto;
  padding-bottom: 48px;
}

.app-topbar {
  position: sticky;
  top: 18px;
  z-index: 18;
  overflow: visible;
  margin-bottom: 18px;
  padding: 10px 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
  animation: panelMount 420ms 80ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.topbar-context {
  min-width: 142px;
}

.topbar-eyebrow {
  display: block;
  margin-bottom: 2px;
  color: var(--muted, #6e6e73);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.topbar-context strong {
  font-size: 16px;
}

.topbar-controls {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.time-control,
.actor-control,
.motion-control {
  position: relative;
}

.motion-control {
  min-height: 38px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 4px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.78);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.76), rgba(255, 255, 255, 0.28) 48%, rgba(225, 241, 249, 0.55)),
    linear-gradient(36deg, rgba(63, 127, 168, 0.11), rgba(255, 255, 255, 0) 54%, rgba(166, 132, 55, 0.09));
  box-shadow:
    0 10px 24px rgba(38, 48, 64, 0.1),
    inset 0 1px 0 rgba(255, 255, 255, 0.92),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
  backdrop-filter: blur(30px) saturate(1.65) contrast(1.05);
  -webkit-backdrop-filter: blur(30px) saturate(1.65) contrast(1.05);
}

.motion-label {
  padding: 0 7px 0 8px;
  color: var(--muted, #6e6e73);
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.motion-option {
  min-height: 28px;
  padding: 4px 9px;
  border-radius: 999px;
  border-color: transparent;
  background: transparent;
  color: var(--muted, #6e6e73);
  font-size: 12px;
  font-weight: 700;
  box-shadow: none;
}

.motion-option:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.5);
  border-color: transparent;
  color: var(--button-ink, #245b86);
  transform: none;
}

.motion-option.active {
  background: var(--button-glass, rgba(255, 255, 255, 0.64));
  color: var(--button-ink, #245b86);
  box-shadow:
    0 8px 18px rgba(38, 48, 64, 0.14),
    0 0 0 1px rgba(255, 255, 255, 0.58),
    inset 0 1px 0 rgba(255, 255, 255, 0.94),
    inset 0 -1px 0 rgba(0, 74, 150, 0.08);
}

.range-pill,
.actor-chip {
  min-height: 38px;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 11px;
  border-radius: 999px;
  white-space: nowrap;
}

.range-pill span,
.actor-chip span {
  color: var(--muted, #6e6e73);
  font-size: 12px;
  font-weight: 600;
}

.range-pill strong,
.actor-chip strong {
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--button-ink, #245b86);
  font-size: 13px;
}

.time-panel,
.actor-panel {
  position: absolute;
  top: calc(100% + 10px);
  right: 0;
  z-index: 28;
  width: min(440px, calc(100vw - 36px));
  padding: 14px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.78));
  border-radius: 8px;
  background: var(--glass-bg-strong, rgba(255, 255, 255, 0.86));
  box-shadow:
    0 22px 60px rgba(38, 48, 64, 0.18),
    inset 0 1px 0 rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(36px) saturate(1.55);
  -webkit-backdrop-filter: blur(36px) saturate(1.55);
  transform-origin: top right;
}

.actor-panel {
  width: min(320px, calc(100vw - 36px));
}

.gf-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.gf-row label {
  display: grid;
  gap: 6px;
  color: var(--muted, #6e6e73);
  font-size: 12px;
}

.gf-dt,
.identity-input {
  width: 100%;
}

.gf-actions,
.actor-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}

.gf-btn,
.identity-btn {
  padding: 6px 12px;
  font-size: 13px;
}

.gf-btn.ghost,
.identity-btn.ghost {
  background: rgba(255, 255, 255, 0.46);
  color: var(--button-ink, #245b86);
  border-color: rgba(63, 127, 168, 0.22);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.7);
}

.gf-btn.ghost:hover:not(:disabled),
.identity-btn.ghost:hover:not(:disabled) {
  background: var(--accent-soft, rgba(63, 127, 168, 0.11));
  color: var(--button-ink, #245b86);
}

.gf-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid rgba(52, 67, 86, 0.1);
}

.gf-chip {
  padding: 5px 11px;
  font-size: 12px;
  border-radius: 999px;
  border: 1px solid var(--border, rgba(0, 0, 0, 0.1));
  background: rgba(255, 255, 255, 0.52);
  color: var(--text, #1d1d1f);
  cursor: pointer;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.72);
}

.gf-chip:hover {
  border-color: rgba(63, 127, 168, 0.3);
  background: var(--accent-soft, rgba(63, 127, 168, 0.11));
  color: var(--button-ink, #245b86);
}

.gf-hint {
  margin: 10px 0 0;
  font-size: 12px;
}

.login-gate {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 18px;
}

.login-card {
  width: min(420px, 100%);
}

.login-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.login-input {
  flex: 1 1 220px;
}

.login-users-link {
  display: inline-flex;
  margin-top: 12px;
  color: var(--button-ink, #245b86);
  font-size: 13px;
  font-weight: 800;
}

.popover-enter-active,
.popover-leave-active {
  transition:
    opacity 180ms ease,
    transform 180ms cubic-bezier(0.2, 0.8, 0.2, 1),
    filter 180ms ease;
}

.popover-enter-from,
.popover-leave-to {
  opacity: 0;
  transform: translateY(-6px) scale(0.98);
  filter: blur(3px);
}

@keyframes panelMount {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 980px) {
  .app-shell {
    display: block;
    padding: 12px;
  }

  .app-sidebar,
  .app-topbar {
    position: static;
    height: auto;
    margin-bottom: 12px;
  }

  .app-sidebar .nav {
    flex-direction: row;
    flex-wrap: nowrap;
    gap: 8px;
    overflow-x: auto;
    padding-bottom: 6px;
    scrollbar-width: none;
  }

  .app-sidebar .nav::-webkit-scrollbar {
    display: none;
  }

  .nav-group {
    display: flex;
    gap: 8px;
    flex: 0 0 auto;
  }

  .nav-group-label {
    display: none;
  }

  .app-sidebar .nav a {
    width: auto;
    flex: 0 0 auto;
    font-size: 14px;
  }

  .app-sidebar .nav a:hover {
    transform: translateY(-1px);
  }

  .app-topbar {
    align-items: stretch;
    flex-direction: column;
  }

  .topbar-controls {
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .range-pill strong {
    max-width: 180px;
  }

  .time-panel,
  .actor-panel {
    left: 0;
    right: auto;
  }
}

@media (max-width: 560px) {
  .gf-row {
    grid-template-columns: 1fr;
  }

  .range-pill,
  .actor-chip {
    width: 100%;
    justify-content: space-between;
  }

  .time-control,
  .actor-control {
    width: 100%;
  }
}
</style>
