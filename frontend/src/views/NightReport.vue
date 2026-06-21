<template>
  <div ref="viewEl" class="night-page" :class="{ 'is-shared-view': isSharedView }">
    <section class="night-console card" data-reveal>
      <div class="night-console-copy">
        <p class="night-kicker">{{ isSharedView ? 'Shared Recap' : 'Tonight Recap' }}</p>
        <h1>{{ isSharedView ? '分享的今晚报告' : '今晚报告' }}</h1>
        <p class="muted">{{ scopeLabel }}</p>
      </div>

      <div v-if="!isSharedView" class="night-actions">
        <button type="button" class="ghost night-diary-trigger" :disabled="loading" @click="toggleDiary">
          {{ diaryOpen ? '收起日记' : '报告日记' }}
          <span v-if="history.length">{{ history.length }}</span>
        </button>
        <label class="night-field">
          <span>玩法口径</span>
          <select v-model="mode" :disabled="loading || saving" @change="handleModeChanged">
            <option v-for="m in MODE_OPTIONS" :key="m.value" :value="m.value">{{ m.label }}</option>
          </select>
        </label>
        <button type="button" :disabled="loading || saving" @click="loadReport">
          {{ loading ? '生成中' : saving ? '自动保存中' : report ? '重新生成并保存' : '生成并保存' }}
        </button>
        <button type="button" class="ghost" :disabled="!savedReportId || sharing" @click="shareCurrentReport">
          {{ sharing ? '生成链接中' : '分享链接' }}
        </button>
        <button type="button" class="ghost" :disabled="loading || !report || copying" @click="copyReportImage">
          {{ copying ? '生成图片中' : '复制截图' }}
        </button>
        <button type="button" class="ghost" :disabled="!report" @click="commentsVisible = !commentsVisible">
          {{ commentsVisible ? '隐藏评论' : '显示评论' }}
        </button>
      </div>

      <div v-else class="night-actions">
        <a class="night-link-button" href="/night-report">生成我的报告</a>
        <button type="button" class="ghost" :disabled="loading || !report || copying" @click="copyReportImage">
          {{ copying ? '生成图片中' : '复制截图' }}
        </button>
        <button type="button" class="ghost" :disabled="!report" @click="commentsVisible = !commentsVisible">
          {{ commentsVisible ? '隐藏评论' : '显示评论' }}
        </button>
      </div>

      <div v-if="!isSharedView && !hasTimeRange && !savedReportId" class="night-range-note">
        <span>当前没有设置全局时间范围，将生成“全部时间报告”。</span>
        <button type="button" class="ghost" :disabled="loading" @click="setTonightRange">设为今晚 18:00-现在</button>
      </div>

      <div v-if="saveStatusLabel || shareLink || copyTip" class="night-status">
        <span v-if="saveStatusLabel">{{ saveStatusLabel }}</span>
        <a v-if="shareLink" :href="shareLink" target="_blank" rel="noreferrer">{{ shareLink }}</a>
        <span v-if="copyTip">{{ copyTip }}</span>
      </div>
    </section>

    <p v-if="error" class="night-error card" data-reveal>{{ error }}</p>

    <Transition name="diary-pop">
      <div v-if="!isSharedView && diaryOpen" class="night-diary-backdrop" @click.self="diaryOpen = false">
        <aside class="night-diary night-diary-popover" aria-label="历史报告日期目录">
          <div class="night-diary-head">
            <p class="night-kicker">Diary</p>
            <h2>报告日记</h2>
            <small>{{ history.length ? `${history.length} 份已保存报告` : '生成后会自动保存在这里' }}</small>
          </div>

          <div v-if="diaryGroups.length" class="night-diary-groups">
            <section v-for="group in diaryGroups" :key="group.key" class="night-diary-day">
              <div class="night-diary-date">
                <strong>{{ group.label }}</strong>
                <span>{{ group.items.length }} 篇</span>
              </div>
              <button
                v-for="item in group.items"
                :key="item.id"
                type="button"
                class="night-diary-entry"
                :class="{ active: String(item.id) === String(selectedHistoryId) }"
                :disabled="loading"
                @click="selectHistory(item.id)"
              >
                <span>{{ diaryEntryTime(item) }}</span>
                <strong>{{ item.title || '今晚报告' }}</strong>
                <small>{{ diaryEntryScope(item) }}</small>
              </button>
            </section>
          </div>

          <div v-else class="night-diary-empty">
            <p>还没有历史报告。生成第一份后，这里会按日期变成报告日记。</p>
          </div>
        </aside>
      </div>
    </Transition>

    <div class="night-diary-layout" :class="{ 'has-report': report }">
      <main class="night-main">
        <section v-if="loading" class="night-loading" data-reveal>
          <div class="night-loader-line"></div>
          <p>{{ isSharedView ? '正在打开分享报告。' : '正在翻译今晚的战绩录像带。' }}</p>
        </section>

        <section v-else-if="!report" class="night-empty" data-reveal>
          <p class="night-kicker">Ready</p>
          <h2>生成一份像年度报告一样的开黑故事。</h2>
          <p class="muted">它会自动保存为一篇日记，之后可以按日期翻看、补评论，或者发分享链接给队友。</p>
        </section>

        <section
          v-else
          ref="captureEl"
          class="night-report"
          :class="{ 'is-capturing': capturing, 'comments-off': !commentsVisible }"
          aria-label="今晚报告内容"
        >
          <div class="night-saved-ribbon" data-reveal>
            <span>{{ isSharedView ? '分享报告' : '已自动保存' }} #{{ savedReportId || 'draft' }}</span>
            <strong>{{ savedMeta?.creator || 'anonymous' }}</strong>
            <small>{{ formatCreatedAt(savedMeta?.created_at) }}</small>
          </div>

          <div v-if="commentsVisible && comments.length" class="night-danmaku-layer" aria-label="评论弹幕">
            <div
              v-for="(item, index) in comments"
              :key="item.id || `${item.anchor_key}-${index}`"
              class="night-danmaku"
              :style="danmakuStyle(index)"
            >
              <span>{{ item.actor || 'anonymous' }}</span>
              <small v-if="item.anchor_label">{{ item.anchor_label }}</small>
              <strong>{{ item.body }}</strong>
            </div>
          </div>

          <div class="night-hero" data-reveal data-anchor="hero">
            <button type="button" class="comment-pin" @click="openComment('hero', hero.title || '开场总结')">
              {{ pinLabel('hero') }}
            </button>
            <p class="night-kicker">{{ hero.kicker || '今晚报告' }}</p>
            <h2>{{ hero.title || '今晚的峡谷账单来了' }}</h2>
            <p>{{ hero.subtitle || hero.mood || '今晚有人在发光，也有人在用生命照亮回家的路。' }}</p>
            <StickerLayer anchor-key="hero" />
          </div>

          <div v-if="summaryMetrics.length" class="night-metrics">
            <article
              v-for="(item, i) in summaryMetrics"
              :key="`${item.label}-${i}`"
              class="night-metric"
              :style="{ '--reveal-delay': `${i * 55}ms` }"
              data-reveal
            >
              <span>{{ item.label }}</span>
              <strong>{{ item.value }}</strong>
              <small>{{ item.caption || item.note }}</small>
            </article>
          </div>

          <div v-if="emptyState.title || emptyState.body" class="night-empty-state" data-reveal="slide-right">
            <h3>{{ emptyState.title || '今晚样本不足' }}</h3>
            <p>{{ emptyState.body || '先同步几局战绩，再回来生成报告。' }}</p>
          </div>

          <section v-if="timeline.length" class="night-story">
            <div class="night-track" aria-hidden="true"></div>
            <article
              v-for="(item, i) in timeline"
              :key="`${item.title}-${i}`"
              class="night-story-card"
              :class="toneClass(item.tone)"
              data-reveal="slide-right"
              :data-anchor="`timeline:${i}`"
            >
              <button type="button" class="comment-pin" @click="openComment(`timeline:${i}`, item.title || `第 ${i + 1} 局`)">
                {{ pinLabel(`timeline:${i}`) }}
              </button>
              <span class="night-time">{{ item.time || `第 ${i + 1} 局` }}</span>
              <h3>{{ item.title }}</h3>
              <p>{{ item.body }}</p>
              <StickerLayer :anchor-key="`timeline:${i}`" />
            </article>
          </section>

          <section v-if="awards.length" class="night-section">
            <div class="night-section-head" data-reveal>
              <p class="night-kicker">Awards</p>
              <h3>今晚颁奖台</h3>
            </div>
            <div class="night-awards">
              <article
                v-for="(award, i) in awards"
                :key="`${award.title}-${i}`"
                class="night-award"
                data-reveal="slide-right"
                :data-anchor="`award:${i}`"
              >
                <button type="button" class="comment-pin" @click="openComment(`award:${i}`, award.title || '奖项')">
                  {{ pinLabel(`award:${i}`) }}
                </button>
                <span>{{ award.title }}</span>
                <strong>{{ award.winner || award.player || '未揭晓' }}</strong>
                <p>{{ award.reason }}</p>
                <small v-if="award.metric">{{ award.metric }}</small>
                <StickerLayer :anchor-key="`award:${i}`" />
              </article>
            </div>
          </section>

          <section v-if="spotlights.length" class="night-section">
            <div class="night-section-head" data-reveal>
              <p class="night-kicker">Spotlight</p>
              <h3>玩家小传</h3>
            </div>
            <div class="night-spotlights">
              <article
                v-for="(item, i) in spotlights"
                :key="`${item.player}-${i}`"
                class="night-spotlight"
                data-reveal="slide-right"
                :data-anchor="`spotlight:${i}`"
              >
                <button type="button" class="comment-pin" @click="openComment(`spotlight:${i}`, item.player || '玩家小传')">
                  {{ pinLabel(`spotlight:${i}`) }}
                </button>
                <span>{{ item.player }}</span>
                <h4>{{ item.title }}</h4>
                <p>{{ item.body }}</p>
                <small v-if="item.stat">{{ item.stat }}</small>
                <StickerLayer :anchor-key="`spotlight:${i}`" />
              </article>
            </div>
          </section>

          <footer class="night-closing" data-reveal data-anchor="closing">
            <button type="button" class="comment-pin" @click="openComment('closing', closing.title || '收尾')">
              {{ pinLabel('closing') }}
            </button>
            <p class="night-kicker">End</p>
            <h3>{{ closing.title || '今晚收工' }}</h3>
            <p>{{ closing.body || '复盘到这里，下一把继续把锅甩给匹配机制。' }}</p>
            <StickerLayer anchor-key="closing" />
          </footer>
        </section>
      </main>
    </div>

    <div v-if="commentAnchor" class="comment-compose" role="dialog" aria-label="添加评论">
      <div class="comment-compose-panel">
        <div>
          <p class="night-kicker">Danmaku</p>
          <h3>发到：{{ commentAnchor.label }}</h3>
          <p class="muted">评论会以弹幕形式从页面上飘过，不再压住卡片内容。</p>
        </div>
        <textarea v-model="commentDraft" rows="3" maxlength="500" placeholder="写一句今晚的弹幕批注"></textarea>
        <div class="comment-compose-actions">
          <button type="button" class="ghost" :disabled="commenting" @click="closeComment">取消</button>
          <button type="button" :disabled="commenting || !commentDraft.trim()" @click="submitComment">
            {{ commenting ? '发送中' : '发弹幕' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, defineComponent, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  addNightReportComment,
  generateNightReport,
  getNightReport,
  getSharedNightReport,
  listNightReports,
  MODE_OPTIONS,
  saveNightReport,
  shareNightReport,
  statsQuery,
  statsTimeRangeFromStorage,
  statsTimeRangeToStorage
} from '../api/http'
import { useStatsQueryReload } from '../composables/useStatsQueryReload'
import { useScrollReveal } from '../composables/useScrollReveal'
import { copyElementAsImage } from '../utils/copyAsImage'

const route = useRoute()
const viewEl = ref(null)
const captureEl = ref(null)
const mode = ref('all')
const loading = ref(false)
const saving = ref(false)
const sharing = ref(false)
const copying = ref(false)
const capturing = ref(false)
const commenting = ref(false)
const commentsVisible = ref(true)
const diaryOpen = ref(false)
const report = ref(null)
const rawAnswer = ref('')
const currentQuery = ref({})
const savedReportId = ref(null)
const savedMeta = ref(null)
const history = ref([])
const selectedHistoryId = ref('')
const comments = ref([])
const commentAnchor = ref(null)
const commentDraft = ref('')
const error = ref('')
const copyTip = ref('')
const saveStatus = ref('')
const shareInfo = ref(null)
const range = ref(readRange())
const { refreshReveal } = useScrollReveal(viewEl)

const isSharedView = computed(() => route.name === 'night-report-share')
const hasTimeRange = computed(() => range.value.game_creation_from != null || range.value.game_creation_to != null)
const hero = computed(() => report.value?.hero || {})
const summaryMetrics = computed(() => asArray(report.value?.summary_metrics))
const timeline = computed(() => asArray(report.value?.timeline))
const awards = computed(() => asArray(report.value?.awards))
const spotlights = computed(() => asArray(report.value?.player_spotlights))
const closing = computed(() => report.value?.closing || {})
const emptyState = computed(() => report.value?.empty_state || {})
const reportTitle = computed(() => hero.value.title || closing.value.title || '今晚报告')

const scopeLabel = computed(() => {
  if (isSharedView.value) return savedMeta.value ? `来自 ${savedMeta.value.creator || 'anonymous'} 的报告` : '正在读取分享报告'
  if (savedReportId.value) return `已保存报告 · ${savedMeta.value?.title || reportTitle.value}`
  const modeLabel = MODE_OPTIONS.find((m) => m.value === mode.value)?.label || mode.value
  const rangeLabel = hasTimeRange.value
    ? `${formatMs(range.value.game_creation_from) || '更早'} 至 ${formatMs(range.value.game_creation_to) || '现在'}`
    : '全部时间'
  return `${rangeLabel} · ${modeLabel}`
})

const saveStatusLabel = computed(() => {
  if (saveStatus.value === 'saving') return '报告生成成功，正在自动保存。'
  if (saveStatus.value === 'saved') return `已自动保存为 #${savedReportId.value}，可以评论或分享。`
  if (saveStatus.value === 'failed') return '报告已生成，但自动保存失败；请重新生成。'
  return ''
})

const shareLink = computed(() => {
  const explicit = shareInfo.value?.share_url || ''
  if (explicit) return explicit
  const path = shareInfo.value?.share_path
    || (savedMeta.value?.share_token ? `/night-report/share/${savedMeta.value.share_token}` : '')
  if (!path) return ''
  try {
    return new URL(path, window.location.origin).href
  } catch {
    return path
  }
})

const diaryGroups = computed(() => {
  const groups = new Map()
  history.value.forEach((item) => {
    const key = diaryDateKey(item)
    if (!groups.has(key)) {
      groups.set(key, { key, label: diaryDateLabel(key), items: [] })
    }
    groups.get(key).items.push(item)
  })
  return Array.from(groups.values())
})

const StickerLayer = defineComponent({
  props: {
    anchorKey: { type: String, required: true }
  },
  setup(props) {
    void props
    return () => null
  }
})

function asArray(value) {
  return Array.isArray(value) ? value : []
}

function readRange() {
  return statsTimeRangeFromStorage()
}

function refreshRangeState() {
  range.value = readRange()
}

function formatMs(ms) {
  if (ms == null || !Number.isFinite(Number(ms))) return ''
  const d = new Date(Number(ms))
  if (Number.isNaN(d.getTime())) return ''
  return `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function formatCreatedAt(raw) {
  if (!raw) return ''
  const text = String(raw)
  if (text.length >= 16) return `${text.slice(5, 10)} ${text.slice(11, 16)}`
  return text
}

function pad(n) {
  return String(n).padStart(2, '0')
}

function tonightRangeMs() {
  const now = new Date()
  const y = now.getFullYear()
  const m = now.getMonth()
  const d = now.getDate()
  const t = now.getTime()
  const todayStart = new Date(y, m, d, 0, 0, 0, 0)
  const todayFour = new Date(y, m, d, 4, 0, 0, 0)
  const todayEighteen = new Date(y, m, d, 18, 0, 0, 0)
  const yesterdayEighteen = new Date(y, m, d - 1, 18, 0, 0, 0)
  if (t >= todayStart.getTime() && t < todayFour.getTime()) {
    return { from: yesterdayEighteen.getTime(), to: t }
  }
  if (t >= todayFour.getTime() && t < todayEighteen.getTime()) {
    return { from: yesterdayEighteen.getTime(), to: todayFour.getTime() }
  }
  return { from: todayEighteen.getTime(), to: t }
}

function setTonightRange() {
  const r = tonightRangeMs()
  statsTimeRangeToStorage(r.from, r.to)
  refreshRangeState()
  copyTip.value = '已切换到今晚时间范围，重新生成即可。'
}

function resetSavedState() {
  savedReportId.value = null
  savedMeta.value = null
  selectedHistoryId.value = ''
  comments.value = []
  commentAnchor.value = null
  commentDraft.value = ''
  saveStatus.value = ''
  shareInfo.value = null
}

function clearCurrentReport() {
  report.value = null
  rawAnswer.value = ''
  currentQuery.value = {}
  resetSavedState()
  error.value = ''
  copyTip.value = ''
}

function handleScopeChanged() {
  if (isSharedView.value) return
  refreshRangeState()
  clearCurrentReport()
  refreshReveal({ reset: true })
}

function handleModeChanged() {
  if (isSharedView.value) return
  clearCurrentReport()
  refreshReveal({ reset: true })
}

async function loadReport() {
  if (loading.value || saving.value || isSharedView.value) return
  loading.value = true
  error.value = ''
  copyTip.value = ''
  saveStatus.value = ''
  report.value = null
  rawAnswer.value = ''
  resetSavedState()
  refreshRangeState()
  const query = statsQuery({ mode: mode.value })
  currentQuery.value = query
  try {
    const res = await generateNightReport({
      tone: 'light_roast',
      time_range_override: query,
      debug: false
    })
    if (!res.ok) throw new Error(res.error || '生成失败')
    report.value = res.data || null
    rawAnswer.value = res.raw_answer || ''
    await nextTick()
    await refreshReveal({ reset: true })
    await autoSaveCurrentReport()
  } catch (e) {
    error.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    loading.value = false
    await nextTick()
    await refreshReveal({ reset: true })
  }
}

async function autoSaveCurrentReport() {
  if (!report.value || saving.value || savedReportId.value) return
  saving.value = true
  saveStatus.value = 'saving'
  try {
    const res = await saveNightReport({
      title: reportTitle.value,
      report: report.value,
      query: currentQuery.value || statsQuery({ mode: mode.value }),
      raw_answer: rawAnswer.value
    })
    if (!res.ok) throw new Error(res.error || '保存失败')
    applySavedReport(res.data.report)
    saveStatus.value = 'saved'
    await loadHistory()
  } catch (e) {
    saveStatus.value = 'failed'
    error.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    saving.value = false
  }
}

async function loadHistory() {
  if (isSharedView.value) return
  try {
    const res = await listNightReports(100)
    if (res.ok) history.value = res.data?.reports || []
  } catch {
    /* history is optional */
  }
}

async function toggleDiary() {
  diaryOpen.value = !diaryOpen.value
  if (diaryOpen.value && !history.value.length) {
    await loadHistory()
  }
}

async function selectHistory(id) {
  selectedHistoryId.value = String(id || '')
  await loadSelectedHistory()
  diaryOpen.value = false
}

async function loadSelectedHistory() {
  const id = Number(selectedHistoryId.value)
  if (!id || loading.value) return
  loading.value = true
  error.value = ''
  copyTip.value = ''
  saveStatus.value = ''
  try {
    const res = await getNightReport(id)
    if (!res.ok) throw new Error(res.error || '读取失败')
    applySavedReport(res.data.report)
  } catch (e) {
    error.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    loading.value = false
    await nextTick()
    await refreshReveal({ reset: true })
  }
}

async function loadSharedReport(token) {
  if (!token || loading.value) return
  loading.value = true
  error.value = ''
  copyTip.value = ''
  saveStatus.value = ''
  try {
    const res = await getSharedNightReport(token)
    if (!res.ok) throw new Error(res.error || '分享报告读取失败')
    applySavedReport(res.data.report)
    shareInfo.value = {
      share_token: token,
      share_path: `/night-report/share/${token}`
    }
  } catch (e) {
    error.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    loading.value = false
    await nextTick()
    await refreshReveal({ reset: true })
  }
}

function applySavedReport(row) {
  report.value = row?.data || null
  rawAnswer.value = row?.raw_answer || ''
  currentQuery.value = row?.query || {}
  savedReportId.value = row?.id || null
  savedMeta.value = row || null
  comments.value = asArray(row?.comments)
  selectedHistoryId.value = row?.id ? String(row.id) : ''
  shareInfo.value = row?.share_token ? { share_token: row.share_token, share_path: `/night-report/share/${row.share_token}` } : null
  commentAnchor.value = null
  commentDraft.value = ''
}

function diaryDateKey(item) {
  const raw = String(item?.created_at || '')
  return raw.length >= 10 ? raw.slice(0, 10) : 'unknown'
}

function diaryDateLabel(key) {
  if (key === 'unknown') return '未记录日期'
  const today = new Date()
  const todayKey = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`
  if (key === todayKey) return '今天'
  const [, m, d] = key.split('-')
  return `${Number(m)}月${Number(d)}日`
}

function diaryEntryTime(item) {
  const raw = String(item?.created_at || '')
  return raw.length >= 16 ? raw.slice(11, 16) : `#${item?.id || ''}`
}

function diaryEntryScope(item) {
  const query = item?.query || {}
  const modeLabel = MODE_OPTIONS.find((m) => m.value === query.mode)?.label || query.mode || '全部'
  const hasRange = query.game_creation_from != null || query.game_creation_to != null
  return hasRange ? `${modeLabel} · ${formatMs(query.game_creation_from) || '更早'}-${formatMs(query.game_creation_to) || '现在'}` : `${modeLabel} · 全部时间`
}

function anchorComments(anchorKey) {
  return comments.value.filter((item) => item.anchor_key === anchorKey)
}

function pinLabel(anchorKey) {
  const count = anchorComments(anchorKey).length
  if (!savedReportId.value) return '保存后弹幕'
  return count ? `弹幕 ${count}` : '发弹幕'
}

function openComment(anchorKey, label) {
  if (!savedReportId.value) {
    copyTip.value = '报告保存后才能把弹幕发到具体段落。'
    return
  }
  commentAnchor.value = { key: anchorKey, label }
  commentDraft.value = ''
}

function danmakuStyle(index) {
  const lanes = 6
  const lane = index % lanes
  const duration = 13 + (index % 5) * 1.4
  const delay = -((index * 2.7) % duration)
  return {
    '--danmaku-lane': lane,
    '--danmaku-duration': `${duration.toFixed(1)}s`,
    '--danmaku-delay': `${delay.toFixed(1)}s`
  }
}

function closeComment() {
  if (commenting.value) return
  commentAnchor.value = null
  commentDraft.value = ''
}

async function submitComment() {
  if (!savedReportId.value || !commentAnchor.value || commenting.value) return
  const body = commentDraft.value.trim()
  if (!body) return
  commenting.value = true
  error.value = ''
  try {
    const res = await addNightReportComment(savedReportId.value, {
      anchor_key: commentAnchor.value.key,
      anchor_label: commentAnchor.value.label,
      body
    })
    if (!res.ok) throw new Error(res.error || '评论失败')
    comments.value = [...comments.value, res.data.comment]
    commentAnchor.value = null
    commentDraft.value = ''
    copyTip.value = '弹幕已发出。'
  } catch (e) {
    error.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    commenting.value = false
    await nextTick()
    await refreshReveal({ reset: false })
  }
}

async function shareCurrentReport() {
  if (!savedReportId.value || sharing.value) return
  sharing.value = true
  error.value = ''
  copyTip.value = ''
  try {
    const res = await shareNightReport(savedReportId.value)
    if (!res.ok) throw new Error(res.error || '分享失败')
    shareInfo.value = res.data || {}
    if (savedMeta.value) {
      savedMeta.value = { ...savedMeta.value, share_token: res.data.share_token, shared_at: res.data.shared_at || savedMeta.value.shared_at }
    }
    const link = shareLink.value
    if (navigator.clipboard?.writeText && link) {
      await navigator.clipboard.writeText(link)
      copyTip.value = '分享链接已复制。'
    } else {
      copyTip.value = '分享链接已生成。'
    }
    await loadHistory()
  } catch (e) {
    error.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    sharing.value = false
  }
}

function waitForFrame() {
  return new Promise((resolve) => window.requestAnimationFrame(resolve))
}

async function copyReportImage() {
  if (!captureEl.value || copying.value) return
  copying.value = true
  capturing.value = true
  copyTip.value = ''
  try {
    await nextTick()
    await refreshReveal({ reset: false })
    await waitForFrame()
    await waitForFrame()
    const { via } = await copyElementAsImage(captureEl.value, {
      backgroundColor: '#eef3f9',
      filename: `lol-night-report-${Date.now()}.png`
    })
    copyTip.value = via === 'clipboard' ? '截图已复制到剪贴板。' : '剪贴板不可用，已下载 PNG。'
  } catch (e) {
    copyTip.value = e?.message || '复制截图失败'
  } finally {
    capturing.value = false
    copying.value = false
  }
}

function toneClass(tone) {
  const value = String(tone || 'neutral').toLowerCase()
  return ['win', 'loss', 'chaos', 'highlight'].includes(value) ? `is-${value}` : 'is-neutral'
}

useStatsQueryReload(handleScopeChanged)

onMounted(async () => {
  refreshRangeState()
  if (isSharedView.value) {
    await loadSharedReport(String(route.params.token || ''))
  } else {
    await loadHistory()
  }
})

watch(
  () => route.params.token,
  async (token) => {
    if (isSharedView.value) {
      clearCurrentReport()
      await loadSharedReport(String(token || ''))
    }
  }
)
</script>

<style scoped>
.night-page {
  max-width: 1180px;
  margin: 0 auto;
  overflow-x: clip;
}

.night-page.is-shared-view {
  max-width: 1040px;
}

.night-console {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 18px;
  align-items: center;
}

.night-console h1,
.night-empty h2,
.night-hero h2 {
  margin: 0;
  letter-spacing: 0;
}

.night-console-copy {
  min-width: 0;
}

.night-kicker {
  margin: 0 0 6px;
  color: var(--accent, #3f7fa8);
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.night-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
  align-items: end;
}

.night-diary-trigger {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.night-diary-trigger span {
  min-width: 20px;
  height: 20px;
  display: inline-grid;
  place-items: center;
  padding: 0 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.66);
  color: var(--button-ink, #245b86);
  font-size: 12px;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.82);
}

.night-field {
  display: grid;
  gap: 5px;
  min-width: 150px;
}

.night-field span {
  color: var(--muted);
  font-size: 12px;
}

.night-link-button {
  min-height: 38px;
  display: inline-flex;
  align-items: center;
  padding: 7px 14px;
  border-radius: 999px;
  color: var(--button-ink, #245b86);
  text-decoration: none;
  background: var(--button-glass, rgba(255, 255, 255, 0.64));
  border: 1px solid rgba(63, 127, 168, 0.22);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}

.night-range-note,
.night-status {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin: 0;
  color: var(--muted);
}

.night-status {
  color: var(--accent);
  font-size: 13px;
}

.night-status a {
  color: var(--button-ink, #245b86);
  word-break: break-all;
}

.night-error {
  margin-top: 14px;
  color: #b0283c;
  border-color: rgba(220, 72, 90, 0.26);
}

.night-console.card {
  box-shadow:
    0 10px 34px rgba(42, 76, 104, 0.08),
    0 0 0 1px rgba(31, 47, 69, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.98),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
}

.night-console.card:hover {
  box-shadow:
    0 12px 38px rgba(42, 76, 104, 0.09),
    0 0 0 1px rgba(31, 47, 69, 0.1),
    inset 0 1px 0 rgba(255, 255, 255, 0.98),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
}

.night-diary-backdrop {
  position: fixed;
  inset: 0;
  z-index: 70;
  display: flex;
  justify-content: flex-end;
  padding: 18px;
  background: rgba(236, 245, 252, 0.2);
  backdrop-filter: blur(5px);
  -webkit-backdrop-filter: blur(5px);
}

.night-diary-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  align-items: start;
  margin-top: 18px;
}

.night-page.is-shared-view .night-diary-layout {
  grid-template-columns: 1fr;
}

.night-diary {
  width: min(360px, calc(100vw - 36px));
  max-height: calc(100vh - 36px);
  overflow: auto;
  padding: 14px;
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.72);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.68), rgba(242, 249, 255, 0.28)),
    radial-gradient(circle at 16% 8%, rgba(255, 255, 255, 0.92), transparent 34%);
  box-shadow:
    0 14px 44px rgba(42, 76, 104, 0.12),
    0 0 0 1px rgba(31, 47, 69, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.94),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
  backdrop-filter: blur(34px) saturate(1.55);
  -webkit-backdrop-filter: blur(34px) saturate(1.55);
}

.night-diary-popover {
  align-self: flex-start;
  animation: diaryPanelIn 220ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.night-diary-head {
  padding: 4px 4px 12px;
  border-bottom: 1px solid rgba(52, 67, 86, 0.1);
}

.night-diary-head h2 {
  margin: 0 0 4px;
  font-size: 20px;
  color: #1d2c36;
}

.night-diary-head small,
.night-diary-date span,
.night-diary-entry small {
  color: var(--muted, #6e6e73);
}

.night-diary-groups {
  display: grid;
  gap: 14px;
  margin-top: 14px;
}

.night-diary-day {
  position: relative;
  display: grid;
  gap: 8px;
  padding-left: 16px;
}

.night-diary-day::before {
  content: "";
  position: absolute;
  left: 5px;
  top: 8px;
  bottom: 8px;
  width: 2px;
  border-radius: 999px;
  background: linear-gradient(180deg, rgba(69, 145, 255, 0.2), rgba(69, 145, 255, 0.74), rgba(205, 160, 64, 0.42));
  box-shadow: 0 0 18px rgba(72, 150, 216, 0.22);
}

.night-diary-date {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: baseline;
  color: #1d2c36;
}

.night-diary-entry {
  position: relative;
  display: grid;
  gap: 4px;
  width: 100%;
  min-height: 74px;
  padding: 10px 12px;
  border-radius: 12px;
  text-align: left;
  color: #263844;
  background: rgba(255, 255, 255, 0.42);
  border: 1px solid rgba(255, 255, 255, 0.66);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}

.night-diary-entry::before {
  content: "";
  position: absolute;
  left: -16px;
  top: 16px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #78a9c7;
  box-shadow: 0 0 0 4px rgba(120, 169, 199, 0.13);
}

.night-diary-entry:hover:not(:disabled),
.night-diary-entry.active {
  background: rgba(255, 255, 255, 0.78);
  border-color: rgba(63, 127, 168, 0.26);
  color: var(--button-ink, #245b86);
  transform: translateX(2px);
}

.night-diary-entry span {
  color: var(--accent, #3f7fa8);
  font-size: 12px;
  font-weight: 800;
}

.night-diary-entry strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.night-diary-empty {
  margin-top: 14px;
  padding: 14px;
  border-radius: 12px;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.38);
}

.night-loading,
.night-empty {
  min-height: 320px;
  display: grid;
  place-items: center;
  text-align: center;
  border: 1px solid rgba(255, 255, 255, 0.62);
  border-radius: 18px;
  background:
    linear-gradient(135deg, rgba(255, 255, 255, 0.58), rgba(255, 255, 255, 0.22)),
    radial-gradient(circle at 30% 20%, rgba(255, 255, 255, 0.86), transparent 34%);
  box-shadow:
    0 12px 42px rgba(62, 95, 120, 0.08),
    0 0 0 1px rgba(31, 47, 69, 0.06),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
  overflow: hidden;
}

.night-empty {
  align-content: center;
  padding: 40px;
}

.night-empty p {
  max-width: 620px;
  margin-left: auto;
  margin-right: auto;
}

.night-loader-line {
  width: min(360px, 70vw);
  height: 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.5);
  overflow: hidden;
}

.night-loader-line::after {
  content: "";
  display: block;
  width: 42%;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, rgba(63, 127, 168, 0), rgba(63, 127, 168, 0.85), rgba(166, 132, 55, 0.7));
  animation: reportScan 1.2s ease-in-out infinite alternate;
}

.night-report {
  position: relative;
  padding: 0 0 28px;
}

.night-report.is-capturing [data-reveal],
.night-report.is-capturing [data-reveal="slide-right"] {
  opacity: 1 !important;
  transform: none !important;
  filter: none !important;
  transition: none !important;
  animation: none !important;
}

.night-report.is-capturing [data-reveal="slide-right"]::after {
  opacity: 0 !important;
}

.night-report.is-capturing .night-sticker {
  opacity: 1 !important;
  transform: none !important;
  transition: none !important;
}

.night-report.comments-off .night-stickers {
  display: none;
}

.night-report.comments-off .night-danmaku-layer {
  display: none;
}

.night-danmaku-layer {
  position: sticky;
  top: 82px;
  z-index: 16;
  height: 154px;
  margin-bottom: -154px;
  overflow: hidden;
  pointer-events: none;
  mask-image: linear-gradient(90deg, transparent 0%, #000 8%, #000 92%, transparent 100%);
}

.night-danmaku {
  position: absolute;
  top: calc(var(--danmaku-lane) * 24px);
  left: 100%;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: min(520px, 76vw);
  padding: 7px 12px;
  border-radius: 999px;
  white-space: nowrap;
  color: rgba(30, 46, 58, 0.86);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.82), rgba(235, 247, 255, 0.46)),
    radial-gradient(circle at 18% 20%, rgba(255, 255, 255, 0.9), transparent 42%);
  border: 1px solid rgba(255, 255, 255, 0.78);
  box-shadow:
    0 8px 24px rgba(42, 76, 104, 0.1),
    inset 0 1px 0 rgba(255, 255, 255, 0.92),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
  backdrop-filter: blur(22px) saturate(1.42);
  -webkit-backdrop-filter: blur(22px) saturate(1.42);
  animation: danmakuFloat var(--danmaku-duration, 14s) linear var(--danmaku-delay, 0s) infinite;
}

.night-danmaku span {
  color: #2f79a3;
  font-size: 12px;
  font-weight: 800;
}

.night-danmaku small {
  color: rgba(69, 86, 98, 0.58);
  font-size: 12px;
}

.night-danmaku strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
}

.night-report.is-capturing .night-danmaku {
  animation: none !important;
  transform: translateX(calc(-42vw - (var(--danmaku-lane) * 36px))) !important;
}

.night-saved-ribbon {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin: 0 0 14px;
  padding: 8px 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.62);
  border: 1px solid rgba(255, 255, 255, 0.72);
  color: #405d6d;
  box-shadow:
    0 8px 24px rgba(61, 96, 122, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
}

.night-saved-ribbon small {
  color: var(--muted);
}

.night-hero,
.night-empty-state,
.night-closing {
  position: relative;
  overflow: hidden;
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.62);
  background:
    radial-gradient(circle at 18% 18%, rgba(255, 255, 255, 0.96), transparent 34%),
    linear-gradient(135deg, rgba(255, 255, 255, 0.68), rgba(229, 245, 255, 0.26));
  box-shadow:
    0 14px 48px rgba(55, 90, 120, 0.08),
    0 0 0 1px rgba(31, 47, 69, 0.06),
    inset 0 1px 0 rgba(255, 255, 255, 0.94),
    inset 0 -1px 0 rgba(63, 127, 168, 0.1);
  backdrop-filter: blur(28px) saturate(1.42);
  -webkit-backdrop-filter: blur(28px) saturate(1.42);
}

.night-hero {
  min-height: 300px;
  display: grid;
  align-content: center;
  padding: clamp(36px, 7vw, 84px);
}

.night-hero h2 {
  font-size: clamp(42px, 8vw, 92px);
  line-height: 0.96;
  color: rgba(26, 42, 52, 0.74);
}

.night-hero > p:not(.night-kicker) {
  max-width: 760px;
  margin: 18px 0 0;
  color: rgba(42, 58, 68, 0.62);
  font-size: clamp(16px, 2vw, 22px);
}

.night-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-top: 14px;
}

.night-metric,
.night-story-card,
.night-award,
.night-spotlight {
  position: relative;
  border: 1px solid rgba(255, 255, 255, 0.64);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.66), rgba(245, 250, 255, 0.28)),
    radial-gradient(circle at var(--scroll-reveal-lens-position, 18% 16%), rgba(255, 255, 255, 0.82), transparent 34%);
  box-shadow:
    0 10px 34px rgba(55, 90, 120, var(--scroll-card-shadow-alpha, 0.08)),
    0 0 0 1px rgba(31, 47, 69, 0.05),
    inset 0 1px 0 rgba(255, 255, 255, 0.9),
    inset 0 -1px 0 rgba(60, 90, 130, 0.08);
  backdrop-filter: blur(24px) saturate(1.34) contrast(1.03);
  -webkit-backdrop-filter: blur(24px) saturate(1.34) contrast(1.03);
}

.night-metric {
  min-height: 108px;
  padding: 18px;
  border-radius: 12px;
}

.night-metric span,
.night-award span,
.night-spotlight span,
.night-time {
  color: rgba(64, 82, 94, 0.68);
  font-size: 12px;
  font-weight: 800;
}

.night-metric strong {
  display: block;
  margin-top: 10px;
  color: #243440;
  font-size: 36px;
  line-height: 1;
}

.night-metric small,
.night-award small,
.night-spotlight small {
  display: block;
  margin-top: 8px;
  color: var(--muted);
}

.night-empty-state {
  margin-top: 18px;
  padding: 24px;
}

.night-story {
  position: relative;
  display: grid;
  gap: 22px;
  margin-top: 36px;
  padding: 6px 0;
}

.night-track {
  position: absolute;
  left: 50%;
  top: 0;
  bottom: 0;
  width: 2px;
  transform: translateX(-50%);
  background: linear-gradient(180deg, rgba(69, 145, 255, 0.16), rgba(69, 145, 255, 0.92), rgba(205, 160, 64, 0.72), rgba(69, 145, 255, 0.1));
  box-shadow: 0 0 26px rgba(86, 160, 255, 0.34);
}

.night-story-card {
  width: min(620px, calc(50% - 34px));
  min-height: 116px;
  padding: 24px;
  border-radius: 14px;
}

.night-story-card:nth-child(odd) {
  justify-self: end;
}

.night-story-card.is-win {
  border-left: 4px solid #4b9d86;
}

.night-story-card.is-loss {
  border-left: 4px solid #de4056;
}

.night-story-card.is-chaos,
.night-story-card.is-highlight {
  border-left: 4px solid #cfa452;
}

.night-story-card h3,
.night-award strong,
.night-spotlight h4,
.night-closing h3 {
  margin: 6px 0 8px;
  color: #1d2c36;
}

.night-story-card p,
.night-award p,
.night-spotlight p,
.night-closing p {
  margin: 0;
  color: rgba(45, 63, 76, 0.72);
  line-height: 1.65;
}

.night-section {
  margin-top: 42px;
}

.night-section-head {
  margin-bottom: 14px;
}

.night-section-head h3 {
  margin: 0;
  color: #1d2c36;
}

.night-awards,
.night-spotlights {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.night-award,
.night-spotlight {
  min-height: 150px;
  padding: 22px;
  border-radius: 14px;
}

.night-award strong {
  display: block;
  font-size: 24px;
}

.night-closing {
  margin-top: 42px;
  padding: 34px;
}

.comment-pin {
  position: absolute;
  right: 14px;
  top: 14px;
  z-index: 5;
  padding: 7px 10px;
  border-radius: 999px;
  font-size: 12px;
}

.night-stickers {
  position: absolute;
  z-index: 4;
  right: 16px;
  bottom: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: min(260px, calc(100% - 32px));
  pointer-events: none;
}

.night-sticker {
  position: relative;
  min-width: 190px;
  padding: 10px 12px;
  border-radius: 16px 16px 16px 4px;
  border: 1px solid rgba(62, 128, 170, 0.26);
  background:
    linear-gradient(135deg, rgba(255, 255, 255, 0.96), rgba(235, 247, 255, 0.82)),
    radial-gradient(circle at 20% 10%, rgba(255, 255, 255, 0.9), transparent 42%);
  box-shadow: 0 14px 42px rgba(52, 86, 118, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(24px) saturate(1.32);
  -webkit-backdrop-filter: blur(24px) saturate(1.32);
  transform: translateX(calc(var(--sticker-i) * -8px)) rotate(var(--sticker-tilt));
}

.night-sticker::before {
  content: "";
  position: absolute;
  left: 10px;
  top: 10px;
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: linear-gradient(135deg, #5aa5d8, #d0a24c);
  box-shadow: 0 0 14px rgba(70, 148, 210, 0.42);
}

.night-sticker span {
  display: block;
  margin: 0 0 4px 14px;
  color: #2f79a3;
  font-size: 12px;
  font-weight: 800;
}

.night-sticker p {
  margin: 0;
  color: #273c48;
  font-size: 13px;
  line-height: 1.45;
}

.night-sticker small {
  display: block;
  margin-top: 6px;
  color: rgba(70, 88, 100, 0.58);
  font-size: 11px;
}

.comment-compose {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: grid;
  place-items: center;
  padding: 18px;
  background: rgba(238, 246, 252, 0.56);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
}

.comment-compose-panel {
  width: min(520px, 100%);
  display: grid;
  gap: 14px;
  padding: 20px;
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.72);
  background: rgba(255, 255, 255, 0.82);
  box-shadow: 0 26px 90px rgba(42, 76, 104, 0.2);
}

.comment-compose-panel h3 {
  margin: 0;
}

.comment-compose-panel textarea {
  width: 100%;
  resize: vertical;
}

.comment-compose-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

[data-reveal] {
  opacity: 0;
  transform: translateY(20px);
  transition:
    opacity 520ms ease,
    transform 640ms cubic-bezier(0.2, 0.8, 0.2, 1),
    filter 520ms ease;
  transition-delay: var(--reveal-delay, 0ms);
}

[data-reveal].is-visible {
  opacity: 1;
  transform: none;
}

[data-reveal="slide-right"] {
  opacity: var(--scroll-reveal-opacity, 0.3);
  transform: var(--scroll-reveal-transform, translate3d(42px, 10px, 0) scale(0.985));
  filter: var(--scroll-reveal-filter, saturate(0.96) blur(1px));
  transition: none;
}

[data-reveal="slide-right"]::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  opacity: var(--scroll-reveal-sheen-opacity, 0);
  background: radial-gradient(circle at var(--scroll-reveal-sheen-position, 80% 20%), rgba(255, 255, 255, 0.68), transparent 38%);
  pointer-events: none;
}

[data-reveal="slide-right"].is-visible {
  opacity: 1;
  transform: none;
  filter: none;
}

@keyframes reportScan {
  from {
    transform: translateX(-10%);
  }
  to {
    transform: translateX(170%);
  }
}

@keyframes diaryPanelIn {
  from {
    opacity: 0;
    transform: translateX(18px) scale(0.98);
    filter: blur(4px);
  }
  to {
    opacity: 1;
    transform: translateX(0) scale(1);
    filter: none;
  }
}

@keyframes danmakuFloat {
  from {
    transform: translateX(0);
  }
  to {
    transform: translateX(calc(-100vw - 100% - 160px));
  }
}

.diary-pop-enter-active,
.diary-pop-leave-active {
  transition:
    opacity 180ms ease,
    backdrop-filter 180ms ease;
}

.diary-pop-enter-from,
.diary-pop-leave-to {
  opacity: 0;
  backdrop-filter: blur(0);
}

@media (prefers-reduced-motion: reduce) {
  [data-reveal],
  [data-reveal="slide-right"] {
    opacity: 1 !important;
    transform: none !important;
    filter: none !important;
    transition: none !important;
  }

  .night-loader-line::after {
    animation: none;
  }

  .night-danmaku {
    animation: none;
    transform: translateX(0);
  }
}

:global(html[data-motion="off"]) [data-reveal],
:global(html[data-motion="off"]) [data-reveal="slide-right"] {
  opacity: 1 !important;
  transform: none !important;
  filter: none !important;
  transition: none !important;
}

:global(html[data-motion="off"]) .night-danmaku {
  animation: none !important;
  transform: translateX(0) !important;
}

@media (max-width: 1080px) {
  .night-diary-layout {
    grid-template-columns: 1fr;
  }

  .night-diary-popover .night-diary-groups {
    grid-auto-flow: row;
    grid-auto-columns: initial;
    overflow-x: visible;
    padding-bottom: 0;
  }
}

@media (max-width: 900px) {
  .night-console {
    grid-template-columns: 1fr;
  }

  .night-actions {
    justify-content: flex-start;
  }

  .night-field {
    min-width: min(100%, 220px);
  }

  .night-metrics,
  .night-awards,
  .night-spotlights {
    grid-template-columns: 1fr;
  }

  .night-track {
    left: 12px;
  }

  .night-story-card,
  .night-story-card:nth-child(odd) {
    width: auto;
    justify-self: stretch;
    margin-left: 28px;
  }

  .night-hero {
    min-height: 260px;
    padding: 34px 20px;
  }

  .comment-pin {
    position: static;
    width: fit-content;
    margin-bottom: 12px;
  }

  .night-stickers {
    position: static;
    width: 100%;
    margin-top: 14px;
  }

  .night-sticker {
    transform: none;
  }
}

@media (max-width: 560px) {
  .night-diary-backdrop {
    padding: 10px;
  }

  .night-diary {
    width: 100%;
    max-height: calc(100vh - 20px);
  }

  .night-actions > *,
  .night-link-button {
    width: 100%;
    justify-content: center;
  }

  .night-danmaku-layer {
    top: 12px;
    height: 132px;
    margin-bottom: -132px;
  }

  .night-danmaku {
    max-width: 82vw;
  }
}
</style>
