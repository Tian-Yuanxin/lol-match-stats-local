import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 120000
})

export async function getOverview() {
  const { data } = await http.get('/overview')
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

/** @param {number|{game_name?:string,tag_line?:string,riot_id?:string}} query */
export async function userStats(query) {
  if (typeof query === 'number' && Number.isFinite(query)) {
    const { data } = await http.get(`/users/${query}/stats`)
    return data
  }
  const { data } = await http.get('/users/stats', { params: query })
  return data
}

export async function rankings(kind, limit) {
  const { data } = await http.get('/rankings', { params: { kind, limit } })
  return data
}

/** @param {number|{game_name?:string,tag_line?:string,riot_id?:string}} query */
export async function userHeroes(query, minGames) {
  if (typeof query === 'number' && Number.isFinite(query)) {
    const { data } = await http.get(`/users/${query}/heroes`, { params: { min_games: minGames } })
    return data
  }
  const { data } = await http.get('/users/heroes', {
    params: { ...query, min_games: minGames }
  })
  return data
}

export async function partyStats(minGames) {
  const { data } = await http.get('/party-stats', { params: { min_games: minGames } })
  return data
}

export async function battles(page, limit) {
  const { data } = await http.get('/battles', { params: { page, limit } })
  return data
}
