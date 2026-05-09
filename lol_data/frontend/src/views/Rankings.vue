<template>
  <div>
    <h1>队内排行榜</h1>
    <div class="card">
      <button :class="{ muted: kind !== 'winrate' }" @click="kind = 'winrate'; fetch()">胜率</button>
      <button :class="{ muted: kind !== 'mvp' }" @click="kind = 'mvp'; fetch()">MVP</button>
      <button :class="{ muted: kind !== 'kda' }" @click="kind = 'kda'; fetch()">KDA</button>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>玩家</th>
            <th v-if="kind === 'winrate'">场次 / 胜率</th>
            <th v-if="kind === 'mvp'">MVP / 率</th>
            <th v-if="kind === 'kda'">场次 / 场均 KDA</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in rows" :key="r.user_id">
            <td>{{ i + 1 }}</td>
            <td>{{ r.display_name }}</td>
            <td v-if="kind === 'winrate'">{{ r.games }} / {{ r.win_rate }}%</td>
            <td v-if="kind === 'mvp'">{{ r.mvp_count }} / {{ r.mvp_rate }}%</td>
            <td v-if="kind === 'kda'">{{ r.games }} / {{ r.avg_kda }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { rankings } from '../api/http'

const kind = ref('winrate')
const rows = ref([])

async function fetch() {
  const res = await rankings(kind.value, 30)
  if (res.ok) rows.value = res.data.rows || []
}

onMounted(fetch)
</script>
