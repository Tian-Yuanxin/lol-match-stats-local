<template>
  <div ref="viewEl" class="night-page" :class="{ 'is-shared-view': isSharedView, 'is-presentation-mode': isPresentationMode }">
    <button
      v-if="isPresentationMode && !isSharedView"
      type="button"
      class="night-exit-share"
      @click="exitPresentationMode"
    >
      退出分享模式
    </button>

    <section v-if="!isPresentationMode || !report" class="night-console card" data-reveal>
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
        <button type="button" class="ghost" :disabled="!report" @click="enterPresentationMode">
          分享模式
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
        <a v-if="shareLink" :href="presentationLink || shareLink" target="_blank" rel="noreferrer">{{ presentationLink || shareLink }}</a>
        <span v-if="copyTip">{{ copyTip }}</span>
      </div>
    </section>

    <p v-if="error" class="night-error card" data-reveal>{{ error }}</p>

    <Transition name="diary-pop">
      <div v-if="!isSharedView && diaryOpen" class="night-diary-backdrop" @click.self="diaryOpen = false">
        <aside class="night-diary night-diary-popover" aria-label="历史报告封面墙">
          <div class="night-diary-head">
            <div>
              <p class="night-kicker">Diary Shelf</p>
              <h2>报告封面墙</h2>
              <small>{{ history.length ? `${history.length} 份已保存报告` : '生成后会自动保存在这里' }}</small>
            </div>
            <button type="button" class="night-diary-close" aria-label="关闭报告日记" @click="diaryOpen = false">×</button>
          </div>

          <div v-if="history.length" class="night-diary-tools">
            <label class="night-diary-search">
              <span>查找</span>
              <input v-model="diarySearch" type="search" placeholder="标题、日期、玩家" />
            </label>
            <label class="night-diary-filter">
              <span>玩法</span>
              <select v-model="diaryMode">
                <option value="all">全部</option>
                <option v-for="m in diaryModeOptions" :key="m.value" :value="m.value">
                  {{ m.label }}
                </option>
              </select>
            </label>
          </div>

          <div v-if="diaryMonthGroups.length" class="night-diary-shelf">
            <section v-for="group in diaryMonthGroups" :key="group.key" class="night-diary-month">
              <div class="night-diary-month-head">
                <strong>{{ group.label }}</strong>
                <span>{{ group.items.length }} 份</span>
              </div>
              <div class="night-cover-grid">
                <button
                  v-for="(item, index) in group.items"
                  :key="item.id"
                  type="button"
                  class="night-diary-cover"
                  :class="[diaryCoverToneClass(item), { active: String(item.id) === String(selectedHistoryId) }]"
                  :style="diaryCoverStyle(item, index)"
                  :disabled="loading"
                  @click="selectHistory(item.id)"
                >
                  <span class="cover-kicker">{{ diaryReportModeLabel(item) }}</span>
                  <span class="cover-date">{{ diaryCoverDate(item) }}</span>
                  <span class="cover-weekday">{{ diaryCoverWeekday(item) }}</span>
                  <strong>{{ diaryCoverTitle(item) }}</strong>
                  <p>{{ diaryCoverLine(item) }}</p>
                  <small>{{ diaryEntryScope(item) }}</small>
                </button>
              </div>
            </section>
          </div>

          <div v-else class="night-diary-empty">
            <p>{{ history.length ? '没有找到匹配的报告。' : '还没有历史报告。生成第一份后，这里会变成按月份排列的报告封面墙。' }}</p>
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

          <nav v-if="reportChapters.length" class="night-chapter-rail" aria-label="报告章节" data-reveal>
            <button
              v-for="(chapter, i) in reportChapters"
              :key="chapter.anchor"
              type="button"
              :style="{ '--chapter-i': i }"
              @click="scrollToChapter(chapter.anchor)"
            >
              <span>{{ pad(i + 1) }}</span>
              <strong>{{ chapter.title }}</strong>
              <small>{{ chapter.caption }}</small>
            </button>
          </nav>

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

          <div class="night-hero" data-reveal data-anchor="hero" data-section-anchor="hero">
            <button type="button" class="comment-pin" @click="openComment('hero', hero.title || '开场总结')">
              {{ pinLabel('hero') }}
            </button>
            <p class="night-kicker">{{ hero.kicker || '今晚报告' }}</p>
            <h2>{{ hero.title || '今晚的峡谷账单来了' }}</h2>
            <p>{{ hero.subtitle || hero.mood || '今晚有人在发光，也有人在用生命照亮回家的路。' }}</p>
            <StickerLayer anchor-key="hero" />
          </div>

          <div v-if="summaryMetrics.length" class="night-metrics" data-section-anchor="metrics">
            <article
              v-for="(item, i) in summaryMetrics"
              :key="`${item.label}-${i}`"
              class="night-metric"
              :style="metricStyle(i)"
              data-reveal
            >
              <span>{{ item.label }}</span>
              <strong>{{ item.value }}</strong>
              <small>{{ item.caption || item.note }}</small>
            </article>
          </div>

          <div v-if="emptyState.title || emptyState.body" class="night-empty-state" data-reveal="rise">
            <h3>{{ emptyState.title || '今晚样本不足' }}</h3>
            <p>{{ emptyState.body || '先同步几局战绩，再回来生成报告。' }}</p>
          </div>

          <section v-if="timeline.length" class="night-story" data-section-anchor="timeline">
            <div class="night-section-head night-story-head" data-reveal>
              <p class="night-kicker">Timeline</p>
              <h3>今晚时间线</h3>
            </div>
            <div class="night-track" aria-hidden="true"></div>
            <article
              v-for="(item, i) in timeline"
              :key="`${item.title}-${i}`"
              class="night-story-card"
              :class="toneClass(item.tone)"
              :style="storyCardStyle(item, i)"
              :data-reveal="storyRevealMode(i)"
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

          <section v-if="awards.length" class="night-section" data-section-anchor="awards">
            <div class="night-section-head" data-reveal>
              <p class="night-kicker">Awards</p>
              <h3>今晚颁奖台</h3>
            </div>
            <div class="night-awards">
              <article
                v-for="(award, i) in awards"
                :key="`${award.title}-${i}`"
                class="night-award"
                :style="awardCardStyle(award, i)"
                data-reveal="rise"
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

          <section v-if="spotlights.length" class="night-section" data-section-anchor="spotlights">
            <div class="night-section-head" data-reveal>
              <p class="night-kicker">Spotlight</p>
              <h3>玩家小传</h3>
            </div>
            <div class="night-spotlights">
              <article
                v-for="(item, i) in spotlights"
                :key="`${item.player}-${i}`"
                class="night-spotlight"
                :style="spotlightCardStyle(item, i)"
                data-reveal="spotlight"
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

          <footer class="night-closing" data-reveal data-anchor="closing" data-section-anchor="closing">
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
import { useRoute, useRouter } from 'vue-router'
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
const router = useRouter()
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
const diarySearch = ref('')
const diaryMode = ref('all')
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
const isPresentationMode = computed(() => route.query.view === 'share' || (isSharedView.value && route.query.controls !== '1'))
const hasTimeRange = computed(() => range.value.game_creation_from != null || range.value.game_creation_to != null)
const hero = computed(() => report.value?.hero || {})
const summaryMetrics = computed(() => asArray(report.value?.summary_metrics))
const timeline = computed(() => asArray(report.value?.timeline))
const awards = computed(() => asArray(report.value?.awards))
const spotlights = computed(() => asArray(report.value?.player_spotlights))
const closing = computed(() => report.value?.closing || {})
const emptyState = computed(() => report.value?.empty_state || {})
const reportTitle = computed(() => hero.value.title || closing.value.title || '今晚报告')
const diaryModeOptions = computed(() => MODE_OPTIONS.filter((item) => item.value !== 'all'))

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

const presentationLink = computed(() => {
  const link = shareLink.value
  if (!link) return ''
  try {
    const url = new URL(link, window.location.origin)
    url.searchParams.set('view', 'share')
    return url.href
  } catch {
    return link.includes('?') ? `${link}&view=share` : `${link}?view=share`
  }
})

const reportChapters = computed(() => {
  if (!report.value) return []
  const chapters = [
    { anchor: 'hero', label: '开场', title: '今晚摘要', caption: hero.value.mood || hero.value.kicker || '先看今晚基调' }
  ]
  if (summaryMetrics.value.length) {
    chapters.push({ anchor: 'metrics', label: '数据', title: '关键数字', caption: `${summaryMetrics.value.length} 项指标` })
  }
  if (timeline.value.length) {
    chapters.push({ anchor: 'timeline', label: '时间线', title: '今晚走势', caption: `${timeline.value.length} 个节点` })
  }
  if (awards.value.length) {
    chapters.push({ anchor: 'awards', label: '奖项', title: '名场面颁奖', caption: `${awards.value.length} 个奖项` })
  }
  if (spotlights.value.length) {
    chapters.push({ anchor: 'spotlights', label: '玩家', title: '玩家小传', caption: `${spotlights.value.length} 位玩家` })
  }
  if (closing.value.title || closing.value.body) {
    chapters.push({ anchor: 'closing', label: '收尾', title: '今晚落款', caption: '最后一页' })
  }
  return chapters
})

const diaryFilteredReports = computed(() => {
  const keyword = diarySearch.value.trim().toLowerCase()
  return [...history.value]
    .filter((item) => {
      const queryMode = item?.query?.mode || 'all'
      if (diaryMode.value !== 'all' && queryMode !== diaryMode.value) return false
      if (!keyword) return true
      const haystack = [
        diaryCoverTitle(item),
        diaryCoverLine(item),
        diaryDateLabel(diaryDateKey(item)),
        diaryEntryScope(item),
        item?.creator,
        item?.created_by
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      return haystack.includes(keyword)
    })
    .sort((a, b) => reportSortTimeMs(b) - reportSortTimeMs(a))
})

const diaryMonthGroups = computed(() => {
  const groups = new Map()
  diaryFilteredReports.value.forEach((item) => {
    const key = diaryMonthKey(item)
    if (!groups.has(key)) {
      groups.set(key, { key, label: diaryMonthLabel(key), items: [] })
    }
    groups.get(key).items.push(item)
  })
  return Array.from(groups.values()).sort((a, b) => {
    if (a.key === 'unknown') return 1
    if (b.key === 'unknown') return -1
    return b.key.localeCompare(a.key)
  })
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

function finiteMs(value) {
  if (value == null || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function localDateKeyFromMs(ms) {
  const d = new Date(ms)
  if (Number.isNaN(d.getTime())) return ''
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function reportBattleTimeMs(item) {
  const query = item?.query || {}
  return finiteMs(query.game_creation_from) ?? finiteMs(query.game_creation_to)
}

function createdAtDateKey(raw) {
  const text = String(raw || '')
  return text.length >= 10 ? text.slice(0, 10) : ''
}

function createdAtMs(raw) {
  const text = String(raw || '').trim()
  if (!text) return null
  const normalized = text.includes('T') ? text : text.replace(' ', 'T')
  const ms = new Date(normalized).getTime()
  return Number.isFinite(ms) ? ms : null
}

function reportSortTimeMs(item) {
  return reportBattleTimeMs(item) ?? createdAtMs(item?.created_at) ?? -Infinity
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
  const battleMs = reportBattleTimeMs(item)
  if (battleMs != null) return localDateKeyFromMs(battleMs) || 'unknown'
  return createdAtDateKey(item?.created_at) || 'unknown'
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
  const battleMs = reportBattleTimeMs(item)
  if (battleMs != null) {
    const d = new Date(battleMs)
    if (!Number.isNaN(d.getTime())) return `${pad(d.getHours())}:${pad(d.getMinutes())}`
  }
  const raw = String(item?.created_at || '')
  return raw.length >= 16 ? raw.slice(11, 16) : `#${item?.id || ''}`
}

function diaryEntryScope(item) {
  const query = item?.query || {}
  const modeLabel = MODE_OPTIONS.find((m) => m.value === query.mode)?.label || query.mode || '全部'
  const hasRange = query.game_creation_from != null || query.game_creation_to != null
  return hasRange ? `${modeLabel} · ${formatMs(query.game_creation_from) || '更早'}-${formatMs(query.game_creation_to) || '现在'}` : `${modeLabel} · 全部时间`
}

function diaryMonthKey(item) {
  const key = diaryDateKey(item)
  return key === 'unknown' ? key : key.slice(0, 7)
}

function diaryMonthLabel(key) {
  if (key === 'unknown') return '未记录月份'
  const [year, month] = key.split('-')
  return `${Number(year)}年${Number(month)}月`
}

function diaryReportModeLabel(item) {
  const value = item?.query?.mode || 'all'
  return MODE_OPTIONS.find((m) => m.value === value)?.label || value || '全部'
}

function diaryCoverDate(item) {
  const key = diaryDateKey(item)
  if (key === 'unknown') return '--/--'
  const [, month, day] = key.split('-')
  return `${month}/${day}`
}

function diaryCoverWeekday(item) {
  const ms = reportSortTimeMs(item)
  if (!Number.isFinite(ms)) return '未记录'
  return new Intl.DateTimeFormat('zh-CN', { weekday: 'short' }).format(new Date(ms))
}

function diaryCoverTitle(item) {
  return item?.title || item?.data?.hero?.title || item?.data?.closing?.title || '今晚报告'
}

function diaryCoverLine(item) {
  const text = item?.data?.hero?.subtitle
    || item?.data?.hero?.mood
    || item?.data?.closing?.body
    || `${diaryEntryTime(item)} 开局 · ${diaryReportModeLabel(item)}`
  return compactText(text, 44)
}

function diaryCoverToneClass(item) {
  const modeValue = String(item?.query?.mode || 'all').replace(/[^a-z0-9_-]/gi, '')
  return `tone-${modeValue || 'all'}`
}

function diaryCoverStyle(item, index) {
  void item
  return {
    '--cover-i': index
  }
}

function compactText(value, maxLength) {
  const text = String(value || '').replace(/\s+/g, ' ').trim()
  return text.length > maxLength ? `${text.slice(0, maxLength)}...` : text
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

function toneHue(tone, fallback = 204) {
  const value = String(tone || '').toLowerCase()
  if (value === 'win') return 164
  if (value === 'loss') return 350
  if (value === 'chaos' || value === 'highlight') return 42
  return fallback
}

function metricStyle(index) {
  const hues = [204, 216, 42, 168, 192, 268]
  return {
    '--reveal-delay': `${index * 70}ms`,
    '--metric-i': index,
    '--metric-hue': hues[index % hues.length]
  }
}

function storyCardStyle(item, index) {
  return {
    '--story-i': index,
    '--story-hue': toneHue(item?.tone, index % 2 ? 205 : 42),
    '--story-side': index % 2 ? -1 : 1,
    '--story-glow-x': index % 2 ? '8%' : '92%',
    '--reveal-side': index % 2 ? -1 : 1
  }
}

function storyRevealMode(index) {
  return index % 2 ? 'slide-left' : 'slide-right'
}

function awardCardStyle(award, index) {
  void award
  const hues = [42, 204, 164, 286, 350]
  return {
    '--award-i': index,
    '--award-hue': hues[index % hues.length],
    '--reveal-delay': `${index * 80}ms`
  }
}

function spotlightCardStyle(item, index) {
  void item
  const hues = [204, 174, 252, 32, 196]
  return {
    '--spotlight-i': index,
    '--spotlight-hue': hues[index % hues.length],
    '--reveal-delay': `${index * 90}ms`,
    '--reveal-side': index % 2 ? -1 : 1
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
    const link = presentationLink.value || shareLink.value
    if (navigator.clipboard?.writeText && link) {
      await navigator.clipboard.writeText(link)
      copyTip.value = '分享视图链接已复制。'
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

function enterPresentationMode() {
  router.replace({ query: { ...route.query, view: 'share' } })
}

function exitPresentationMode() {
  const nextQuery = { ...route.query }
  delete nextQuery.view
  router.replace({ query: nextQuery })
}

function scrollToChapter(anchor) {
  const target = viewEl.value?.querySelector(`[data-section-anchor="${anchor}"]`)
  if (target) {
    target.scrollIntoView({ behavior: isPresentationMode.value ? 'smooth' : 'auto', block: 'start' })
  }
}

function waitForFrame() {
  return new Promise((resolve) => window.requestAnimationFrame(resolve))
}

function waitMs(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

async function waitForReportAssets() {
  try {
    await document.fonts?.ready
  } catch {
    /* ignore */
  }
  const images = Array.from(captureEl.value?.querySelectorAll('img') || [])
  await Promise.all(
    images.map((img) => {
      if (img.complete) return Promise.resolve()
      return new Promise((resolve) => {
        img.addEventListener('load', resolve, { once: true })
        img.addEventListener('error', resolve, { once: true })
      })
    })
  )
}

async function copyReportImage() {
  if (!captureEl.value || copying.value) return
  copying.value = true
  capturing.value = true
  copyTip.value = ''
  try {
    await nextTick()
    await refreshReveal({ reset: false })
    await waitForReportAssets()
    await waitForFrame()
    await waitForFrame()
    await waitMs(180)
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
  --night-blue: 204;
  --night-gold: 42;
  --night-mint: 166;
  max-width: 1180px;
  margin: 0 auto;
  overflow-x: clip;
  perspective: 1400px;
}

.night-page.is-shared-view {
  max-width: 1040px;
}

.night-page.is-presentation-mode {
  max-width: 980px;
  padding-top: 22px;
}

.night-page.is-presentation-mode .night-diary-layout {
  margin-top: 0;
}

.night-exit-share {
  position: fixed;
  right: 18px;
  top: 18px;
  z-index: 90;
  padding: 9px 13px;
  border-radius: 999px;
  color: #25485c;
  background: rgba(255, 255, 255, 0.68);
  border: 1px solid rgba(255, 255, 255, 0.78);
  box-shadow:
    0 14px 34px rgba(42, 76, 104, 0.12),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(20px) saturate(1.35);
  -webkit-backdrop-filter: blur(20px) saturate(1.35);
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
    18px 28px 86px -42px rgba(42, 76, 104, 0.12),
    -12px 18px 62px -52px rgba(42, 76, 104, 0.08),
    0 4px 16px -10px rgba(31, 47, 69, 0.08),
    0 0 0 1px rgba(31, 47, 69, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.98),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
}

.night-console.card:hover {
  box-shadow:
    22px 34px 102px -42px rgba(42, 76, 104, 0.15),
    -14px 22px 70px -52px rgba(42, 76, 104, 0.09),
    0 5px 18px -10px rgba(31, 47, 69, 0.09),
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
  width: min(920px, calc(100vw - 36px));
  max-height: calc(100vh - 36px);
  overflow: auto;
  padding: 20px;
  border-radius: 22px;
  border: 1px solid rgba(255, 255, 255, 0.72);
  background:
    linear-gradient(132deg, rgba(255, 255, 255, 0.78), rgba(244, 250, 253, 0.38) 46%, rgba(255, 255, 255, 0.62)),
    linear-gradient(108deg, rgba(255, 255, 255, 0.48) 0 22%, transparent 22% 38%, rgba(93, 156, 205, 0.1) 38% 39%, transparent 39% 70%, rgba(255, 255, 255, 0.3) 70%);
  box-shadow:
    0 18px 56px rgba(45, 74, 98, 0.14),
    0 0 0 1px rgba(31, 47, 69, 0.06),
    inset 0 1px 0 rgba(255, 255, 255, 0.96),
    inset 0 -1px 0 rgba(63, 127, 168, 0.1);
  backdrop-filter: blur(38px) saturate(1.6);
  -webkit-backdrop-filter: blur(38px) saturate(1.6);
}

.night-diary-popover {
  align-self: flex-start;
  animation: diaryPanelIn 220ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
}

.night-diary-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  padding: 2px 2px 16px;
  border-bottom: 1px solid rgba(52, 67, 86, 0.1);
}

.night-diary-head h2 {
  margin: 0 0 4px;
  font-size: 26px;
  color: #1d2c36;
}

.night-diary-close {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  padding: 0;
  border-radius: 50%;
  color: rgba(31, 47, 69, 0.62);
  background: rgba(255, 255, 255, 0.48);
  border: 1px solid rgba(255, 255, 255, 0.74);
  box-shadow:
    0 10px 24px rgba(31, 47, 69, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.94);
}

.night-diary-close:hover {
  color: #1d2c36;
  background: rgba(255, 255, 255, 0.72);
}

.night-diary-head small,
.night-diary-month-head span,
.night-diary-cover small {
  color: var(--muted, #6e6e73);
}

.night-diary-tools {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 180px;
  gap: 12px;
  margin: 16px 0 20px;
}

.night-diary-search,
.night-diary-filter {
  display: grid;
  gap: 6px;
  color: var(--muted, #6e6e73);
  font-size: 12px;
  font-weight: 800;
}

.night-diary-search input,
.night-diary-filter select {
  width: 100%;
  min-height: 42px;
  padding: 0 13px;
  border-radius: 13px;
  border: 1px solid rgba(46, 89, 122, 0.14);
  color: #1d2c36;
  background: rgba(255, 255, 255, 0.58);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.92),
    0 8px 22px rgba(31, 47, 69, 0.05);
}

.night-diary-search input:focus,
.night-diary-filter select:focus {
  outline: 2px solid rgba(63, 127, 168, 0.2);
  border-color: rgba(63, 127, 168, 0.32);
}

.night-diary-shelf {
  display: grid;
  gap: 24px;
}

.night-diary-month {
  display: grid;
  gap: 12px;
}

.night-diary-month-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: baseline;
  color: #1d2c36;
}

.night-diary-month-head strong {
  font-size: 18px;
}

.night-cover-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 14px;
}

.night-diary-cover {
  --cover-hue: 204;
  position: relative;
  min-height: 232px;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  padding: 17px;
  border-radius: 20px;
  overflow: hidden;
  text-align: left;
  color: #152a36;
  background:
    linear-gradient(154deg, rgba(255, 255, 255, 0.82), rgba(248, 252, 255, 0.48) 52%, rgba(255, 255, 255, 0.68)),
    linear-gradient(28deg, hsl(var(--cover-hue) 80% 58% / 0.16), transparent 54%);
  border: 1px solid rgba(255, 255, 255, 0.76);
  box-shadow:
    0 16px 36px rgba(33, 58, 78, 0.08),
    0 0 0 1px rgba(31, 47, 69, 0.05),
    inset 0 1px 0 rgba(255, 255, 255, 0.94),
    inset 0 -1px 0 hsl(var(--cover-hue) 80% 48% / 0.1);
  transition:
    transform 220ms cubic-bezier(0.2, 0.8, 0.2, 1),
    border-color 220ms ease,
    box-shadow 220ms ease,
    background 220ms ease;
}

.night-diary-cover::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    linear-gradient(118deg, rgba(255, 255, 255, 0.62) 0 14%, transparent 14% 34%, rgba(255, 255, 255, 0.25) 34% 45%, transparent 45%),
    linear-gradient(180deg, transparent, hsl(var(--cover-hue) 70% 44% / 0.08));
}

.night-diary-cover::after {
  content: "";
  position: absolute;
  inset: 0 auto 0 0;
  width: 5px;
  background: linear-gradient(180deg, hsl(var(--cover-hue) 82% 55% / 0.9), rgba(208, 174, 92, 0.66));
  box-shadow: 0 0 22px hsl(var(--cover-hue) 76% 52% / 0.22);
}

.night-diary-cover:hover:not(:disabled),
.night-diary-cover.active {
  transform: translateY(-3px);
  border-color: hsl(var(--cover-hue) 72% 48% / 0.28);
  background:
    linear-gradient(154deg, rgba(255, 255, 255, 0.9), rgba(248, 252, 255, 0.58) 52%, rgba(255, 255, 255, 0.78)),
    linear-gradient(28deg, hsl(var(--cover-hue) 80% 58% / 0.22), transparent 54%);
  box-shadow:
    0 22px 44px rgba(33, 58, 78, 0.12),
    0 0 0 1px hsl(var(--cover-hue) 72% 48% / 0.14),
    inset 0 1px 0 rgba(255, 255, 255, 0.98);
}

.night-diary-cover > * {
  position: relative;
  z-index: 1;
}

.night-diary-cover .cover-kicker {
  width: fit-content;
  max-width: 100%;
  padding: 4px 8px;
  border-radius: 999px;
  color: hsl(var(--cover-hue) 58% 32%);
  background: hsl(var(--cover-hue) 70% 70% / 0.16);
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.night-diary-cover .cover-date {
  margin-top: auto;
  color: hsl(var(--cover-hue) 62% 34%);
  font-size: 28px;
  line-height: 1;
  font-weight: 900;
  letter-spacing: 0;
}

.night-diary-cover .cover-weekday {
  color: rgba(31, 47, 69, 0.54);
  font-size: 12px;
  font-weight: 800;
}

.night-diary-cover strong {
  min-height: 48px;
  color: #183241;
  font-size: 19px;
  line-height: 1.25;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.night-diary-cover p {
  min-height: 40px;
  margin: 0;
  color: rgba(31, 47, 69, 0.66);
  font-size: 13px;
  line-height: 1.45;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.night-diary-cover small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.night-diary-cover.tone-sr_like {
  --cover-hue: 204;
}

.night-diary-cover.tone-aram_like {
  --cover-hue: 178;
}

.night-diary-cover.tone-arena_like {
  --cover-hue: 32;
}

.night-diary-cover.tone-other {
  --cover-hue: 264;
}

.night-diary-empty {
  margin-top: 16px;
  padding: 18px;
  border-radius: 16px;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.44);
  border: 1px solid rgba(255, 255, 255, 0.62);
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
    18px 26px 82px -44px rgba(62, 95, 120, 0.12),
    -12px 18px 58px -50px rgba(62, 95, 120, 0.08),
    0 4px 16px -10px rgba(31, 47, 69, 0.08),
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
  isolation: isolate;
  padding: 0 0 28px;
}

.night-report::before,
.night-report::after {
  content: "";
  position: absolute;
  pointer-events: none;
  z-index: -1;
}

.night-report::before {
  inset: -80px -7% -40px;
  background:
    radial-gradient(circle at 16% 12%, rgba(255, 255, 255, 0.74), transparent 28%),
    radial-gradient(circle at 82% 18%, rgba(91, 169, 221, 0.18), transparent 32%),
    radial-gradient(circle at 50% 72%, rgba(213, 171, 79, 0.16), transparent 38%);
  filter: blur(2px);
  opacity: 0.9;
  animation: nightAtmosphere 18s ease-in-out infinite alternate;
}

.night-report::after {
  inset: -36px -4%;
  background:
    linear-gradient(115deg, transparent 0 18%, rgba(255, 255, 255, 0.22) 19% 20%, transparent 21% 44%, rgba(255, 255, 255, 0.16) 45% 46%, transparent 47%),
    repeating-linear-gradient(118deg, rgba(255, 255, 255, 0) 0 38px, rgba(255, 255, 255, 0.14) 39px, rgba(255, 255, 255, 0) 42px);
  mix-blend-mode: screen;
  opacity: 0.46;
}

.night-report.is-capturing [data-reveal],
.night-report.is-capturing [data-reveal="slide-right"],
.night-report.is-capturing [data-reveal="slide-left"],
.night-report.is-capturing [data-reveal="rise"],
.night-report.is-capturing [data-reveal="spotlight"] {
  opacity: 1 !important;
  transform: none !important;
  filter: none !important;
  transition: none !important;
  animation: none !important;
}

.night-report.is-capturing [data-reveal="slide-right"]::after,
.night-report.is-capturing [data-reveal="slide-left"]::after,
.night-report.is-capturing [data-reveal="rise"]::after,
.night-report.is-capturing [data-reveal="spotlight"]::after {
  opacity: 0 !important;
}

.night-report.is-capturing .night-sticker {
  opacity: 1 !important;
  transform: none !important;
  transition: none !important;
}

.night-page.is-presentation-mode .comment-pin,
.night-report.is-capturing .comment-pin {
  display: none !important;
}

.night-page.is-presentation-mode .night-chapter-rail {
  position: relative;
  top: auto;
}

.night-report.is-capturing::before,
.night-report.is-capturing::after,
.night-report.is-capturing .night-hero::before,
.night-report.is-capturing .night-hero::after,
.night-report.is-capturing .night-track::before,
.night-report.is-capturing .night-track::after {
  animation: none !important;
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
  right: 0;
  transform: translateX(100%);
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
    14px 18px 54px -34px rgba(42, 76, 104, 0.16),
    -8px 12px 38px -34px rgba(42, 76, 104, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.92),
    inset 0 -1px 0 rgba(63, 127, 168, 0.08);
  backdrop-filter: blur(22px) saturate(1.42);
  -webkit-backdrop-filter: blur(22px) saturate(1.42);
  animation: danmakuFloat var(--danmaku-duration, 14s) linear var(--danmaku-delay, 0s) infinite;
}

.night-danmaku::before {
  content: "";
  position: absolute;
  inset: 1px;
  border-radius: inherit;
  pointer-events: none;
  background: linear-gradient(112deg, rgba(255, 255, 255, 0.58), transparent 24% 70%, rgba(255, 255, 255, 0.28));
  opacity: 0.74;
}

.night-danmaku > * {
  position: relative;
  z-index: 1;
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
    12px 18px 54px -36px rgba(61, 96, 122, 0.12),
    -8px 12px 38px -34px rgba(61, 96, 122, 0.08),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
}

.night-saved-ribbon small {
  color: var(--muted);
}

.night-chapter-rail {
  position: sticky;
  top: 12px;
  z-index: 18;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(126px, 1fr));
  gap: 8px;
  margin: 0 0 14px;
  padding: 8px;
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.72);
  background:
    linear-gradient(135deg, rgba(255, 255, 255, 0.72), rgba(236, 248, 255, 0.42)),
    linear-gradient(112deg, rgba(255, 255, 255, 0.5), transparent 48%);
  box-shadow:
    0 18px 44px -30px rgba(42, 76, 104, 0.18),
    inset 0 1px 0 rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(28px) saturate(1.42);
  -webkit-backdrop-filter: blur(28px) saturate(1.42);
}

.night-chapter-rail button {
  position: relative;
  display: grid;
  gap: 2px;
  min-height: 58px;
  padding: 9px 10px 9px 42px;
  border-radius: 13px;
  text-align: left;
  color: #1f3644;
  background: rgba(255, 255, 255, 0.36);
  border: 1px solid rgba(255, 255, 255, 0.54);
  overflow: hidden;
}

.night-chapter-rail button::before {
  content: "";
  position: absolute;
  left: 12px;
  top: 11px;
  bottom: 11px;
  width: 2px;
  border-radius: 999px;
  background: linear-gradient(180deg, rgba(75, 151, 211, 0.82), rgba(211, 171, 82, 0.58));
}

.night-chapter-rail button:hover {
  background: rgba(255, 255, 255, 0.64);
  transform: translateY(-1px);
}

.night-chapter-rail span {
  position: absolute;
  left: 18px;
  top: 11px;
  color: #3d83ad;
  font-size: 11px;
  font-weight: 900;
}

.night-chapter-rail strong {
  font-size: 13px;
  line-height: 1.2;
}

.night-chapter-rail small {
  overflow: hidden;
  color: rgba(64, 82, 94, 0.56);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.night-hero,
.night-empty-state,
.night-closing {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.62);
  background:
    radial-gradient(circle at 18% 18%, rgba(255, 255, 255, 0.96), transparent 34%),
    linear-gradient(135deg, rgba(255, 255, 255, 0.68), rgba(229, 245, 255, 0.26));
  box-shadow:
    22px 34px 110px -48px rgba(55, 90, 120, 0.14),
    -14px 22px 78px -58px rgba(55, 90, 120, 0.09),
    0 4px 18px -10px rgba(31, 47, 69, 0.08),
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
  transform-style: preserve-3d;
}

.night-hero::before,
.night-hero::after {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  z-index: 0;
}

.night-hero::before {
  background:
    radial-gradient(circle at 22% 18%, rgba(255, 255, 255, 0.98), rgba(255, 255, 255, 0.16) 28%, transparent 52%),
    linear-gradient(112deg, transparent 0 38%, rgba(255, 255, 255, 0.52) 45%, transparent 52% 100%);
  background-size: 140% 140%;
  opacity: 0.72;
  mix-blend-mode: screen;
}

.night-hero::after {
  inset: 1px;
  border-radius: 17px;
  background:
    linear-gradient(152deg, rgba(255, 255, 255, 0.24), transparent 32%),
    radial-gradient(circle at 78% 18%, rgba(76, 152, 212, 0.12), transparent 34%);
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.48),
    inset 0 30px 52px rgba(255, 255, 255, 0.24),
    inset 0 -28px 48px rgba(63, 127, 168, 0.08);
}

.night-hero > * {
  position: relative;
  z-index: 1;
}

.night-hero.is-visible::before {
  animation: heroLensSweep 4.8s cubic-bezier(0.2, 0.8, 0.2, 1) 120ms both;
}

.night-hero h2 {
  font-size: clamp(42px, 8vw, 92px);
  line-height: 0.96;
  color: rgba(26, 42, 52, 0.74);
  text-wrap: balance;
}

.night-hero.is-visible h2 {
  animation: heroTitleIn 780ms cubic-bezier(0.2, 0.8, 0.2, 1) 70ms both;
}

.night-hero > p:not(.night-kicker) {
  max-width: 760px;
  margin: 18px 0 0;
  color: rgba(42, 58, 68, 0.62);
  font-size: clamp(16px, 2vw, 22px);
}

.night-hero.is-visible > p:not(.night-kicker) {
  animation: heroCopyIn 680ms cubic-bezier(0.2, 0.8, 0.2, 1) 190ms both;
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
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.64);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.66), rgba(245, 250, 255, 0.28)),
    radial-gradient(circle at var(--scroll-reveal-lens-position, 18% 16%), rgba(255, 255, 255, 0.82), transparent 34%);
  box-shadow:
    20px 30px 96px -44px rgba(55, 90, 120, var(--scroll-card-shadow-alpha, 0.12)),
    -14px 20px 72px -54px rgba(42, 76, 104, 0.1),
    0 4px 16px -10px rgba(31, 47, 69, 0.1),
    0 0 0 1px rgba(31, 47, 69, 0.05),
    inset 0 1px 0 rgba(255, 255, 255, 0.9),
    inset 0 -1px 0 rgba(60, 90, 130, 0.08);
  backdrop-filter: blur(24px) saturate(1.34) contrast(1.03);
  -webkit-backdrop-filter: blur(24px) saturate(1.34) contrast(1.03);
}

.night-metric {
  --metric-hue: 204;
  min-height: 108px;
  padding: 18px;
  border-radius: 12px;
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.68), rgba(245, 250, 255, 0.3)),
    radial-gradient(circle at 22% 18%, hsl(var(--metric-hue) 80% 78% / 0.22), transparent 42%);
  transform-style: preserve-3d;
}

.night-metric::before,
.night-metric::after {
  content: "";
  position: absolute;
  pointer-events: none;
  border-radius: inherit;
}

.night-metric::before {
  inset: 0;
  background:
    linear-gradient(118deg, rgba(255, 255, 255, 0.66), transparent 24% 70%, hsl(var(--metric-hue) 78% 62% / 0.12)),
    radial-gradient(circle at 86% 18%, rgba(255, 255, 255, 0.62), transparent 26%);
  opacity: 0.68;
}

.night-metric::after {
  inset: auto 16px 14px;
  height: 2px;
  background: linear-gradient(90deg, hsl(var(--metric-hue) 72% 52% / 0), hsl(var(--metric-hue) 72% 52% / 0.72), rgba(214, 172, 84, 0.55), transparent);
  transform: scaleX(0);
  transform-origin: left center;
}

.night-metric > * {
  position: relative;
  z-index: 1;
}

.night-metric.is-visible::after {
  animation: metricTrace 760ms cubic-bezier(0.2, 0.8, 0.2, 1) calc(var(--metric-i) * 70ms + 120ms) both;
}

.night-metric.is-visible strong {
  animation: metricValueIn 620ms cubic-bezier(0.2, 0.8, 0.2, 1) calc(var(--metric-i) * 70ms + 80ms) both;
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
  letter-spacing: 0;
  font-variant-numeric: tabular-nums;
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

.night-story-head {
  position: relative;
  z-index: 2;
  width: min(620px, calc(50% - 34px));
  justify-self: end;
  margin-bottom: 0;
  padding: 0 4px;
}

.night-track {
  position: absolute;
  left: 50%;
  top: 78px;
  bottom: 0;
  width: 2px;
  transform: translateX(-50%);
  border-radius: 999px;
  background:
    linear-gradient(180deg, rgba(69, 145, 255, 0.08), rgba(69, 145, 255, 0.9), rgba(205, 160, 64, 0.78), rgba(69, 145, 255, 0.1));
  box-shadow:
    0 0 22px rgba(86, 160, 255, 0.26),
    0 0 54px rgba(205, 160, 64, 0.12);
}

.night-track::before,
.night-track::after {
  content: "";
  position: absolute;
  left: 50%;
  pointer-events: none;
}

.night-track::before {
  top: -18%;
  width: 10px;
  height: 28%;
  border-radius: 999px;
  transform: translateX(-50%);
  background: linear-gradient(180deg, transparent, rgba(255, 255, 255, 0.92), rgba(99, 172, 232, 0.55), transparent);
  filter: blur(1px);
  animation: timelineFlow 4.2s ease-in-out infinite;
}

.night-track::after {
  top: 0;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  transform: translate(-50%, -50%);
  background: radial-gradient(circle, rgba(255, 255, 255, 0.96), rgba(86, 160, 255, 0.72) 44%, rgba(86, 160, 255, 0));
  box-shadow: 0 0 24px rgba(86, 160, 255, 0.52);
  animation: timelineNode 4.2s ease-in-out infinite;
}

.night-story-card {
  --story-hue: 204;
  --story-side: 1;
  width: min(620px, calc(50% - 34px));
  min-height: 116px;
  padding: 24px;
  border-radius: 14px;
  transform-style: preserve-3d;
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.68), rgba(245, 250, 255, 0.3)),
    radial-gradient(circle at var(--scroll-reveal-lens-position, 18% 16%), rgba(255, 255, 255, 0.86), transparent 34%),
    linear-gradient(28deg, hsl(var(--story-hue) 70% 58% / 0.14), transparent 46%);
}

.night-story-card::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  background:
    radial-gradient(circle at var(--story-glow-x, 92%) 18%, hsl(var(--story-hue) 78% 68% / 0.28), transparent 32%),
    linear-gradient(112deg, rgba(255, 255, 255, 0.58), transparent 24% 62%, hsl(var(--story-hue) 70% 56% / 0.12));
  opacity: 0.72;
  mix-blend-mode: screen;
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
  --award-hue: 42;
  --spotlight-hue: 204;
  min-height: 150px;
  padding: 22px;
  border-radius: 14px;
  transform-style: preserve-3d;
  transition:
    transform 220ms cubic-bezier(0.2, 0.8, 0.2, 1),
    border-color 220ms ease,
    box-shadow 220ms ease;
}

.night-award::before,
.night-spotlight::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  opacity: 0.68;
  mix-blend-mode: screen;
}

.night-award::before {
  background:
    radial-gradient(circle at 82% 18%, hsl(var(--award-hue) 82% 66% / 0.3), transparent 32%),
    linear-gradient(128deg, rgba(255, 255, 255, 0.5), transparent 36%);
}

.night-spotlight::before {
  background:
    radial-gradient(circle at 18% 20%, hsl(var(--spotlight-hue) 78% 68% / 0.26), transparent 34%),
    linear-gradient(308deg, rgba(255, 255, 255, 0.48), transparent 38%);
}

.night-award > *,
.night-spotlight > *,
.night-story-card > * {
  position: relative;
  z-index: 1;
}

.night-award strong {
  display: block;
  font-size: 24px;
}

.night-closing {
  margin-top: 42px;
  padding: 34px;
  background:
    radial-gradient(circle at 16% 18%, rgba(255, 255, 255, 0.92), transparent 32%),
    radial-gradient(circle at 86% 20%, rgba(213, 171, 79, 0.18), transparent 34%),
    linear-gradient(135deg, rgba(255, 255, 255, 0.7), rgba(229, 245, 255, 0.3));
}

.night-closing::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(112deg, transparent 0 34%, rgba(255, 255, 255, 0.52) 45%, transparent 58%);
  opacity: 0.5;
  transform: translateX(-36%);
}

.night-closing.is-visible::before {
  animation: closingSweep 1.8s cubic-bezier(0.2, 0.8, 0.2, 1) 160ms both;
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
  box-shadow:
    16px 24px 72px -36px rgba(52, 86, 118, 0.18),
    -10px 16px 52px -44px rgba(52, 86, 118, 0.1),
    inset 0 1px 0 rgba(255, 255, 255, 0.86);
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
  box-shadow:
    24px 38px 120px -44px rgba(42, 76, 104, 0.24),
    -16px 24px 86px -58px rgba(42, 76, 104, 0.12),
    0 5px 20px -12px rgba(31, 47, 69, 0.12);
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

[data-reveal="slide-right"],
[data-reveal="slide-left"],
[data-reveal="rise"],
[data-reveal="spotlight"] {
  opacity: var(--scroll-reveal-opacity, 0.3);
  transform: var(--scroll-reveal-transform, translate3d(42px, 10px, 0) scale(0.985));
  filter: var(--scroll-reveal-filter, saturate(0.96) blur(1px));
  transform-origin: var(--scroll-reveal-origin, 72% 50%);
  transition: none;
}

[data-reveal="slide-left"] {
  transform: var(--scroll-reveal-transform, translate3d(-42px, 10px, 0) scale(0.985));
}

[data-reveal="rise"] {
  transform: var(--scroll-reveal-transform, translate3d(0, 46px, 0) scale(0.98));
}

[data-reveal="spotlight"] {
  transform: var(--scroll-reveal-transform, translate3d(calc(var(--reveal-side, 1) * 34px), 14px, 0) rotateZ(calc(var(--reveal-side, 1) * -1deg)) scale(0.985));
}

[data-reveal="slide-right"]::after,
[data-reveal="slide-left"]::after,
[data-reveal="rise"]::after,
[data-reveal="spotlight"]::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  opacity: var(--scroll-reveal-sheen-opacity, 0);
  background: radial-gradient(circle at var(--scroll-reveal-sheen-position, 80% 20%), rgba(255, 255, 255, 0.68), transparent 38%);
  pointer-events: none;
}

[data-reveal="slide-right"].is-visible,
[data-reveal="slide-left"].is-visible,
[data-reveal="rise"].is-visible,
[data-reveal="spotlight"].is-visible {
  opacity: 1;
  transform: none;
  filter: none;
}

.night-metric.is-visible:hover {
  transform: translateY(-3px) scale(1.012);
  box-shadow:
    24px 34px 110px -44px rgba(55, 90, 120, 0.18),
    -14px 22px 78px -58px rgba(42, 76, 104, 0.12),
    0 0 0 1px hsl(var(--metric-hue) 72% 52% / 0.14),
    inset 0 1px 0 rgba(255, 255, 255, 0.96);
}

.night-story-card.is-visible:hover {
  transform: translateX(calc(var(--story-side) * 5px)) translateY(-3px) rotateY(calc(var(--story-side) * -1.2deg));
  border-color: hsl(var(--story-hue) 70% 54% / 0.22);
  box-shadow:
    28px 38px 120px -46px rgba(55, 90, 120, 0.18),
    -16px 24px 82px -58px rgba(42, 76, 104, 0.12),
    0 0 0 1px hsl(var(--story-hue) 70% 52% / 0.15),
    inset 0 1px 0 rgba(255, 255, 255, 0.94);
}

.night-award.is-visible:hover,
.night-spotlight.is-visible:hover {
  transform: translateY(-4px) rotateX(1deg);
  border-color: rgba(255, 255, 255, 0.86);
  box-shadow:
    28px 40px 118px -48px rgba(55, 90, 120, 0.2),
    -16px 26px 86px -58px rgba(42, 76, 104, 0.12),
    0 0 0 1px rgba(31, 47, 69, 0.06),
    inset 0 1px 0 rgba(255, 255, 255, 0.98);
}

.comment-pin:hover {
  transform: translateY(-1px) scale(1.02);
}

@keyframes nightAtmosphere {
  from {
    transform: translate3d(-1.5%, -1%, 0) scale(1);
    opacity: 0.76;
  }
  to {
    transform: translate3d(1.8%, 1.2%, 0) scale(1.03);
    opacity: 0.98;
  }
}

@keyframes heroLensSweep {
  0% {
    background-position: 0% 18%;
    opacity: 0.36;
  }
  36% {
    opacity: 0.86;
  }
  100% {
    background-position: 100% 58%;
    opacity: 0.68;
  }
}

@keyframes heroTitleIn {
  from {
    opacity: 0;
    transform: translate3d(0, 18px, 0) scale(0.982);
    filter: blur(8px);
  }
  to {
    opacity: 1;
    transform: translate3d(0, 0, 0) scale(1);
    filter: none;
  }
}

@keyframes heroCopyIn {
  from {
    opacity: 0;
    transform: translateY(10px);
    filter: blur(5px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
    filter: none;
  }
}

@keyframes metricTrace {
  from {
    transform: scaleX(0);
    opacity: 0;
  }
  to {
    transform: scaleX(1);
    opacity: 1;
  }
}

@keyframes metricValueIn {
  from {
    opacity: 0;
    transform: translateY(10px) scale(0.96);
    filter: blur(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
    filter: none;
  }
}

@keyframes timelineFlow {
  from {
    transform: translate(-50%, -18%);
    opacity: 0;
  }
  20%,
  72% {
    opacity: 1;
  }
  to {
    transform: translate(-50%, 430%);
    opacity: 0;
  }
}

@keyframes timelineNode {
  from {
    top: 0%;
    opacity: 0;
  }
  16%,
  78% {
    opacity: 1;
  }
  to {
    top: 100%;
    opacity: 0;
  }
}

@keyframes closingSweep {
  from {
    transform: translateX(-46%);
    opacity: 0;
  }
  44% {
    opacity: 0.72;
  }
  to {
    transform: translateX(72%);
    opacity: 0.18;
  }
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
    transform: translate3d(100%, 0, 0) scale(0.985);
  }
  50% {
    transform: translate3d(calc(-50vw + 50%), -5px, 0) scale(1);
  }
  to {
    transform: translate3d(calc(-100vw - 160px), 3px, 0) scale(0.99);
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
  [data-reveal="slide-right"],
  [data-reveal="slide-left"],
  [data-reveal="rise"],
  [data-reveal="spotlight"] {
    opacity: 1 !important;
    transform: none !important;
    filter: none !important;
    transition: none !important;
  }

  .night-loader-line::after {
    animation: none;
  }

  .night-report::before,
  .night-hero::before,
  .night-hero.is-visible h2,
  .night-hero.is-visible > p:not(.night-kicker),
  .night-metric.is-visible::after,
  .night-metric.is-visible strong,
  .night-track::before,
  .night-track::after,
  .night-closing.is-visible::before {
    animation: none !important;
  }

  .night-danmaku {
    animation: none;
    display: none;
  }
}

:global(html[data-motion="off"]) [data-reveal],
:global(html[data-motion="off"]) [data-reveal="slide-right"],
:global(html[data-motion="off"]) [data-reveal="slide-left"],
:global(html[data-motion="off"]) [data-reveal="rise"],
:global(html[data-motion="off"]) [data-reveal="spotlight"] {
  opacity: 1 !important;
  transform: none !important;
  filter: none !important;
  transition: none !important;
}

:global(html[data-motion="off"]) .night-danmaku {
  animation: none !important;
  display: none !important;
}

:global(html[data-motion="off"]) .night-report::before,
:global(html[data-motion="off"]) .night-hero::before,
:global(html[data-motion="off"]) .night-hero.is-visible h2,
:global(html[data-motion="off"]) .night-hero.is-visible > p:not(.night-kicker),
:global(html[data-motion="off"]) .night-metric.is-visible::after,
:global(html[data-motion="off"]) .night-metric.is-visible strong,
:global(html[data-motion="off"]) .night-track::before,
:global(html[data-motion="off"]) .night-track::after,
:global(html[data-motion="off"]) .night-closing.is-visible::before {
  animation: none !important;
}

:global(html[data-motion="off"]) .night-diary-cover {
  transition: none !important;
}

@media (max-width: 1080px) {
  .night-diary-layout {
    grid-template-columns: 1fr;
  }

  .night-diary {
    width: min(760px, calc(100vw - 36px));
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
    top: 92px;
  }

  .night-story-head {
    width: auto;
    justify-self: stretch;
    margin-left: 28px;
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
    padding: 14px;
  }

  .night-diary-tools {
    grid-template-columns: 1fr;
  }

  .night-cover-grid {
    grid-template-columns: repeat(auto-fill, minmax(148px, 1fr));
    gap: 10px;
  }

  .night-diary-cover {
    min-height: 210px;
    padding: 14px;
    border-radius: 16px;
  }

  .night-diary-cover .cover-date {
    font-size: 24px;
  }

  .night-diary-cover strong {
    font-size: 16px;
  }

  .night-chapter-rail {
    position: relative;
    top: auto;
    grid-template-columns: 1fr 1fr;
  }

  .night-chapter-rail button {
    min-height: 54px;
    padding-right: 8px;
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
