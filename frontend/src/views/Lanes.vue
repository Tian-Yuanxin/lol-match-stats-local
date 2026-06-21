<template>
  <div class="lanes-page">
    <h1>峡谷分路统计</h1>
    <p class="muted lanes-lead">
      仅统计<strong>召唤师峡谷</strong>对局；分路来自客户端/API 的 individualPosition。大乱斗、斗魂等不参与。
    </p>

    <div class="card grid lanes-toolbar">
      <label>
        分路最少场次
        <input v-model.number="minGames" class="lanes-num" type="number" min="1" max="99" @change="fetch" />
      </label>
      <label class="muted lanes-check">
        <input v-model="includeCacheStats" type="checkbox" @change="onCacheToggle" />
        统计包含会话缓存局
      </label>
      <button type="button" @click="fetch">刷新</button>
    </div>

    <p v-if="payload.message" class="muted">{{ payload.message }}</p>
    <p v-if="payload.note" class="muted lanes-note">{{ payload.note }}</p>
    <p v-if="payload.mvp_note && !payload.rating_data_reliable" class="muted lanes-note">{{ payload.mvp_note }}</p>

    <section v-if="payload.lane_leaders?.length" class="card">
      <h2>各分路胜率最高（≥{{ minGames }} 场）</h2>
      <table class="lanes-table">
        <thead>
          <tr>
            <th>分路</th>
            <th>玩家</th>
            <th>场次</th>
            <th>胜率</th>
            <th>场均 KDA</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in payload.lane_leaders" :key="r.lane">
            <td>{{ r.lane }}</td>
            <td>{{ r.display_name }}</td>
            <td>{{ r.games }}</td>
            <td><strong>{{ r.win_rate }}%</strong></td>
            <td>{{ r.avg_kda }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-for="p in payload.players" :key="p.user_id" class="card lane-player-card">
      <div class="lane-player-head">
        <h2>{{ p.display_name }}</h2>
        <span class="muted">峡谷 {{ p.total_sr_games }} 场</span>
        <span v-if="p.best_lane" class="lane-best">
          擅长分路：<strong>{{ p.best_lane }}</strong>
          {{ p.best_lane_win_rate }}%（{{ p.best_lane_games }} 场 · KDA {{ p.best_lane_avg_kda }}）
        </span>
        <span v-else class="muted">暂无达到 {{ minGames }} 场的分路样本</span>
      </div>
      <table v-if="p.lanes?.length" class="lanes-table">
        <thead>
          <tr>
            <th>分路</th>
            <th>场次</th>
            <th>胜 / 负</th>
            <th>胜率</th>
            <th>场均 KDA</th>
            <th>场均评分</th>
            <th>MVP 率</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in p.lanes"
            :key="row.lane"
            :class="{ 'row-highlight': p.best_lane && row.lane === p.best_lane }"
          >
            <td>{{ row.lane }}</td>
            <td>{{ row.games }}</td>
            <td>{{ row.wins }} / {{ row.losses }}</td>
            <td>{{ row.win_rate }}%</td>
            <td>{{ row.avg_kda }}</td>
            <td>{{ row.avg_score }}</td>
            <td>{{ row.mvp_rate }}%</td>
          </tr>
        </tbody>
      </table>
    </section>

    <p v-if="!loading && !payload.players?.length && !payload.message" class="muted">暂无绑定玩家或峡谷样本不足</p>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import {
  lanePerformance,
  statsIncludeEphemeralFromStorage,
  statsIncludeEphemeralToStorage,
  statsQuery
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'

const minGames = ref(3)
const includeCacheStats = ref(statsIncludeEphemeralFromStorage())
const loading = ref(false)
const payload = ref({ players: [], lane_leaders: [] })

function onCacheToggle() {
  statsIncludeEphemeralToStorage(includeCacheStats.value)
  fetch()
}

async function fetch() {
  loading.value = true
  try {
    const res = await lanePerformance(
      statsQuery({ min_games_per_lane: minGames.value, min_games: minGames.value })
    )
    if (res.ok) payload.value = res.data || {}
    else payload.value = { players: [], lane_leaders: [], message: res.error || '加载失败' }
  } catch (e) {
    payload.value = { players: [], lane_leaders: [], message: String(e.message || e) }
  } finally {
    loading.value = false
  }
}

useStatsQueryReload(fetch)

onMounted(fetch)
</script>

<style scoped>
.lanes-lead {
  margin: 0 0 12px;
  line-height: 1.5;
}

.lanes-toolbar {
  align-items: center;
  gap: 12px 16px;
}

.lanes-num {
  width: 56px;
  margin-left: 6px;
}

.lanes-check {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lanes-note {
  margin-bottom: 12px;
  font-size: 13px;
}

.lane-player-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 16px;
  margin-bottom: 10px;
}

.lane-player-head h2 {
  margin: 0;
  font-size: 1.1rem;
}

.lane-best {
  font-size: 14px;
}

.lanes-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}

.lanes-table th,
.lanes-table td {
  padding: 8px 10px;
  text-align: left;
  border-bottom: 1px solid var(--border, rgba(0, 0, 0, 0.1));
}

.lanes-table th {
  color: var(--muted, #6e6e73);
  font-weight: 600;
}

.row-highlight td {
  background: rgba(0, 113, 227, 0.06);
}

.row-highlight td:nth-child(4) {
  color: var(--accent, #0071e3);
  font-weight: 600;
}
</style>
