import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 120000
})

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
