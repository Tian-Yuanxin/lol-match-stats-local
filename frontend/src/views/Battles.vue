<template>
  <div ref="viewEl" class="battles-view">
    <h1>全部战绩列表</h1>
    <p class="muted intro" data-reveal>
      卡片布局对齐客户端/Akari 信息层级；召唤师技能、符文、装备需在二期同步入库。可选「焦点玩家」以高亮其在每局的战绩。
    </p>

    <div class="card toolbar" data-reveal>
      <label>玩法筛选</label>
      <select v-model="mode" @change="onFilterChange">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label>焦点玩家（可选）</label>
      <select v-model="focusSelection" @change="onFilterChange">
        <option value="">未指定（每局显示首个已绑定参与者）</option>
        <option v-for="u in users" :key="u.id" :value="String(u.id)">{{ userLabel(u) }}</option>
      </select>
      <label>每页条数</label>
      <select v-model.number="limit" @change="onFilterChange">
        <option :value="15">15</option>
        <option :value="20">20</option>
        <option :value="25">25</option>
        <option :value="30">30</option>
      </select>
      <button type="button" :disabled="loading" @click="reload">刷新</button>
    </div>

    <p v-if="error" class="err" data-reveal>{{ error }}</p>

    <div v-if="loading && !items.length" class="muted" data-reveal>加载中…</div>

    <div v-else class="card-list">
      <BattleHistoryCard
        v-for="row in items"
        :key="row.battle.game_id"
        :item="row"
        :style="{ '--reveal-delay': '0ms' }"
        data-reveal="slide-right"
      />
    </div>

    <div v-if="items.length" class="pager card" data-reveal>
      <button type="button" :disabled="page <= 1 || loading" @click="goPrev">上一页</button>
      <span class="muted pager-info">第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 局</span>
      <button type="button" :disabled="page >= totalPages || loading" @click="goNext">下一页</button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { battlesRich, listUsers, MODE_OPTIONS, statsQuery } from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'
import { useScrollReveal } from '../composables/useScrollReveal'
import BattleHistoryCard from '../components/BattleHistoryCard.vue'

const viewEl = ref(null)
const mode = ref('all')
const users = ref([])
const focusSelection = ref('')
const page = ref(1)
const limit = ref(20)
const total = ref(0)
const items = ref([])
const loading = ref(false)
const error = ref('')
const { refreshReveal } = useScrollReveal(viewEl)

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / limit.value)))

const focusUserId = computed(() => {
  const s = focusSelection.value
  if (!s) return undefined
  const n = Number(s)
  return Number.isFinite(n) ? n : undefined
})

function userLabel(u) {
  if (u.game_name && u.tag_line) return `${u.game_name}#${u.tag_line}`
  return `${u.display_name}（id ${u.id}）`
}

async function refreshUsers() {
  try {
    const res = await listUsers()
    if (res.ok) users.value = res.data || []
  } catch {
    users.value = []
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await battlesRich(
      page.value,
      limit.value,
      focusUserId.value,
      statsQuery({ mode: mode.value })
    )
    if (!res.ok) {
      error.value = res.error || '加载失败'
      items.value = []
      return
    }
    const d = res.data || {}
    items.value = d.items || []
    total.value = d.total || 0
  } catch (e) {
    error.value = String(e.message || e)
    items.value = []
  } finally {
    loading.value = false
    await refreshReveal()
  }
}

function reload() {
  page.value = 1
  load()
}

function onFilterChange() {
  page.value = 1
  load()
}

function goPrev() {
  if (page.value <= 1) return
  page.value -= 1
  load()
}

function goNext() {
  if (page.value >= totalPages.value) return
  page.value += 1
  load()
}

useStatsQueryReload(load)

onMounted(async () => {
  await refreshUsers()
  await load()
})
</script>

<style scoped>
.battles-view {
  max-width: 1180px;
  margin: 0 auto;
}

.intro {
  margin: 0 0 14px;
  line-height: 1.45;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar label {
  font-size: 13px;
  color: var(--muted, #6e6e73);
}

.card-list {
  margin-bottom: 16px;
  overflow-x: clip;
}

.pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.pager-info {
  flex: 1;
  min-width: 200px;
}

.err {
  color: #f87171;
  margin-bottom: 12px;
}
</style>
