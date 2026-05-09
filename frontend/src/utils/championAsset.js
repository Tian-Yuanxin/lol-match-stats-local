/**
 * 与 LeagueAkari ChampionIcon 相同虚拟路径：/lol-game-data/assets/v1/champion-icons/<id>.png
 * 经 Flask /api/lcu/game-data/assets/... 代理；LCU 不可用时后端自动改 CDN。
 */
export function championIconSrc(championId) {
  const id = Number(championId)
  if (!Number.isFinite(id) || id <= 0) return ''
  return `/api/lcu/game-data/assets/v1/champion-icons/${id}.png`
}
