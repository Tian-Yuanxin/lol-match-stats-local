<template>
  <div>
    <h1>开黑组合分析</h1>
    <p class="muted">基于已入库对局中「同队绑定玩家」子集枚举；≥{{ minG }} 场组合标注最优/最差。</p>
    <div class="card grid">
      <label>最少场次过滤（最优最差）</label>
      <input v-model.number="minG" type="number" min="1" @change="load" />
      <button @click="load">刷新</button>
    </div>
    <div v-if="best" class="card muted">
      最优：{{ fmt(best) }}（{{ best.win_rate }}% / {{ best.games }} 场） — 最差：{{ worst && fmt(worst) }}（{{
        worst && worst.win_rate
      }}%）
    </div>
    <div class="card">
      <table>
        <thead>
          <tr>
            <th>成员</th>
            <th>人数</th>
            <th>场次</th>
            <th>胜率</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(c, i) in combos" :key="i">
            <td>{{ c.members.map((m) => m.display_name).join(' + ') }}</td>
            <td>{{ c.size }}</td>
            <td>{{ c.games }}</td>
            <td>{{ c.win_rate }}%</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { partyStats } from '../api/http'

const minG = ref(5)
const combos = ref([])
const best = ref(null)
const worst = ref(null)

function fmt(c) {
  if (!c) return ''
  return c.members.map((m) => m.display_name).join(' + ')
}

async function load() {
  const res = await partyStats(minG.value)
  if (!res.ok) return
  const d = res.data || {}
  combos.value = d.combinations || []
  best.value = d.best
  worst.value = d.worst
}

onMounted(load)
</script>
