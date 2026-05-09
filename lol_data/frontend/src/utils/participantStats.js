/**
 * battle_detail.stats_json：LCU match 里 participants[].stats + 入库合并的 spell1Id/spell2Id。
 */
export function parseBattleDetailStats(row) {
  const raw = row?.stats_json
  if (!raw) return {}
  if (typeof raw === 'object') return raw
  try {
    return JSON.parse(String(raw))
  } catch {
    return {}
  }
}

/** @param {Record<string, unknown>} row battle_detail 行 */
export function enrichParticipantRow(row) {
  const st = parseBattleDetailStats(row)
  return { ...row, _stats: st }
}

/** @param {Record<string, unknown>} st */
export function participantItems(st) {
  if (!st || typeof st !== 'object') return []
  const arr = []
  for (let i = 0; i <= 6; i += 1) {
    const k = `item${i}`
    arr.push(Number(st[k]) || 0)
  }
  return arr
}

/** @param {Record<string, unknown>} st */
export function damageTaken(st) {
  const n = Number(st?.totalDamageTaken)
  return Number.isFinite(n) ? n : 0
}

/** @param {Record<string, unknown>} st */
export function champLevel(st) {
  const n = Number(st?.champLevel)
  return Number.isFinite(n) ? n : null
}
