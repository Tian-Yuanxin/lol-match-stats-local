<template>
  <div class="layout">
    <div class="global-filters card">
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
        仅作用于统计接口（总览、排行榜、个人、开黑、整活等）；时间按本机浏览器时区转为毫秒，与客户端对局时间一致。
      </p>
    </div>
    <nav class="nav">
      <RouterLink to="/">总览</RouterLink>
      <RouterLink to="/users">玩家管理</RouterLink>
      <RouterLink to="/sync">同步战绩</RouterLink>
      <RouterLink to="/personal">个人数据</RouterLink>
      <RouterLink to="/rankings">排行榜</RouterLink>
      <RouterLink to="/heroes">英雄分析</RouterLink>
      <RouterLink to="/party">开黑组合</RouterLink>
      <RouterLink to="/battles">战绩列表</RouterLink>
      <RouterLink to="/fun">整活</RouterLink>
    </nav>
    <RouterView />
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { statsTimeRangeFromStorage, statsTimeRangeToStorage } from './api/http'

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
  const six = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 18, 0, 0, 0)
  if (now.getTime() < six.getTime()) {
    presetToday()
    return
  }
  fromLocal.value = msToDatetimeLocal(six.getTime())
  toLocal.value = msToDatetimeLocal(now.getTime())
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
