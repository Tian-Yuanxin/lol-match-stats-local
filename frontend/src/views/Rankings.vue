<template>
  <div class="rank-page">
    <h1>队内排行榜</h1>
    <div class="card grid">
      <label>玩法筛选</label>
      <select v-model="mode" @change="fetch">
        <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      <label class="muted" style="display: flex; align-items: center; gap: 8px">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局
      </label>
    </div>
    <div class="card">
      <div class="rank-toolbar">
        <button
          v-for="opt in RANK_KINDS"
          :key="opt.value"
          type="button"
          :class="{ muted: kind !== opt.value }"
          :title="opt.hint || undefined"
          @click="kind = opt.value; fetch()"
        >
          {{ opt.label }}
        </button>
      </div>
      <p v-if="kindHint" class="muted rank-hint">{{ kindHint }}</p>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>玩家</th>
            <th>{{ metricColumnLabel }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in rows" :key="r.user_id">
            <td>{{ i + 1 }}</td>
            <td>{{ r.display_name }}</td>
            <td>{{ formatMetricCell(r) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import {
  rankings,
  MODE_OPTIONS,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

/** value 与后端 analysis.rankings / api_rankings 一致 */
const RANK_KINDS = [
  { value: 'winrate', label: '胜率' },
  { value: 'mvp', label: 'MVP' },
  { value: 'kda', label: 'KDA' },
  { value: 'avg_damage', label: '场均伤害' },
  { value: 'avg_gold', label: '场均金钱' },
  { value: 'avg_damage_taken', label: '场均承伤' },
  { value: 'avg_kills', label: '场均击杀' },
  { value: 'avg_deaths', label: '场均死亡' },
  { value: 'avg_assists', label: '场均助攻' }
]

const AVG_KIND_HINT =
  '承伤来自对局 stats_json；若早期记录未存明细，承伤可能为 0。场均死亡榜为「死得少靠前」。'

const kind = ref('winrate')
const mode = ref('all')
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const rows = ref([])

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  fetch()
}

const kindHint = computed(() => {
  if (
    kind.value === 'avg_damage_taken' ||
    kind.value === 'avg_deaths'
  ) {
    return AVG_KIND_HINT
  }
  return ''
})

const metricColumnLabel = computed(() => {
  const k = kind.value
  if (k === 'winrate') return '场次 / 胜率'
  if (k === 'mvp') return 'MVP / 率'
  if (k === 'kda') return '场次 / 场均 KDA'
  const avgMap = {
    avg_damage: '场次 / 场均伤害',
    avg_gold: '场次 / 场均金钱',
    avg_damage_taken: '场次 / 场均承伤',
    avg_kills: '场次 / 场均击杀',
    avg_deaths: '场次 / 场均死亡（少为佳）',
    avg_assists: '场次 / 场均助攻'
  }
  return avgMap[k] || '数据'
})

function formatMetricCell(r) {
  const k = kind.value
  if (k === 'winrate') return `${r.games} / ${r.win_rate}%`
  if (k === 'mvp') return `${r.mvp_count} / ${r.mvp_rate}%`
  if (k === 'kda') return `${r.games} / ${r.avg_kda}`
  if (r.avg_value != null && Number.isFinite(Number(r.avg_value))) {
    return `${r.games} / ${r.avg_value}`
  }
  return '—'
}

async function fetch() {
  const res = await rankings(kind.value, 30, statsQuery({ mode: mode.value }))
  if (res.ok) rows.value = res.data.rows || []
}

useStatsQueryReload(fetch)

onMounted(fetch)
</script>

<style scoped>
.rank-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 10px;
  margin-bottom: 10px;
}

.rank-toolbar button {
  padding: 6px 12px;
  font-size: 13px;
  border-radius: 8px;
}

.rank-hint {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.45;
}

.rank-page table {
  font-size: 14px;
}

.rank-page th,
.rank-page td {
  padding: 8px 10px;
}
</style>
