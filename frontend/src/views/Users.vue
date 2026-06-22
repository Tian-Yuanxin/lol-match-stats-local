<template>
  <div>
    <h1>玩家管理</h1>

    <div class="card grid">
      <h2 style="margin: 0 0 4px">添加 / 更新绑定</h2>
      <p class="muted" style="margin: 0 0 8px">{{ modeHint }}</p>

      <label>添加方式</label>
      <select v-model="form.mode">
        <option value="lcu">当前客户端大区 · 召唤师昵称（LCU）</option>
        <option value="cross_sgp">其它大区 · Riot ID 自动解析 PUUID</option>
        <option value="manual_sgp">其它大区 · 手动填写 PUUID</option>
      </select>

      <label>归属人（可选）</label>
      <input v-model="form.display_name" placeholder="例如：拽爷；同名账号会合并为同一个人" />

      <template v-if="form.mode === 'lcu'">
        <label>游戏内昵称（与当前大区一致）</label>
        <input v-model="form.summoner_name" placeholder="召唤师昵称" />
        <label>SGP 区服覆盖（可选）</label>
        <input
          v-model="form.sgp_override"
          placeholder="留空则跟随当前客户端；可填中文（联盟五区）或 TENCENT_TJ101"
        />
      </template>

      <template v-else-if="form.mode === 'cross_sgp'">
        <label>Riot ID</label>
        <input v-model="form.riot_id" placeholder="游戏名#标签，例如：召唤师名字#CN" />
        <label>目标腾讯大区</label>
        <select v-model="form.target_sgp_server_id">
          <option disabled value="">请选择大区…</option>
          <option v-for="s in tencentServers" :key="s.id" :value="s.id">
            {{ s.label }}（{{ s.id }}）
          </option>
        </select>
      </template>

      <template v-else>
        <label>游戏名 gameName</label>
        <input v-model="form.game_name" placeholder="与该区账号一致（展示用）" />
        <label>标签 tagLine</label>
        <input v-model="form.tag_line" placeholder="例如 CN" />
        <label>PUUID</label>
        <input v-model="form.puuid" placeholder="32 位 hex 或标准 UUID" />
        <label>目标腾讯大区</label>
        <select v-model="form.target_sgp_server_id">
          <option disabled value="">请选择大区…</option>
          <option v-for="s in tencentServers" :key="s.id" :value="s.id">
            {{ s.label }}（{{ s.id }}）
          </option>
        </select>
      </template>

      <label>大区备注（可选）</label>
      <input v-model="form.region" placeholder="艾欧尼亚 / 备注 …" />

      <button type="button" :disabled="submitDisabled" @click="submitAdd">
        {{ submitButtonLabel }}
      </button>
      <p v-if="needsTencentList && metaLoaded && !tencentServers.length" class="muted">
        未加载到大区列表：请确认后端 config/league-servers.json 存在且含腾讯服配置。
      </p>
      <p v-if="submitMsg" class="muted">{{ submitMsg }}</p>
    </div>

    <div class="card">
      <h2>已绑定列表</h2>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>归属人</th>
            <th>游戏名</th>
            <th>SGP 区服</th>
            <th>PUUID</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id">
            <td>{{ u.id }}</td>
            <td>
              <input
                v-if="editingUserId === Number(u.id)"
                v-model="editingDisplayName"
                class="inline-edit-input"
                maxlength="80"
                @keyup.enter="saveDisplayName(u)"
                @keyup.esc="cancelEdit"
              />
              <span v-else>{{ u.person_name || u.display_name }}</span>
            </td>
            <td>{{ u.game_name || u.summoner_name }} {{ u.tag_line ? '#' + u.tag_line : '' }}</td>
            <td class="muted">{{ u.sgp_server_id || '—' }}</td>
            <td class="muted puuid-cell">{{ u.puuid || '—' }}</td>
            <td>
              <div class="table-actions">
                <template v-if="editingUserId === Number(u.id)">
                  <button type="button" :disabled="editLoading" @click="saveDisplayName(u)">保存</button>
                  <button type="button" class="ghost" :disabled="editLoading" @click="cancelEdit">取消</button>
                </template>
                <button v-else type="button" class="ghost" @click="startEdit(u)">修改归属人</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="editMsg" class="muted">{{ editMsg }}</p>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, computed } from 'vue'
import { listUsers, createUser, getTencentServers, updateUser } from '../api/http'

const users = ref([])
const form = ref({
  mode: 'lcu',
  display_name: '',
  region: '',
  summoner_name: '',
  sgp_override: '',
  riot_id: '',
  target_sgp_server_id: '',
  game_name: '',
  tag_line: '',
  puuid: ''
})
const submitLoading = ref(false)
const submitMsg = ref('')
const editLoading = ref(false)
const editMsg = ref('')
const editingUserId = ref(0)
const editingDisplayName = ref('')
const tencentServers = ref([])
const metaLoaded = ref(false)

const needsTencentList = computed(() => form.value.mode !== 'lcu')

const modeHint = computed(() => {
  switch (form.value.mode) {
    case 'lcu':
      return '需本机客户端已登录；通过 LCU 按昵称解析召唤师（与当前大区一致）。'
    case 'cross_sgp':
      return '本机已登录时，经 Riot player-account 解析 Riot ID，再用 SGP summoner-ledge 校验目标大区；需开启 settings.sgp.enabled。'
    default:
      return '不经昵称解析：填写准确 PUUID 与目标大区；战绩列表走该区 matchHistory，对局详情仍依赖本机 LCU。'
  }
})

const submitButtonLabel = computed(() => {
  switch (form.value.mode) {
    case 'lcu':
      return submitLoading.value ? '提交中…' : '添加 / 更新（LCU）'
    case 'cross_sgp':
      return submitLoading.value ? '提交中…' : '添加 / 更新（跨区 Riot ID）'
    default:
      return submitLoading.value ? '提交中…' : '添加 / 更新（手动 PUUID）'
  }
})

const submitDisabled = computed(
  () =>
    submitLoading.value || (needsTencentList.value && !tencentServers.value.length)
)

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

function parseRiotId(s) {
  const t = (s || '').trim()
  const i = t.lastIndexOf('#')
  if (i <= 0 || i === t.length - 1) return { game_name: '', tag_line: '' }
  return { game_name: t.slice(0, i).trim(), tag_line: t.slice(i + 1).trim() }
}

async function submitAdd() {
  submitMsg.value = ''
  submitLoading.value = true
  try {
    const f = form.value
    const display = (f.display_name || '').trim() || undefined
    const region = f.region || undefined

    if (f.mode === 'lcu') {
      if (!(f.summoner_name || '').trim()) throw new Error('请填写游戏内昵称')
      const body = {
        display_name: f.display_name,
        summoner_name: f.summoner_name.trim(),
        region
      }
      const sid = (f.sgp_override || '').trim()
      if (sid) body.sgp_server_id = sid
      const res = await createUser(body)
      if (!res.ok) throw new Error(res.error || '失败')
      submitMsg.value = '绑定成功 user_id=' + res.data.user_id
    } else if (f.mode === 'cross_sgp') {
      const { game_name, tag_line } = parseRiotId(f.riot_id)
      if (!game_name || !tag_line) throw new Error('请填写完整 Riot ID（游戏名#标签）')
      if (!f.target_sgp_server_id) throw new Error('请选择目标大区')
      const res = await createUser({
        bind_mode: 'cross_sgp',
        display_name: display,
        game_name,
        tag_line,
        sgp_server_id: f.target_sgp_server_id,
        region
      })
      if (!res.ok) throw new Error(res.error || '失败')
      submitMsg.value =
        '已绑定 user_id=' + res.data.user_id + '（PUUID 已由 Riot 解析），可到同步页拉取该区战绩'
    } else {
      if (!(f.game_name || '').trim() || !(f.tag_line || '').trim())
        throw new Error('请填写游戏名与标签')
      if (!(f.puuid || '').trim()) throw new Error('请填写 PUUID')
      if (!f.target_sgp_server_id) throw new Error('请选择目标大区')
      const res = await createUser({
        bind_mode: 'manual_sgp',
        display_name: display,
        game_name: f.game_name.trim(),
        tag_line: f.tag_line.trim(),
        puuid: f.puuid.trim(),
        sgp_server_id: f.target_sgp_server_id,
        region
      })
      if (!res.ok) throw new Error(res.error || '失败')
      submitMsg.value = '已保存 user_id=' + res.data.user_id + '，可在同步页拉取该区战绩'
    }
    await refresh()
  } catch (e) {
    submitMsg.value = String(e.message || e)
  } finally {
    submitLoading.value = false
  }
}

function startEdit(user) {
  editMsg.value = ''
  editingUserId.value = Number(user?.id || 0)
  editingDisplayName.value = user?.person_name || user?.display_name || ''
}

function cancelEdit() {
  editingUserId.value = 0
  editingDisplayName.value = ''
}

async function saveDisplayName(user) {
  const userId = Number(user?.id || editingUserId.value || 0)
  const displayName = editingDisplayName.value.trim()
  editMsg.value = ''
  if (!userId || !displayName) {
    editMsg.value = '请填写归属人'
    return
  }
  editLoading.value = true
  try {
    const res = await updateUser(userId, { display_name: displayName })
    if (!res.ok) throw new Error(res.error || '保存失败')
    editMsg.value = '归属人已更新；同名账号会合并统计'
    cancelEdit()
    await refresh()
  } catch (e) {
    editMsg.value = String(e.message || e)
  } finally {
    editLoading.value = false
  }
}

onMounted(() => {
  refresh()
  loadMeta()
})
</script>

<style scoped>
.inline-edit-input {
  min-width: 140px;
}

.table-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
