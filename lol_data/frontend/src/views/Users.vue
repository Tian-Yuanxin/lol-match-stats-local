<template>
  <div>
    <h1>玩家管理</h1>
    <p class="muted">
      添加好友账号：默认需在客户端登录状态下通过 LCU 解析召唤师（与当前客户端大区一致）。
    </p>
    <div class="card grid">
      <label>显示名称（可自定义）</label>
      <input v-model="form.display_name" placeholder="例如：老王" />
      <label>游戏内昵称（与当前大区一致）</label>
      <input v-model="form.summoner_name" placeholder="召唤师昵称" />
      <label>大区备注（可选）</label>
      <input v-model="form.region" placeholder="艾欧尼亚 / 黑色玫瑰 …" />
      <label>SGP 区服覆盖（可选）</label>
      <input
        v-model="form.sgp_server_id"
        placeholder="留空则从当前 LCU 解析；填写则强制使用该区（如 TENCENT_SHANGHAI）"
      />
      <button :disabled="loading" @click="submit">添加 / 更新绑定（LCU）</button>
      <p v-if="msg" class="muted">{{ msg }}</p>
    </div>

    <h2 style="margin-top: 1.5rem">手动添加其它大区（SGP）</h2>
    <p class="muted">
      不经客户端昵称解析：请填写该区服下的<strong>准确 PUUID</strong>（可从 LeagueAkari 等工具复制）。
      战绩列表走该区 matchHistory；对局详情仍依赖本机 LCU。
    </p>
    <div class="card grid">
      <label>显示名称（可自定义）</label>
      <input v-model="manualForm.display_name" placeholder="留空则用 游戏名#标签" />
      <label>游戏名 gameName</label>
      <input v-model="manualForm.game_name" placeholder="与该区账号一致" />
      <label>标签 tagLine</label>
      <input v-model="manualForm.tag_line" placeholder="例如 CN" />
      <label>PUUID</label>
      <input v-model="manualForm.puuid" placeholder="32 位 hex 或标准 UUID" />
      <label>腾讯大区</label>
      <select v-model="manualForm.sgp_server_id">
        <option disabled value="">请选择大区…</option>
        <option v-for="s in tencentServers" :key="s.id" :value="s.id">
          {{ s.label }}（{{ s.id }}）
        </option>
      </select>
      <label>大区备注（可选）</label>
      <input v-model="manualForm.region" placeholder="可选" />
      <button :disabled="manualLoading || !tencentServers.length" @click="submitManual">
        手动添加 / 更新
      </button>
      <p v-if="!tencentServers.length && metaLoaded" class="muted">
        未加载到大区列表：请确认后端 config/league-servers.json 存在且含腾讯服配置。
      </p>
      <p v-if="manualMsg" class="muted">{{ manualMsg }}</p>
    </div>

    <div class="card">
      <h2>已绑定列表</h2>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>显示名</th>
            <th>游戏名</th>
            <th>SGP 区服</th>
            <th>PUUID 前缀</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id">
            <td>{{ u.id }}</td>
            <td>{{ u.display_name }}</td>
            <td>{{ u.game_name || u.summoner_name }} {{ u.tag_line ? '#' + u.tag_line : '' }}</td>
            <td class="muted">{{ u.sgp_server_id || '—' }}</td>
            <td class="muted">{{ (u.puuid || '').slice(0, 8) }}…</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { listUsers, createUser, getTencentServers } from '../api/http'

const users = ref([])
const form = ref({ display_name: '', summoner_name: '', region: '', sgp_server_id: '' })
const manualForm = ref({
  display_name: '',
  game_name: '',
  tag_line: '',
  puuid: '',
  sgp_server_id: '',
  region: ''
})
const loading = ref(false)
const manualLoading = ref(false)
const msg = ref('')
const manualMsg = ref('')
const tencentServers = ref([])
const metaLoaded = ref(false)

async function refresh() {
  const res = await listUsers()
  if (res.ok) users.value = res.data || []
}

async function loadMeta() {
  try {
    const res = await getTencentServers()
    if (res.ok) tencentServers.value = res.data || []
  } catch (_) {
    tencentServers.value = []
  } finally {
    metaLoaded.value = true
  }
}

async function submit() {
  msg.value = ''
  loading.value = true
  try {
    const body = {
      display_name: form.value.display_name,
      summoner_name: form.value.summoner_name,
      region: form.value.region || undefined
    }
    const sid = (form.value.sgp_server_id || '').trim()
    if (sid) body.sgp_server_id = sid
    const res = await createUser(body)
    if (!res.ok) throw new Error(res.error || '失败')
    msg.value = '绑定成功 user_id=' + res.data.user_id
    await refresh()
  } catch (e) {
    msg.value = String(e.message || e)
  } finally {
    loading.value = false
  }
}

async function submitManual() {
  manualMsg.value = ''
  manualLoading.value = true
  try {
    const m = manualForm.value
    const res = await createUser({
      bind_mode: 'manual_sgp',
      display_name: (m.display_name || '').trim() || undefined,
      game_name: m.game_name.trim(),
      tag_line: m.tag_line.trim(),
      puuid: m.puuid.trim(),
      sgp_server_id: m.sgp_server_id,
      region: m.region || undefined
    })
    if (!res.ok) throw new Error(res.error || '失败')
    manualMsg.value = '已保存 user_id=' + res.data.user_id + '，可在同步页拉取该区战绩'
    await refresh()
  } catch (e) {
    manualMsg.value = String(e.message || e)
  } finally {
    manualLoading.value = false
  }
}

onMounted(() => {
  refresh()
  loadMeta()
})
</script>
