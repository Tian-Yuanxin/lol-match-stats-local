<template>
  <div ref="scrollEl" class="agent-messages">
    <div v-if="copyFeedback" class="agent-copy-toast">{{ copyFeedback }}</div>
    <div v-if="!messages.length && !loading" class="muted agent-empty">
      <slot name="empty">暂无消息</slot>
    </div>
    <div
      v-for="(m, i) in messages"
      :key="i"
      class="agent-msg"
      :class="m.role"
    >
      <div class="agent-role">{{ m.role === 'user' ? userLabel : assistantLabel }}</div>
      <template v-if="m.role === 'assistant'">
        <div class="agent-assistant-wrap">
          <div :ref="(el) => setCaptureRef(i, el)" class="agent-capture-card">
            <div class="agent-capture-brand">LOL 战绩统计 · AI 分析</div>
            <div v-if="questionForAnswer(i)" class="agent-capture-block">
              <div class="agent-capture-label">问</div>
              <div class="agent-capture-q-text">{{ questionForAnswer(i) }}</div>
            </div>
            <div class="agent-capture-block">
              <div class="agent-capture-label">答</div>
              <div class="agent-bubble agent-md agent-capture-answer" v-html="renderMd(m.content)" />
            </div>
          </div>
          <button
            v-if="enableCopyImage"
            type="button"
            class="agent-copy-img-btn"
            :disabled="copyingIndex === i"
            @click="copyMessageImage(i)"
          >
            {{ copyingIndex === i ? '生成中…' : '复制为图片' }}
          </button>
        </div>
      </template>
      <div v-else class="agent-bubble user-text">{{ m.content }}</div>
    </div>
    <div v-if="loading" class="agent-msg assistant">
      <div class="agent-role">助手</div>
      <div class="agent-bubble muted">正在查询数据并分析…</div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { renderMarkdown } from '../utils/renderMarkdown'
import { copyElementAsImage } from '../utils/copyAsImage'

const props = defineProps({
  messages: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  enableCopyImage: { type: Boolean, default: true },
  userLabel: { type: String, default: '你' },
  assistantLabel: { type: String, default: '助手' }
})

const scrollEl = ref(null)
const captureRefs = ref({})
const copyingIndex = ref(-1)
const copyFeedback = ref('')

function setCaptureRef(i, el) {
  if (el) captureRefs.value[i] = el
  else delete captureRefs.value[i]
}

function renderMd(text) {
  return renderMarkdown(text)
}

/** 本条助手回复对应的上一条用户提问 */
function questionForAnswer(assistantIndex) {
  const list = props.messages
  for (let j = assistantIndex - 1; j >= 0; j--) {
    const m = list[j]
    if (m?.role === 'user') {
      const t = String(m.content || '').trim()
      return t || null
    }
    if (m?.role === 'assistant') break
  }
  return null
}

function scrollToBottom() {
  const el = scrollEl.value
  if (el) el.scrollTop = el.scrollHeight
}

async function copyMessageImage(i) {
  const el = captureRefs.value[i]
  if (!el || copyingIndex.value >= 0) return
  copyingIndex.value = i
  copyFeedback.value = ''
  try {
    const { via } = await copyElementAsImage(el)
    copyFeedback.value =
      via === 'clipboard' ? '已复制图片到剪贴板，可直接粘贴发送' : '剪贴板不可用，已改为下载 PNG'
    setTimeout(() => {
      if (copyFeedback.value.includes(via === 'clipboard' ? '剪贴板' : '下载')) copyFeedback.value = ''
    }, 3200)
  } catch (e) {
    copyFeedback.value = e?.message || '复制图片失败'
  } finally {
    copyingIndex.value = -1
  }
}

defineExpose({ scrollToBottom, copyMessageImage })
</script>

<style scoped>
.agent-messages {
  flex: 1;
  max-height: min(52vh, 480px);
  overflow-y: auto;
  padding: 4px 2px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  position: relative;
}
.agent-copy-toast {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: 8px 12px;
  margin-bottom: 4px;
  border-radius: 8px;
  font-size: 12px;
  background: rgba(36, 138, 61, 0.1);
  border: 1px solid rgba(36, 138, 61, 0.24);
  color: var(--success, #248a3d);
}
.agent-empty {
  text-align: center;
  padding: 48px 16px;
}
.agent-assistant-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: flex-start;
}
.agent-copy-img-btn {
  margin-top: 2px;
  padding: 4px 10px;
  font-size: 12px;
  border-radius: 6px;
  background: var(--accent-soft, rgba(0, 113, 227, 0.1));
  border: 1px solid rgba(0, 113, 227, 0.22);
  color: var(--accent);
}
.agent-copy-img-btn:disabled {
  opacity: 0.6;
}
.agent-capture-card {
  width: 100%;
  max-width: 720px;
  padding: 12px 14px 14px;
  border-radius: 8px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  background: var(--glass-bg, rgba(255, 255, 255, 0.68));
  box-shadow: var(--glass-highlight, inset 0 1px 0 rgba(255, 255, 255, 0.9));
  backdrop-filter: blur(22px) saturate(1.25);
  -webkit-backdrop-filter: blur(22px) saturate(1.25);
  box-sizing: border-box;
}
.agent-capture-brand {
  font-size: 11px;
  color: var(--muted);
  margin-bottom: 10px;
  letter-spacing: 0.02em;
}
.agent-capture-block {
  margin-bottom: 12px;
}
.agent-capture-block:last-child {
  margin-bottom: 0;
}
.agent-capture-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--accent);
  margin-bottom: 6px;
}
.agent-capture-q-text {
  white-space: pre-wrap;
  word-break: break-word;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid rgba(0, 122, 255, 0.2);
  background: var(--accent-soft, rgba(0, 122, 255, 0.11));
  font-size: 14px;
  line-height: 1.5;
  color: var(--text);
}
.agent-capture-answer {
  border: 1px solid var(--border);
}
.agent-msg.user .agent-bubble {
  background: var(--accent-soft, rgba(0, 122, 255, 0.11));
  border-color: rgba(0, 122, 255, 0.2);
}
.agent-msg.assistant .agent-capture-card .agent-bubble {
  background: rgba(255, 255, 255, 0.52);
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
}
.agent-role {
  font-size: 11px;
  color: var(--muted);
  margin-bottom: 4px;
}
.agent-bubble {
  word-break: break-word;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--glass-border, rgba(255, 255, 255, 0.68));
  background: rgba(255, 255, 255, 0.48);
  font-size: 14px;
  line-height: 1.5;
}
.agent-bubble.user-text {
  white-space: pre-wrap;
}
.agent-md :deep(h1),
.agent-md :deep(h2),
.agent-md :deep(h3) {
  margin: 0.85em 0 0.45em;
  font-weight: 600;
  color: var(--text);
  line-height: 1.35;
}
.agent-md :deep(h1) {
  font-size: 1.15rem;
}
.agent-md :deep(h2) {
  font-size: 1.05rem;
  padding-bottom: 4px;
  border-bottom: 1px solid var(--border);
}
.agent-md :deep(h3) {
  font-size: 0.98rem;
  color: var(--muted);
}
.agent-md :deep(p) {
  margin: 0.45em 0;
}
.agent-md :deep(ul),
.agent-md :deep(ol) {
  margin: 0.45em 0;
  padding-left: 1.35em;
}
.agent-md :deep(li) {
  margin: 0.2em 0;
}
.agent-md :deep(hr) {
  border: none;
  border-top: 1px solid var(--border);
  margin: 0.85em 0;
}
.agent-md :deep(table) {
  width: 100%;
  border-collapse: collapse;
  margin: 0.65em 0;
  font-size: 13px;
}
.agent-md :deep(th),
.agent-md :deep(td) {
  border: 1px solid var(--border);
  padding: 6px 8px;
  text-align: left;
}
.agent-md :deep(th) {
  background: rgba(255, 255, 255, 0.42);
  color: var(--accent);
}
.agent-md :deep(tr:nth-child(even) td) {
  background: rgba(255, 255, 255, 0.3);
}
.agent-md :deep(strong) {
  color: var(--accent);
  font-weight: 600;
}
.agent-md :deep(code) {
  background: var(--code-bg, rgba(0, 0, 0, 0.045));
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.92em;
}
.agent-md :deep(pre) {
  overflow-x: auto;
  padding: 10px;
  border-radius: 8px;
  background: var(--surface-muted, #f5f5f7);
  border: 1px solid var(--border);
}
.agent-md :deep(pre code) {
  padding: 0;
  background: none;
}
.agent-md :deep(blockquote) {
  margin: 0.5em 0;
  padding-left: 12px;
  border-left: 3px solid var(--accent);
  color: var(--muted);
}
.agent-md :deep(a) {
  color: var(--accent);
}
</style>
