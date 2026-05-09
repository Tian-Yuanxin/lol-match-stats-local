/**
 * 详尽表格：横向十人对比，指标来自 battle_detail 列 + stats_json（LCU participant.stats）。
 */

/** @typedef {{ gameDurationSec?: number }} MatrixCtx */

/** @typedef {{ title: string, rows: object[] }} DetailMatrixGroup */

/** @type {DetailMatrixGroup[]} */
export const DETAIL_MATRIX_GROUPS = [
  {
    title: '基础数据',
    rows: [
      { label: 'K/D/A', kind: 'kda' },
      { label: '参团率', kind: 'kp' },
      { label: '金币', columnKey: 'gold_earned' },
      { label: '补刀', columnKey: 'cs' },
      { label: '视野得分', columnKey: 'vision_score' }
    ]
  },
  {
    title: '经济',
    rows: [
      { label: '每分钟金币', kind: 'gpm' },
      { label: '装备花费', statKey: 'goldSpent' },
      { label: '金币净值', kind: 'netGold' }
    ]
  },
  {
    title: '对英雄伤害',
    rows: [
      { label: '对英雄总伤害', statKey: 'totalDamageDealtToChampions' },
      { label: '对英雄物理伤害', statKey: 'physicalDamageDealtToChampions' },
      { label: '对英雄魔法伤害', statKey: 'magicDamageDealtToChampions' },
      { label: '对英雄真实伤害', statKey: 'trueDamageDealtToChampions' }
    ]
  },
  {
    title: '总伤害输出',
    rows: [
      { label: '总伤害输出', statKey: 'totalDamageDealt' },
      { label: '物理伤害输出', statKey: 'physicalDamageDealt' },
      { label: '魔法伤害输出', statKey: 'magicDamageDealt' },
      { label: '真实伤害输出', statKey: 'trueDamageDealt' }
    ]
  },
  {
    title: '战略点伤害',
    rows: [
      { label: '对战略点伤害', statKey: 'damageDealtToObjectives' },
      { label: '对防御塔伤害', statKey: 'damageDealtToTurrets' },
      {
        label: '对建筑物伤害',
        statKey: 'damageDealtToBuildings',
        altKeys: ['damageBuilding']
      },
      {
        label: '对史诗野怪伤害',
        statKey: 'damageDealtToEpicMonsters',
        altKeys: ['damageDealtToEpics']
      }
    ]
  },
  {
    title: '承受伤害',
    rows: [
      { label: '承受总伤害', statKey: 'totalDamageTaken' },
      { label: '承受物理伤害', statKey: 'physicalDamageTaken' },
      { label: '承受魔法伤害', statKey: 'magicalDamageTaken', altKeys: ['magicDamageTaken'] },
      { label: '承受真实伤害', statKey: 'trueDamageTaken' }
    ]
  },
  {
    title: '治疗与回复',
    rows: [
      { label: '总治疗量', statKey: 'totalHeal' },
      { label: '对队友治疗', statKey: 'totalHealsOnTeammates' },
      { label: '参与回复次数', statKey: 'totalUnitsHealed', numberStyle: 'plain' }
    ]
  },
  {
    title: '控制与存活',
    rows: [
      { label: '硬控敌方时长', statKey: 'timeCCingOthers', format: 'durationSec' },
      { label: '造成控制总时长', statKey: 'totalTimeCrowdControlDealt', format: 'durationSec' },
      { label: '最长存活时间', statKey: 'longestTimeSpentLiving', format: 'durationSec' }
    ]
  },
  {
    title: '缓和伤害',
    rows: [{ label: '自我缓和伤害', statKey: 'damageSelfMitigated' }]
  },
  {
    title: '视野与守卫',
    rows: [
      { label: '守卫放置', statKey: 'wardsPlaced', numberStyle: 'plain' },
      { label: '守卫摧毁', statKey: 'wardsKilled', numberStyle: 'plain' },
      { label: '真眼购买', statKey: 'visionWardsBoughtInGame', numberStyle: 'plain' },
      { label: '饰品眼购买', statKey: 'sightWardsBoughtInGame', numberStyle: 'plain' }
    ]
  },
  {
    title: '推进与打野',
    rows: [
      { label: '防御塔摧毁', statKey: 'turretKills', altKeys: ['towerKills'], numberStyle: 'plain' },
      { label: '水晶摧毁', statKey: 'inhibitorKills', numberStyle: 'plain' },
      { label: '野怪补刀', statKey: 'neutralMinionsKilled', numberStyle: 'plain' },
      { label: '敌方野区野怪', statKey: 'neutralMinionsKilledEnemyJungle', numberStyle: 'plain' },
      { label: '己方野区野怪', statKey: 'neutralMinionsKilledTeamJungle', numberStyle: 'plain' }
    ]
  },
  {
    title: '多杀与连杀',
    rows: [
      { label: '双杀', statKey: 'doubleKills', numberStyle: 'plain' },
      { label: '三杀', statKey: 'tripleKills', numberStyle: 'plain' },
      { label: '四杀', statKey: 'quadraKills', numberStyle: 'plain' },
      { label: '五杀', statKey: 'pentaKills', numberStyle: 'plain' },
      { label: '最大连杀', statKey: 'largestKillingSpree', numberStyle: 'plain' },
      { label: '最高多杀', statKey: 'largestMultiKill', numberStyle: 'plain' }
    ]
  }
]

/**
 * 与客户端/Akari 类似：较大整数用「万」缩写。
 * @param {number} n
 */
export function formatMatrixNumber(n) {
  if (!Number.isFinite(n)) return '—'
  if (n === 0) return '0'
  const abs = Math.abs(n)
  if (abs >= 10000) {
    const w = n / 10000
    let s = w.toFixed(2)
    s = s.replace(/\.?0+$/, '')
    return `${s}万`
  }
  return Math.round(n).toLocaleString('zh-CN')
}

/**
 * participant.stats 中时长类字段一般为秒。
 * @param {number} n
 */
export function formatDurationSec(n) {
  if (!Number.isFinite(n) || n < 0) return '—'
  const sec = Math.round(Number(n))
  if (sec < 60) return `${sec} 秒`
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${m}分${String(s).padStart(2, '0')}秒`
}

/**
 * @param {number} v
 * @param {Record<string, unknown>} row
 */
function formatStatNumeric(v, row) {
  if (row.format === 'durationSec') return formatDurationSec(v)
  if (row.numberStyle === 'plain') return Math.round(v).toLocaleString('zh-CN')
  return formatMatrixNumber(v)
}

/**
 * @param {Record<string, unknown>} p enrich 后的参与者（含 _stats）
 * @param {Record<string, unknown>} row 行定义
 * @param {MatrixCtx} [ctx]
 */
export function matrixCellDisplay(p, row, ctx = {}) {
  if (row.kind === 'kda') {
    const k = Number(p.kills) || 0
    const d = Number(p.deaths) || 0
    const a = Number(p.assists) || 0
    return `${k} / ${d} / ${a}`
  }
  if (row.kind === 'kp') {
    const n = Number(p.kill_participation)
    return Number.isFinite(n) ? `${(n * 100).toFixed(0)}%` : '—'
  }
  if (row.kind === 'gpm') {
    const dur = Number(ctx.gameDurationSec) || 0
    const min = Math.max(dur / 60, 1 / 60)
    const g = Number(p.gold_earned) || 0
    if (!dur || !Number.isFinite(g)) return '—'
    return (g / min).toFixed(1)
  }
  if (row.kind === 'netGold') {
    const st = p._stats && typeof p._stats === 'object' ? p._stats : {}
    const earned = Number(p.gold_earned)
    const spent = Number(st.goldSpent)
    if (!Number.isFinite(earned) || !Number.isFinite(spent)) return '—'
    return formatMatrixNumber(earned - spent)
  }

  if (row.columnKey) {
    const raw = p[row.columnKey]
    const v = Number(raw)
    if (!Number.isFinite(v)) return '—'
    if (row.columnKey === 'gold_earned') return formatMatrixNumber(v)
    return Math.round(v).toLocaleString('zh-CN')
  }

  const st = p._stats && typeof p._stats === 'object' ? p._stats : {}
  const keys = [row.statKey, ...(row.altKeys || [])].filter(Boolean)
  for (const key of keys) {
    if (key == null || st[key] === undefined || st[key] === null) continue
    const v = Number(st[key])
    if (Number.isFinite(v)) return formatStatNumeric(v, row)
  }
  return '—'
}
