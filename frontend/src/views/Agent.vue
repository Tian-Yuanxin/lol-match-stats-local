<template>
  <div>
    <h1>AI 助手</h1>
    <p class="muted">
      基于 DeepSeek，自动调用本地战绩工具作答。多轮对话会保留历史 tool 查询结果（刷新页面仍有效）。时间范围与顶部全局筛选一致。
    </p>

    <div class="agent-tabs" role="tablist" aria-label="AI 助手视图">
      <button
        type="button"
        class="agent-tab"
        :class="{ active: activeTab === 'chat' }"
        role="tab"
        :aria-selected="activeTab === 'chat'"
        @click="activeTab = 'chat'"
      >
        AI 助手
      </button>
      <button
        type="button"
        class="agent-tab"
        :class="{ active: activeTab === 'qq' }"
        role="tab"
        :aria-selected="activeTab === 'qq'"
        @click="activeTab = 'qq'"
      >
        QQ Bot 对话
        <span v-if="qqStatus?.private_message_count" class="agent-tab-count">
          {{ qqStatus.private_message_count }}
        </span>
      </button>
    </div>

    <div v-if="status" class="card agent-status">
      <span v-if="status.configured" class="ok-dot" />
      <span v-else class="warn-dot" />
      <span v-if="status.configured">
        已配置 · {{ status.model || '—' }}
        <span class="muted">（{{ status.api_base }}）</span>
      </span>
      <span v-else class="muted">未配置 LLM：请在 config/settings.json 填写 llm.api_key</span>
    </div>

    <div v-if="activeTab === 'qq'" class="card qq-bot-panel">
      <div class="qq-head">
        <div>
          <h2>QQ Bot 对话</h2>
          <p class="muted qq-summary">{{ qqSummary }}</p>
        </div>
        <button type="button" class="agent-share-btn ghost" :disabled="qqLoading" @click="loadQqBotConversations">
          {{ qqLoading ? '刷新中…' : '刷新' }}
        </button>
      </div>

      <div v-if="qqErr" class="muted agent-err">{{ qqErr }}</div>

      <div class="qq-body">
        <div class="qq-list">
          <button
            v-for="conv in qqConversations"
            :key="conv.id"
            type="button"
            class="qq-conv-btn"
            :class="{ active: conv.id === selectedQqConversationId }"
            @click="selectedQqConversationId = conv.id"
          >
            <span class="qq-conv-label">{{ conv.label || conv.id }}</span>
            <span class="muted qq-conv-meta">
              {{ conv.message_count || 0 }} 条 · {{ formatTime(conv.updated_at) }}
            </span>
          </button>
          <div v-if="!qqConversations.length && !qqLoading" class="muted qq-empty">暂无 QQ Bot 对话</div>
        </div>

        <div class="qq-messages">
          <AgentChatMessages
            :messages="selectedQqMessages"
            :loading="false"
            :enable-copy-image="false"
            user-label="QQ 用户"
            assistant-label="QQ Bot"
          >
            <template #empty>私聊机器人后，这里会显示对话。</template>
          </AgentChatMessages>
        </div>
      </div>
    </div>

    <div v-if="activeTab === 'chat'" class="card agent-chat">
      <AgentChatMessages ref="chatRef" :messages="messages" :loading="loading">
        <template #empty>试试下方快捷问题，或直接输入。</template>
      </AgentChatMessages>

      <div v-if="messages.length" class="agent-share-row">
        <button type="button" class="agent-share-btn" :disabled="sharing" @click="shareConversation">
          {{ sharing ? '生成中…' : '分享此分析' }}
        </button>
        <button v-if="lastShareUrl" type="button" class="agent-share-btn ghost" @click="copyShareUrl">
          复制链接
        </button>
        <button type="button" class="agent-share-btn ghost" :disabled="loading" @click="clearChat">
          清空对话
        </button>
        <span v-if="shareTip" class="muted share-tip">{{ shareTip }}</span>
      </div>

      <div class="agent-chips">
        <button
          v-for="q in quickQuestions"
          :key="q"
          type="button"
          class="agent-chip"
          :disabled="loading"
          @click="askQuick(q)"
        >
          {{ q }}
        </button>
      </div>

      <div class="agent-compose">
        <textarea
          v-model="input"
          class="agent-input"
          rows="3"
          placeholder="例如：今晚谁最坑？谁船长玩得最好？"
          :disabled="loading"
          @keydown.enter.exact.prevent="send"
        />
        <button type="button" :disabled="loading || !input.trim()" @click="send">发送</button>
      </div>

      <div v-if="err" class="muted agent-err">{{ err }}</div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, onMounted, onBeforeUnmount, nextTick } from 'vue'
import AgentChatMessages from '../components/AgentChatMessages.vue'
import {
  createLlmShare,
  getLlmStatus,
  getQqBotConversations,
  postLlmChat,
  statsIncludeEphemeralFromStorage,
  statsTimeRangeFromStorage
} from '../api/http'

const API_CONTEXT_KEY = 'lol_agent_api_context'
const DISPLAY_KEY = 'lol_agent_display'

const activeTab = ref('chat')
const messages = ref([])
/** 含 tool / tool_calls 的完整上下文，供下一轮 POST */
const apiContext = ref([])
const input = ref('')
const loading = ref(false)
const err = ref('')
const status = ref(null)
const qqStatus = ref(null)
const qqConversations = ref([])
const selectedQqConversationId = ref('')
const qqLoading = ref(false)
const qqErr = ref('')
let qqPollTimer = null
const chatRef = ref(null)
const sharing = ref(false)
const shareTip = ref('')
const lastShareUrl = ref('')

const quickQuestions = [
  '今晚谁最坑？',
  '大乱斗谁送得最多？',
  '谁船长玩得最好？',
  '列出所有绑定玩家',
  '战犯排行榜前5',
  '双排默契最好的两人是谁？'
]

const selectedQqConversation = computed(() => {
  return qqConversations.value.find((c) => c.id === selectedQqConversationId.value) || null
})

const selectedQqMessages = computed(() => {
  const messages = selectedQqConversation.value?.messages
  return Array.isArray(messages) ? messages : []
})

const qqSummary = computed(() => {
  const s = qqStatus.value
  if (!s) return '尚未读取状态'
  const running = s.running ? '运行中' : s.enabled ? '已启用但未运行' : '未启用'
  const eventPart = `私聊 ${s.private_message_count || 0} 条`
  const errPart = s.last_reply_error ? ` · 回复错误：${s.last_reply_error}` : s.last_error ? ` · 启动错误：${s.last_error}` : ''
  return `${running} · ${eventPart} · 会话 ${qqConversations.value.length} 个${errPart}`
})

function buildTimeOverride() {
  const tr = statsTimeRangeFromStorage()
  const o = {}
  if (tr.game_creation_from != null) o.game_creation_from = tr.game_creation_from
  if (tr.game_creation_to != null) o.game_creation_to = tr.game_creation_to
  if (statsIncludeEphemeralFromStorage()) o.include_ephemeral = true
  return o
}

function apiMessages() {
  return messages.value.map((m) => ({ role: m.role, content: m.content }))
}

function buildMessagesForApi(userText) {
  return [...apiContext.value, { role: 'user', content: userText }]
}

function syncDisplayFromContext(ctx) {
  messages.value = (ctx || [])
    .filter((m) => m.role === 'user' || (m.role === 'assistant' && m.content))
    .map((m) => ({ role: m.role, content: String(m.content || '') }))
}

function loadSession() {
  try {
    const rawCtx = sessionStorage.getItem(API_CONTEXT_KEY)
    if (rawCtx) {
      const ctx = JSON.parse(rawCtx)
      if (Array.isArray(ctx)) {
        apiContext.value = ctx
        const rawDisp = sessionStorage.getItem(DISPLAY_KEY)
        if (rawDisp) {
          const disp = JSON.parse(rawDisp)
          if (Array.isArray(disp) && disp.length) messages.value = disp
          else syncDisplayFromContext(ctx)
        } else {
          syncDisplayFromContext(ctx)
        }
        return
      }
    }
  } catch {
    /* ignore */
  }
  apiContext.value = []
  messages.value = []
}

function saveSession() {
  try {
    sessionStorage.setItem(API_CONTEXT_KEY, JSON.stringify(apiContext.value))
    sessionStorage.setItem(DISPLAY_KEY, JSON.stringify(messages.value))
  } catch {
    /* ignore */
  }
}

function clearChat() {
  messages.value = []
  apiContext.value = []
  lastShareUrl.value = ''
  shareTip.value = ''
  err.value = ''
  try {
    sessionStorage.removeItem(API_CONTEXT_KEY)
    sessionStorage.removeItem(DISPLAY_KEY)
  } catch {
    /* ignore */
  }
}

async function scrollBottom() {
  await nextTick()
  chatRef.value?.scrollToBottom?.()
}

function buildShareMeta() {
  return buildTimeOverride()
}

async function shareConversation() {
  if (!messages.value.length || sharing.value) return
  sharing.value = true
  shareTip.value = ''
  try {
    const res = await createLlmShare({
      messages: apiMessages(),
      meta: buildShareMeta()
    })
    if (!res.ok) throw new Error(res.error || '分享失败')
    const path = res.data?.share_path || `/share/${res.data?.share_token}`
    const url = `${window.location.origin}${path}`
    lastShareUrl.value = url
    await copyText(url)
    shareTip.value = '分享链接已复制，发给好友即可查看（只读）'
  } catch (e) {
    shareTip.value = e?.response?.data?.error || e?.message || '分享失败'
  } finally {
    sharing.value = false
  }
}

async function copyShareUrl() {
  if (!lastShareUrl.value) return
  await copyText(lastShareUrl.value)
  shareTip.value = '链接已复制'
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const ta = document.createElement('textarea')
    ta.value = text
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
}

async function send() {
  const text = input.value.trim()
  if (!text || loading.value) return
  input.value = ''
  err.value = ''
  messages.value.push({ role: 'user', content: text })
  await scrollBottom()

  loading.value = true
  try {
    const res = await postLlmChat({
      messages: buildMessagesForApi(text),
      time_range_override: buildTimeOverride(),
      debug: false
    })
    if (!res.ok) {
      throw new Error(res.error || '对话失败')
    }
    if (Array.isArray(res.context_messages)) {
      apiContext.value = res.context_messages
      saveSession()
    }
    const answer = (res.answer || '').trim() || '（无文本回复）'
    messages.value.push({ role: 'assistant', content: answer })
    saveSession()
  } catch (e) {
    err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    loading.value = false
    await scrollBottom()
  }
}

function askQuick(q) {
  input.value = q
  send()
}

function formatTime(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return '—'
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`
}

async function loadQqBotConversations() {
  if (qqLoading.value) return
  qqLoading.value = true
  qqErr.value = ''
  try {
    const res = await getQqBotConversations()
    if (!res.ok) throw new Error(res.error || '读取 QQ Bot 对话失败')
    const data = res.data || {}
    qqStatus.value = data
    qqConversations.value = Array.isArray(data.conversations) ? data.conversations : []
    if (!selectedQqConversationId.value && qqConversations.value.length) {
      selectedQqConversationId.value = qqConversations.value[0].id
    } else if (
      selectedQqConversationId.value &&
      !qqConversations.value.some((c) => c.id === selectedQqConversationId.value)
    ) {
      selectedQqConversationId.value = qqConversations.value[0]?.id || ''
    }
  } catch (e) {
    const statusCode = e?.response?.status
    qqErr.value =
      statusCode === 404
        ? '后端还没有 QQ Bot 对话接口，请重启后端。'
        : e?.response?.data?.error || e?.message || String(e)
  } finally {
    qqLoading.value = false
  }
}

onMounted(async () => {
  loadSession()
  try {
    const res = await getLlmStatus()
    if (res.ok) status.value = res.data || res
  } catch {
    status.value = { configured: false }
  }
  await loadQqBotConversations()
  qqPollTimer = window.setInterval(loadQqBotConversations, 5000)
})

onBeforeUnmount(() => {
  if (qqPollTimer) window.clearInterval(qqPollTimer)
})
</script>

<style scoped>
.agent-status {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  padding: 10px 14px;
}
.agent-tabs {
  display: flex;
  gap: 6px;
  margin: 12px 0;
  padding: 6px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  border-radius: 8px;
  background: var(--glass-bg, rgba(255, 255, 255, 0.68));
  box-shadow: var(--glass-highlight, inset 0 1px 0 rgba(255, 255, 255, 0.9));
  backdrop-filter: blur(22px) saturate(1.25);
  -webkit-backdrop-filter: blur(22px) saturate(1.25);
}
.agent-tab {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 9px 14px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--muted);
}
.agent-tab.active {
  background: rgba(255, 255, 255, 0.64);
  border-color: rgba(255, 255, 255, 0.72);
  color: var(--text);
  box-shadow: 0 8px 18px rgba(38, 48, 64, 0.08), inset 0 1px 0 rgba(255, 255, 255, 0.76);
}
.agent-tab-count {
  min-width: 18px;
  height: 18px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  color: var(--accent);
  font-size: 11px;
  line-height: 18px;
  text-align: center;
}
.ok-dot,
.warn-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.ok-dot {
  background: #3d9a5c;
}
.warn-dot {
  background: #c45c5c;
}
.agent-chat {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 420px;
}
.qq-bot-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 12px;
}
.qq-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
}
.qq-head h2 {
  margin: 0 0 4px;
  font-size: 18px;
}
.qq-summary {
  margin: 0;
  font-size: 12px;
}
.qq-body {
  display: grid;
  grid-template-columns: minmax(180px, 260px) minmax(0, 1fr);
  gap: 12px;
}
.qq-list {
  min-height: 180px;
  max-height: 360px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 4px;
}
.qq-conv-btn {
  text-align: left;
  padding: 9px 10px;
  border-radius: 8px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  background: rgba(255, 255, 255, 0.48);
  color: var(--text);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.64);
}
.qq-conv-btn.active {
  border-color: rgba(0, 122, 255, 0.3);
  background: var(--accent-soft, rgba(0, 122, 255, 0.11));
}
.qq-conv-label,
.qq-conv-meta {
  display: block;
}
.qq-conv-label {
  font-size: 13px;
  margin-bottom: 3px;
}
.qq-conv-meta {
  font-size: 11px;
}
.qq-empty {
  padding: 24px 8px;
  text-align: center;
  font-size: 12px;
}
.qq-messages {
  min-height: 220px;
  display: flex;
  flex-direction: column;
}
.agent-share-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 4px 0 8px;
  border-bottom: 1px solid var(--border);
}
.agent-share-btn {
  padding: 6px 14px;
  font-size: 13px;
}
.agent-share-btn.ghost {
  background: rgba(255, 255, 255, 0.46);
  color: var(--accent, #007aff);
  border-color: rgba(0, 122, 255, 0.2);
}
.agent-share-btn.ghost:hover:not(:disabled) {
  background: var(--accent-soft, rgba(0, 122, 255, 0.11));
  color: var(--accent, #007aff);
}
.share-tip {
  font-size: 12px;
}
.agent-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.agent-chip {
  padding: 4px 10px;
  font-size: 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.48);
  border-color: rgba(255, 255, 255, 0.62);
  color: var(--text);
}
.agent-compose {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
}
.agent-input {
  flex: 1;
  min-width: 200px;
  resize: vertical;
  font: inherit;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--control-bg, rgba(255, 255, 255, 0.62));
  color: var(--text);
}
.agent-err {
  color: var(--danger, #d70015);
}
@media (max-width: 760px) {
  .qq-body {
    grid-template-columns: 1fr;
  }
  .qq-list {
    max-height: 180px;
  }
}
</style>
