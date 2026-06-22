import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 120000
})

/** 大批量战绩同步可能持续数十分钟，需长于默认 120s */
const SYNC_HTTP_TIMEOUT_MS = 30 * 60 * 1000

const STATS_INCLUDE_EPHEMERAL_KEY = 'lol_stats_include_ephemeral'
const STATS_TIME_FROM_KEY = 'lol_stats_game_creation_from'
const STATS_TIME_TO_KEY = 'lol_stats_game_creation_to'
const ACTOR_KEY = 'lol_stats_actor'
const ACTOR_USER_ID_KEY = 'lol_stats_actor_user_id'

export function getCurrentActor() {
  try {
    return (localStorage.getItem(ACTOR_KEY) || '').trim()
  } catch {
    return ''
  }
}

export function getCurrentActorUserId() {
  try {
    const value = Number(localStorage.getItem(ACTOR_USER_ID_KEY) || 0)
    return Number.isFinite(value) && value > 0 ? value : 0
  } catch {
    return 0
  }
}

export function getCurrentActorIdentity() {
  return {
    user_id: getCurrentActorUserId(),
    actor: getCurrentActor()
  }
}

export function setCurrentActor(actor) {
  const value = String(actor || '').trim().slice(0, 80)
  try {
    if (value) localStorage.setItem(ACTOR_KEY, value)
    else localStorage.removeItem(ACTOR_KEY)
    localStorage.removeItem(ACTOR_USER_ID_KEY)
    window.dispatchEvent(new CustomEvent('lol-stats-actor-changed', { detail: { actor: value } }))
  } catch {
    /* ignore */
  }
  return value
}

export function setCurrentActorIdentity(user) {
  const userId = Number(user?.id || user?.user_id || 0)
  const actor = String(user?.person_name || user?.display_name || user?.actor || '').trim().slice(0, 80)
  const validUserId = Number.isFinite(userId) && userId > 0 ? Math.floor(userId) : 0
  try {
    if (validUserId && actor) {
      localStorage.setItem(ACTOR_USER_ID_KEY, String(validUserId))
      localStorage.setItem(ACTOR_KEY, actor)
    } else {
      localStorage.removeItem(ACTOR_USER_ID_KEY)
      localStorage.removeItem(ACTOR_KEY)
    }
    window.dispatchEvent(new CustomEvent('lol-stats-actor-changed', { detail: { actor, user_id: validUserId } }))
  } catch {
    /* ignore */
  }
  return { user_id: validUserId, actor }
}

http.interceptors.request.use((config) => {
  const actor = getCurrentActor()
  const actorUserId = getCurrentActorUserId()
  if (actor) {
    config.headers = config.headers || {}
    config.headers['X-Lol-Stats-User'] = actor
  }
  if (actorUserId) {
    config.headers = config.headers || {}
    config.headers['X-Lol-Stats-User-Id'] = String(actorUserId)
  }
  return config
})

/** 时间范围：毫秒时间戳，与后端 battle.game_creation / LCU gameCreation 一致；未设置则不传参 */
export function statsTimeRangeFromStorage() {
  try {
    const a = sessionStorage.getItem(STATS_TIME_FROM_KEY)
    const b = sessionStorage.getItem(STATS_TIME_TO_KEY)
    const from = a != null && a !== '' ? Number(a) : null
    const to = b != null && b !== '' ? Number(b) : null
    return {
      game_creation_from: Number.isFinite(from) ? Math.floor(from) : null,
      game_creation_to: Number.isFinite(to) ? Math.floor(to) : null
    }
  } catch {
    return { game_creation_from: null, game_creation_to: null }
  }
}

export function statsTimeRangeToStorage(fromMs, toMs) {
  try {
    if (fromMs == null || fromMs === '' || !Number.isFinite(Number(fromMs))) {
      sessionStorage.removeItem(STATS_TIME_FROM_KEY)
    } else {
      sessionStorage.setItem(STATS_TIME_FROM_KEY, String(Math.floor(Number(fromMs))))
    }
    if (toMs == null || toMs === '' || !Number.isFinite(Number(toMs))) {
      sessionStorage.removeItem(STATS_TIME_TO_KEY)
    } else {
      sessionStorage.setItem(STATS_TIME_TO_KEY, String(Math.floor(Number(toMs))))
    }
  } catch {
    /* ignore */
  }
  dispatchStatsQueryChanged()
}

function dispatchStatsQueryChanged() {
  try {
    window.dispatchEvent(new CustomEvent('lol-stats-query-changed'))
  } catch {
    /* ignore */
  }
}

/** 是否与 sessionStorage 同步「统计含会话缓存」勾选（各页共用） */
export function statsIncludeEphemeralFromStorage() {
  try {
    return sessionStorage.getItem(STATS_INCLUDE_EPHEMERAL_KEY) === '1'
  } catch {
    return false
  }
}

export function statsIncludeEphemeralToStorage(on) {
  try {
    if (on) sessionStorage.setItem(STATS_INCLUDE_EPHEMERAL_KEY, '1')
    else sessionStorage.removeItem(STATS_INCLUDE_EPHEMERAL_KEY)
  } catch {
    /* ignore */
  }
}

/** 合并玩法等参数；若已勾选包含缓存则附带 include_ephemeral=true */
export function statsQuery(extra = {}) {
  const q = { ...extra }
  if (statsIncludeEphemeralFromStorage()) q.include_ephemeral = true
  const tr = statsTimeRangeFromStorage()
  if (tr.game_creation_from != null) q.game_creation_from = tr.game_creation_from
  if (tr.game_creation_to != null) q.game_creation_to = tr.game_creation_to
  return q
}

/** 与后端 game_modes.MODE_BUCKET_LABELS 一致，供下拉框使用 */
export const MODE_OPTIONS = [
  { value: 'all', label: '全部' },
  { value: 'sr_like', label: '召唤师峡谷' },
  { value: 'aram_like', label: '极地大乱斗' },
  { value: 'arena_like', label: '斗魂竞技场' },
  { value: 'other', label: '其它' }
]

export async function getMetaGameModes() {
  const { data } = await http.get('/meta/game-modes')
  return data
}

/** 腾讯大区 TENCENT_* 列表（含中文名），用于手动添加其它大区玩家 */
export async function getTencentServers() {
  const { data } = await http.get('/meta/tencent-servers')
  return data
}

export async function getOverview(params = {}) {
  const { data } = await http.get('/overview', { params })
  return data
}

export async function listUsers() {
  const { data } = await http.get('/users')
  return data
}

export async function createUser(body) {
  const { data } = await http.post('/users', body)
  return data
}

export async function updateUser(id, body) {
  const { data } = await http.patch(`/users/${id}`, body || {})
  return data
}

export async function createActivityLog(body) {
  const { data } = await http.post('/activity/log', body || {})
  return data
}

export async function listActivityLogs(limit = 100) {
  const { data } = await http.get('/activity/logs', { params: { limit } })
  return data
}

export async function sync(body) {
  const { data } = await http.post('/sync', body || {}, { timeout: SYNC_HTTP_TIMEOUT_MS })
  return data
}

/** 按 LCU gameId 会话缓存一局（关闭后端或手动清空后删除，不计入统计） */
export async function cacheImportGame(gameId) {
  const { data } = await http.post('/cache/game', { game_id: gameId })
  return data
}

export async function clearCacheBattles() {
  const { data } = await http.delete('/cache/games')
  return data
}

/** 与 sync 相同参数；拉取已绑定玩家战绩但全部写入会话缓存（不计统计，关后端清空） */
export async function cacheSync(body) {
  const { data } = await http.post('/cache/sync', body || {}, { timeout: SYNC_HTTP_TIMEOUT_MS })
  return data
}

/** 不入库：当前登录召唤师 + 战绩首页摘要 */
export async function lcuPreview(params) {
  const { data } = await http.get('/lcu/preview', { params })
  return data
}

/**
 * @param {number|{game_name?:string,tag_line?:string,riot_id?:string}} query
 * @param {{ mode?: string }} [extra] mode= all|sr_like|aram_like|arena_like|other
 */
export async function userStats(query, extra = {}) {
  const params = { ...extra }
  if (typeof query === 'number' && Number.isFinite(query)) {
    const { data } = await http.get(`/users/${query}/stats`, { params })
    return data
  }
  const { data } = await http.get('/users/stats', { params: { ...query, ...params } })
  return data
}

/**
 * @param {number|{riot_id?:string,game_name?:string,tag_line?:string}} query
 * @param {{ mode?: string, window?: number }} [extra]
 */
export async function userTrends(query, extra = {}) {
  const params = { ...extra }
  if (typeof query === 'number' && Number.isFinite(query)) {
    const { data } = await http.get(`/users/${query}/trends`, { params })
    return data
  }
  const { data } = await http.get('/users/trends', { params: { ...query, ...params } })
  return data
}

export async function userActivity(userId, extra = {}) {
  const { data } = await http.get(`/users/${userId}/activity`, { params: extra })
  return data
}

export async function userRecentMatches(userId, limit = 40, extra = {}) {
  const { data } = await http.get(`/users/${userId}/recent-matches`, { params: { limit, ...extra } })
  return data
}

export async function rankings(kind, limit, extra = {}) {
  const { data } = await http.get('/rankings', { params: { kind, limit, ...extra } })
  return data
}

/** 排行榜页箱线图：各玩家单场指标五数概括（与 rankings 同 mode / include_ephemeral） */
export async function rankingsMetricBoxplots(extra = {}) {
  const { data } = await http.get('/rankings/metric-boxplots', { params: extra })
  return data
}

/** 召唤师峡谷分路表现（全队；仅 sr_like，不受 mode 参数影响） */
export async function lanePerformance(extra = {}) {
  const { data } = await http.get('/lane-performance', { params: extra })
  return data
}

export async function getRandomDraftConfig() {
  const { data } = await http.get('/random-draft/config')
  return data
}

export async function saveRandomDraftConfig(config) {
  const { data } = await http.put('/random-draft/config', { config })
  return data
}

export async function getRandomDraftPools(extra = {}) {
  const { data } = await http.get('/random-draft/pools', { params: extra })
  return data
}

export async function refreshRandomDraftPoolsFromOpgg(body = {}) {
  const { data } = await http.post('/random-draft/pools/opgg-refresh', body || {})
  return data
}

export async function rollRandomDraft(body) {
  const { data } = await http.post('/random-draft/roll', body || {})
  return data
}

/** @param {number|{game_name?:string,tag_line?:string,riot_id?:string}} query */
export async function userHeroes(query, minGames, extra = {}) {
  const params = { min_games: minGames, ...extra }
  if (typeof query === 'number' && Number.isFinite(query)) {
    const { data } = await http.get(`/users/${query}/heroes`, { params })
    return data
  }
  const { data } = await http.get('/users/heroes', {
    params: { ...query, ...params }
  })
  return data
}

/** 已绑定玩家池中出现过的英雄列表（含出场次数），随 mode 过滤玩法 */
export async function championsPlayed(extra = {}) {
  const { data } = await http.get('/meta/champions-played', { params: extra })
  return data
}

/** 指定 champion_id：各绑定玩家在该英雄上的汇总 */
export async function heroesByChampion(championId, extra = {}) {
  const { data } = await http.get('/heroes/by-champion', {
    params: { champion_id: championId, ...extra }
  })
  return data
}

export async function partyStats(minGames, extra = {}) {
  const { data } = await http.get('/party-stats', { params: { min_games: minGames, ...extra } })
  return data
}

/**
 * 双排同队：user_a user_b 为绑定用户的 id。
 * extra 可含 champion_id（同队且至少一人玩该英雄）、champion_id_a/b、recent_limit、mode 等。
 */
export async function duoStats(userA, userB, extra = {}) {
  const { data } = await http.get('/stats/duo', {
    params: { user_a: userA, user_b: userB, ...extra }
  })
  return data
}

export async function battles(page, limit) {
  const { data } = await http.get('/battles', { params: { page, limit } })
  return data
}

/** 卡片化战绩列表：每局含 battle + participants + focus_participant */
export async function battlesRich(page, limit, focusUserId, extra = {}) {
  const params = { page, limit, ...extra }
  if (focusUserId != null && focusUserId !== '') params.focus_user_id = focusUserId
  const { data } = await http.get('/battles/rich', { params })
  return data
}

/** 单局详情（与 rich 列表展开一致） */
export async function gameDetails(gameId) {
  const { data } = await http.get(`/games/${gameId}/details`)
  return data
}

/** --- 开黑趣味（/api/fun）--- */
export async function funWarCriminal(extra = {}) {
  const { data } = await http.get('/fun/war-criminal-ranking', { params: statsQuery(extra) })
  return data
}

export async function funCarryMe(extra = {}) {
  const { data } = await http.get('/fun/carry-me-ranking', { params: statsQuery(extra) })
  return data
}

export async function funFeedIndex(extra = {}) {
  const { data } = await http.get('/fun/feed-index', { params: statsQuery(extra) })
  return data
}

export async function funLaneConflicts(extra = {}) {
  const { data } = await http.get('/fun/lane-conflicts', { params: statsQuery(extra) })
  return data
}

export async function funStreaks(userIds, extra = {}) {
  const ids = Array.isArray(userIds) ? userIds.join(',') : String(userIds || '')
  const { data } = await http.get('/fun/streaks', { params: statsQuery({ user_ids: ids, ...extra }) })
  return data
}

export async function funDuoSynergy(userA, userB, extra = {}) {
  const { data } = await http.get('/fun/duo-synergy', {
    params: statsQuery({ user_a: userA, user_b: userB, ...extra })
  })
  return data
}

export async function funDuoDebt(userA, userB, extra = {}) {
  const { data } = await http.get('/fun/duo-debt', {
    params: statsQuery({ user_a: userA, user_b: userB, ...extra })
  })
  return data
}

export async function funSquadStats(userIds, extra = {}) {
  const ids = Array.isArray(userIds) ? userIds.join(',') : String(userIds || '')
  const { data } = await http.get('/fun/squad-stats', { params: statsQuery({ user_ids: ids, ...extra }) })
  return data
}

export async function funSquadStatsById(squadId, extra = {}) {
  const { data } = await http.get('/fun/squad-stats', {
    params: statsQuery({ squad_id: squadId, ...extra })
  })
  return data
}

export async function listSquads() {
  const { data } = await http.get('/squads')
  return data
}

export async function createSquad(body) {
  const { data } = await http.post('/squads', body)
  return data
}

export async function deleteSquad(id) {
  const { data } = await http.delete(`/squads/${id}`)
  return data
}

export async function funDailyOmen(userId, extra = {}) {
  const { data } = await http.get('/fun/daily-omen', { params: statsQuery({ user_id: userId, ...extra }) })
  return data
}

export async function funHighlights(extra = {}) {
  const { data } = await http.get('/fun/highlights', { params: statsQuery(extra) })
  return data
}

export async function createHighlight(body) {
  const { data } = await http.post('/fun/highlights', body)
  return data
}

export async function deleteHighlight(id) {
  const { data } = await http.delete(`/fun/highlights/${id}`)
  return data
}

export async function funComebackStatus() {
  const { data } = await http.get('/fun/comeback-status')
  return data
}

/** LLM 配置状态（不含密钥） */
export async function getLlmStatus() {
  const { data } = await http.get('/llm/status')
  return data
}

/** QQ Bot 状态（不含密钥） */
export async function getQqBotStatus() {
  const { data } = await http.get('/qq-bot/status')
  return data
}

/** QQ Bot 内存对话快照（只读，不含密钥） */
export async function getQqBotConversations() {
  const { data } = await http.get('/qq-bot/conversations')
  return data
}

/** OpenAI 风格 tools 定义（与 Chat Completions 的 tools 字段结构一致） */
export async function getLlmTools() {
  const { data } = await http.get('/llm/tools')
  return data
}

/** 本服务 LLM 对话接口说明（无密钥） */
export async function getLlmChatSpec() {
  const { data } = await http.get('/llm/chat/spec')
  return data
}

/**
 * LLM 对话：服务端走 OpenAI-compatible Chat Completions + 工具循环。
 * @param {{ messages: Array<{role:string,content?:string,tool_calls?:unknown,tool_call_id?:string}>, time_range_override?: Record<string, unknown>, system_prompt?: string, debug?: boolean }} body
 */
export async function postLlmChat(body) {
  const { data } = await http.post('/llm/chat', body, { timeout: 300000 })
  return data
}

/** 保存 AI 对话并生成分享链接 */
export async function createLlmShare(body) {
  const { data } = await http.post('/llm/shares', body)
  return data
}

/** 读取分享的 AI 对话（只读） */
export async function getLlmShare(token) {
  const { data } = await http.get(`/llm/shares/${encodeURIComponent(token)}`)
  return data
}

export async function generateNightReport(body) {
  const { data } = await http.post('/llm/night-report', body || {}, { timeout: 300000 })
  return data
}

export async function saveNightReport(body) {
  const { data } = await http.post('/night-reports', body || {})
  return data
}

export async function listNightReports(limit = 50) {
  const { data } = await http.get('/night-reports', { params: { limit } })
  return data
}

export async function getNightReport(id) {
  const { data } = await http.get(`/night-reports/${id}`)
  return data
}

export async function shareNightReport(id) {
  const { data } = await http.post(`/night-reports/${id}/share`)
  return data
}

export async function getSharedNightReport(token) {
  const { data } = await http.get(`/night-reports/share/${encodeURIComponent(token)}`)
  return data
}

export async function addNightReportComment(id, body) {
  const { data } = await http.post(`/night-reports/${id}/comments`, body || {})
  return data
}
