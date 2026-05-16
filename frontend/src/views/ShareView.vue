<template>
  <div>
    <div v-if="loading" class="card muted">加载分享内容…</div>
    <div v-else-if="err" class="card muted">{{ err }}</div>
    <template v-else-if="share">
      <h1>{{ share.title || 'AI 分析分享' }}</h1>
      <p class="muted share-meta">
        分享于 {{ fmtTime(share.created_at) }}
        <span v-if="timeLabel"> · 统计范围：{{ timeLabel }}</span>
      </p>
      <div class="card agent-chat share-readonly">
        <AgentChatMessages :messages="share.messages" />
      </div>
      <p class="muted share-foot">
        来自 LOL 战绩统计 ·
        <RouterLink to="/agent">我也要问 AI</RouterLink>
      </p>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import AgentChatMessages from '../components/AgentChatMessages.vue'
import { getLlmShare } from '../api/http'

const route = useRoute()
const loading = ref(true)
const err = ref('')
const share = ref(null)

const timeLabel = computed(() => {
  const m = share.value?.meta
  if (!m) return ''
  const from = m.game_creation_from
  const to = m.game_creation_to
  if (from == null && to == null) return '全部时间'
  return `${fmtTs(from)} — ${fmtTs(to)}`
})

function fmtTs(ms) {
  if (ms == null || !Number.isFinite(Number(ms))) return '—'
  const d = new Date(Number(ms))
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

function fmtTime(s) {
  if (!s) return '—'
  const d = new Date(s.includes('T') ? s : `${s.replace(' ', 'T')}Z`)
  if (Number.isNaN(d.getTime())) return s
  return d.toLocaleString()
}

onMounted(async () => {
  const token = route.params.token
  if (!token) {
    err.value = '无效的分享链接'
    loading.value = false
    return
  }
  try {
    const res = await getLlmShare(token)
    if (!res.ok) throw new Error(res.error || '加载失败')
    share.value = res.data || res
  } catch (e) {
    err.value = e?.response?.data?.error || e?.message || '分享不存在'
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.share-meta {
  margin-bottom: 12px;
}
.agent-chat.share-readonly {
  min-height: 200px;
}
.agent-chat.share-readonly :deep(.agent-messages) {
  max-height: none;
}
.share-foot {
  margin-top: 16px;
  font-size: 13px;
}
</style>
