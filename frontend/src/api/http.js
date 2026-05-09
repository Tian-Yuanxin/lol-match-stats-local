import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 120000
})

const STATS_INCLUDE_EPHEMERAL_KEY = 'lol_stats_include_ephemeral'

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

export async function sync(body) {
  const { data } = await http.post('/sync', body || {})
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
  const { data } = await http.post('/cache/sync', body || {})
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

export async function rankings(kind, limit, extra = {}) {
  const { data } = await http.get('/rankings', { params: { kind, limit, ...extra } })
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

/** 双排同队：user_a user_b 为绑定用户的 id；默认 mode=sr_like */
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
export async function battlesRich(page, limit, focusUserId) {
  const params = { page, limit }
  if (focusUserId != null && focusUserId !== '') params.focus_user_id = focusUserId
  const { data } = await http.get('/battles/rich', { params })
  return data
}

/** 单局详情（与 rich 列表展开一致） */
export async function gameDetails(gameId) {
  const { data } = await http.get(`/games/${gameId}/details`)
  return data
}
