<template>
  <div>
    <h1>战绩同步</h1>
    <p class="muted">
      先确认客户端已登录；可用下方「测试 LCU」不入库读取一页战绩。导入时可勾选会话缓存，也可永久入库。
    </p>
    <div class="card grid">
      <button type="button" :disabled="previewLoading" @click="runPreview">测试 LCU（读取战绩首页，不入库）</button>
      <pre v-if="previewText" class="muted" style="white-space: pre-wrap; font-size: 12px">{{ previewText }}</pre>
    </div>

    <div class="card grid import-panel">
      <label class="mode-toggle">
        <input v-model="importAsCache" type="checkbox" />
        <span>会话缓存导入（临时查看：不参与总览/排行等统计，关闭后端清空）</span>
      </label>
      <p v-if="importAsCache" class="muted hint">
        当前：<strong>缓存模式</strong> — 本次拉取的新对局均为缓存；之后用同一表单取消勾选再同步可将该局转为永久。
      </p>
      <p v-else class="muted hint">当前：<strong>永久入库</strong></p>

      <label>同步模式</label>
      <select v-model="syncMode">
        <option value="lcu">LCU/客户端（现有方式）</option>
        <option value="puuid">PUUID 直连（不需要客户端）</option>
      </select>
      <p v-if="syncMode === 'puuid'" class="muted hint">
        PUUID 直连需要已绑定玩家的 PUUID/SGP 区服；配置 sgp.entitlement_token 或 sgp.league_session_token 后不需要客户端。
        未配置 token 时，会尝试从已登录客户端临时获取 token。
      </p>

      <label><input v-model="partyOnly" type="checkbox" /> 仅导入开黑局（同队绑定好友 ≥2）</label>
      <label class="mode-toggle">
        <input v-model="olderOnly" type="checkbox" />
        <span>只补更早对局（跳过已入库的近期，减少重复扫描与超时）</span>
      </label>
      <p v-if="olderOnly" class="muted hint">
        整页均已入库时直接翻页且不计入「最大扫描局数」。非开黑模式会按库中已有局数设置列表起始偏移；开黑模式靠整页跳过。
        可选填起始偏移（手动跳过列表前 N 场，与 Riot 战绩顺序一致）。
      </p>
      <label v-if="olderOnly">起始偏移 start_index（可选，留空自动）</label>
      <input
        v-if="olderOnly"
        v-model.number="startIndex"
        type="number"
        min="0"
        placeholder="例如 500"
      />
      <label>Riot ID（游戏名#标签），留空则对<strong>全部已绑定玩家</strong>依次处理（人数多易锁库/超时，建议分批填 ID）</label>
      <input v-model="riotId" type="text" placeholder="例如 peacebishop#75152" />
      <label>最大处理局数 max_games（每人；已入库的近期局<strong>不占</strong>此额度）</label>
      <input v-model.number="maxGames" type="number" placeholder="默认读配置，如 800" />

      <div class="row-actions">
        <button type="button" :disabled="loading" @click="runImport">
          {{ loading ? '同步进行中（大批量可能需数分钟，请勿关闭页面）…' : (importAsCache ? '开始缓存同步' : '开始同步（永久入库）') }}
        </button>
        <button
          v-if="importAsCache"
          type="button"
          class="secondary"
          :disabled="clearLoading"
          @click="runCacheClear"
        >
          清空全部缓存局
        </button>
      </div>

      <template v-if="importAsCache">
        <hr class="sep" />
        <p class="muted" style="margin: 0 0 8px">可选：只缓存<strong>单局</strong>（LCU gameId）</p>
        <label>game_id</label>
        <input v-model.trim="singleGameId" type="text" placeholder="例如 1234567890" />
        <div class="row-actions">
          <button type="button" :disabled="singleGameLoading" @click="runSingleGameCache">缓存该局</button>
        </div>
      </template>
    </div>

    <div v-if="result" class="card">
      <pre style="white-space: pre-wrap; font-size: 13px">{{ JSON.stringify(result, null, 2) }}</pre>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { sync, lcuPreview, cacheImportGame, clearCacheBattles, cacheSync } from '../api/http'

const importAsCache = ref(false)
const riotId = ref('')
const maxGames = ref(null)
const partyOnly = ref(true)
const olderOnly = ref(false)
const syncMode = ref('lcu')
const startIndex = ref(null)
const loading = ref(false)
const clearLoading = ref(false)
const singleGameLoading = ref(false)
const singleGameId = ref('')
const result = ref(null)
const previewLoading = ref(false)
const previewText = ref('')

async function runPreview() {
  previewLoading.value = true
  previewText.value = ''
  try {
    const res = await lcuPreview({ count: 15 })
    previewText.value = JSON.stringify(res, null, 2)
  } catch (e) {
    previewText.value = String(e.message || e)
  } finally {
    previewLoading.value = false
  }
}

async function runImport() {
  loading.value = true
  result.value = null
  try {
    const body = { party_only: partyOnly.value, older_only: olderOnly.value, sync_mode: syncMode.value }
    const rid = riotId.value.trim()
    if (rid) body.riot_id = rid
    if (maxGames.value) body.max_games = maxGames.value
    if (olderOnly.value && startIndex.value != null && startIndex.value !== '') {
      body.start_index = Number(startIndex.value)
    }
    const res = importAsCache.value ? await cacheSync(body) : await sync(body)
    result.value = res
  } catch (e) {
    result.value = { ok: false, error: String(e.message || e) }
  } finally {
    loading.value = false
  }
}

async function runSingleGameCache() {
  const s = singleGameId.value.trim()
  if (!s) {
    result.value = { ok: false, error: '请填写 game_id' }
    return
  }
  const n = Number(s)
  if (!Number.isFinite(n) || n <= 0) {
    result.value = { ok: false, error: 'game_id 应为正整数' }
    return
  }
  singleGameLoading.value = true
  result.value = null
  try {
    const res = await cacheImportGame(n)
    result.value = res
  } catch (e) {
    result.value = { ok: false, error: String(e.message || e) }
  } finally {
    singleGameLoading.value = false
  }
}

async function runCacheClear() {
  clearLoading.value = true
  result.value = null
  try {
    const res = await clearCacheBattles()
    result.value = res
  } catch (e) {
    result.value = { ok: false, error: String(e.message || e) }
  } finally {
    clearLoading.value = false
  }
}
</script>

<style scoped>
.mode-toggle {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-weight: 600;
  cursor: pointer;
}
.mode-toggle input {
  margin-top: 4px;
}
.hint {
  margin: 0 0 8px;
  font-size: 13px;
}
.sep {
  margin: 16px 0;
  border: 0;
  border-top: 1px solid var(--border, rgba(0, 0, 0, 0.1));
}
.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
button.secondary {
  opacity: 0.95;
  border: 1px solid rgba(0, 113, 227, 0.2);
  background: transparent;
  color: var(--accent, #0071e3);
}
</style>
