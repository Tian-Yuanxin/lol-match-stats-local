/**
 * 与 LeagueAkari game-data.ts GameMode 注释一致
 * @see LeagueAkari src/shared/types/league-client/game-data.ts
 */
export const GAME_MODE_ZH = {
  NEXUSBLITZ: '极限闪击',
  URF: '无限火力 / 无限乱斗',
  PRACTICETOOL: '训练模式',
  SNOWURF: '冰雪无限火力',
  TUTORIAL: '新手教程',
  CLASSIC: '经典',
  ARAM: '极地大乱斗',
  DOOMBOTSTEEMO: '末日人机 - 提莫',
  ULTBOOK: '终极魔典',
  ONEFORALL: '克隆大作战',
  ARSR: '?',
  ASSASSINATE: '血月杀',
  FIRSTBLOOD: '超载',
  PROJECT: '?',
  STARGUARDIAN: '星之守护者',
  BRAWL: '神木之门',
  CHERRY: '斗魂竞技场 (Arena)',
  STRAWBERRY: '无尽狂潮 (Swarm)',
  KIWI: '海克斯大乱斗',
}

/**
 * @param {string | null | undefined} code LCU gameMode
 * @returns {string} 中文名；未收录则返回原 code
 */
export function gameModeLabel(code) {
  if (code == null || code === '') return '—'
  const key = String(code).toUpperCase()
  return GAME_MODE_ZH[key] ?? String(code)
}
