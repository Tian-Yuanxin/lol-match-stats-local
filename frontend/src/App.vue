<template>
  <div class="layout">
    <div v-if="!minimalLayout" class="global-filters card">
      <div class="gf-row">
        <span class="gf-label">统计时间</span>
        <input v-model="fromLocal" type="datetime-local" class="gf-dt" step="60" />
        <span class="gf-sep">—</span>
        <input v-model="toLocal" type="datetime-local" class="gf-dt" step="60" />
        <button type="button" class="gf-btn" @click="applyRange">应用</button>
        <button type="button" class="gf-btn ghost" @click="clearRange">清空</button>
      </div>
      <div class="gf-presets">
        <button type="button" class="gf-chip" @click="presetToday">今日</button>
        <button type="button" class="gf-chip" @click="presetTonight">今晚</button>
        <button type="button" class="gf-chip" @click="presetLast24h">最近24小时</button>
      </div>
      <p class="muted gf-hint">
        作用于统计接口与 AI 助手；时间按本机浏览器时区转为毫秒，与客户端对局时间一致。「今晚」：≥ 当日 18:00 为当晚进行中（当日 18:00 至今）；0:00–4:00 仍算昨夜延续（昨 18:00 至今）；4:00–18:00 为昨夜已结束（昨 18:00 至今日 4:00）。
      </p>
    </div>
    <nav v-if="!minimalLayout" class="nav">
      <RouterLink to="/">总览</RouterLink>
      <RouterLink to="/users">玩家管理</RouterLink>
      <RouterLink to="/sync">同步战绩</RouterLink>
      <RouterLink to="/personal">个人数据</RouterLink>
      <RouterLink to="/rankings">排行榜</RouterLink>
      <RouterLink to="/heroes">英雄分析</RouterLink>
      <RouterLink to="/lanes">峡谷分路</RouterLink>
      <RouterLink to="/random-draft">随机开黑</RouterLink>
      <RouterLink to="/party">开黑组合</RouterLink>
      <RouterLink to="/battles">战绩列表</RouterLink>
      <RouterLink to="/fun">整活</RouterLink>
      <RouterLink to="/agent">AI 助手</RouterLink>
    </nav>
    <RouterView />
  </div>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { statsTimeRangeFromStorage, statsTimeRangeToStorage } from './api/http'

const route = useRoute()
const minimalLayout = computed(() => route.meta?.minimalLayout === true)

const fromLocal = ref('')
const toLocal = ref('')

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

function loadRangeInputs() {
  const r = statsTimeRangeFromStorage()
  fromLocal.value = msToDatetimeLocal(r.game_creation_from)
  toLocal.value = msToDatetimeLocal(r.game_creation_to)
}

function applyRange() {
  const f = datetimeLocalToMs(fromLocal.value)
  const t = datetimeLocalToMs(toLocal.value)
  statsTimeRangeToStorage(f, t)
}

function clearRange() {
  statsTimeRangeToStorage(null, null)
  fromLocal.value = ''
  toLocal.value = ''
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

onMounted(loadRangeInputs)
</script>

<style scoped>
.global-filters {
  margin-bottom: 12px;
  padding: 12px 14px;
}
.gf-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
}
.gf-label {
  font-size: 13px;
  color: var(--muted, #8b9cb3);
  margin-right: 4px;
}
.gf-dt {
  min-width: 168px;
}
.gf-sep {
  color: var(--muted, #8b9cb3);
}
.gf-btn {
  padding: 6px 12px;
  font-size: 13px;
}
.gf-btn.ghost {
  background: transparent;
  border-color: var(--border, #2d3a4d);
}
.gf-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
.gf-chip {
  padding: 4px 10px;
  font-size: 12px;
  border-radius: 999px;
  border: 1px solid var(--border, #2d3a4d);
  background: rgba(255, 255, 255, 0.04);
  color: var(--text, #e7ecf3);
  cursor: pointer;
}
.gf-chip:hover {
  border-color: var(--accent, #c89b3c);
}
.gf-hint {
  margin: 10px 0 0;
  font-size: 12px;
}
</style>
