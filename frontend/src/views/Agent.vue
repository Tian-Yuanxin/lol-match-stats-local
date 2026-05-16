<template>
  <div>
    <h1>AI 助手</h1>
    <p class="muted">
      基于 DeepSeek，自动调用本地战绩工具作答。多轮对话会保留历史 tool 查询结果（刷新页面仍有效）。时间范围与顶部全局筛选一致。
    </p>

    <div v-if="status" class="card agent-status">
      <span v-if="status.configured" class="ok-dot" />
      <span v-else class="warn-dot" />
      <span v-if="status.configured">
        已配置 · {{ status.model || '—' }}
        <span class="muted">（{{ status.api_base }}）</span>
      </span>
      <span v-else class="muted">未配置 LLM：请在 config/settings.json 填写 llm.api_key</span>
    </div>

    <div class="card agent-chat">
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
import { ref, onMounted, nextTick } from 'vue'
import AgentChatMessages from '../components/AgentChatMessages.vue'
import {
  createLlmShare,
  getLlmStatus,
  postLlmChat,
  statsIncludeEphemeralFromStorage,
  statsTimeRangeFromStorage
} from '../api/http'

const API_CONTEXT_KEY = 'lol_agent_api_context'
const DISPLAY_KEY = 'lol_agent_display'

const messages = ref([])
/** 含 tool / tool_calls 的完整上下文，供下一轮 POST */
const apiContext = ref([])
const input = ref('')
const loading = ref(false)
const err = ref('')
const status = ref(null)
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

onMounted(async () => {
  loadSession()
  try {
    const res = await getLlmStatus()
    if (res.ok) status.value = res.data || res
  } catch {
    status.value = { configured: false }
  }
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
  background: transparent;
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
  background: rgba(255, 255, 255, 0.04);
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
  background: #121820;
  color: var(--text);
}
.agent-err {
  color: #e88;
}
</style>
