<template>
  <div>
    <h1>玩家管理</h1>
    <p class="muted">添加好友账号（需在客户端登录状态下，通过 LCU 解析召唤师）。</p>
    <div class="card grid">
      <label>显示名称（可自定义）</label>
      <input v-model="form.display_name" placeholder="例如：老王" />
      <label>游戏内昵称（与当前大区一致）</label>
      <input v-model="form.summoner_name" placeholder="召唤师昵称" />
      <label>大区备注（可选）</label>
      <input v-model="form.region" placeholder="艾欧尼亚 / 黑色玫瑰 …" />
      <button :disabled="loading" @click="submit">添加 / 更新绑定</button>
      <p v-if="msg" class="muted">{{ msg }}</p>
    </div>
    <div class="card">
      <h2>已绑定列表</h2>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>显示名</th>
            <th>游戏名</th>
            <th>PUUID 前缀</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id">
            <td>{{ u.id }}</td>
            <td>{{ u.display_name }}</td>
            <td>{{ u.game_name || u.summoner_name }} {{ u.tag_line ? '#' + u.tag_line : '' }}</td>
            <td class="muted">{{ (u.puuid || '').slice(0, 8) }}…</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { listUsers, createUser } from '../api/http'

const users = ref([])
const form = ref({ display_name: '', summoner_name: '', region: '' })
const loading = ref(false)
const msg = ref('')

async function refresh() {
  const res = await listUsers()
  if (res.ok) users.value = res.data || []
}

async function submit() {
  msg.value = ''
  loading.value = true
  try {
    const res = await createUser({
      display_name: form.value.display_name,
      summoner_name: form.value.summoner_name,
      region: form.value.region || undefined
    })
    if (!res.ok) throw new Error(res.error || '失败')
    msg.value = '绑定成功 user_id=' + res.data.user_id
    await refresh()
  } catch (e) {
    msg.value = String(e.message || e)
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
</script>
