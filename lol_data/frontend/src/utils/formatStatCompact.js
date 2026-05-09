/**
 * 统计表格用紧凑数值：≥1000 用 k（ Kil），最多保留两位小数并去掉末尾 0。
 */

function trimDecimalString(s) {
  if (typeof s !== 'string' || !s.includes('.')) return s
  return s.replace(/\.?0+$/, '')
}

/**
 * @param {unknown} v
 * @returns {string}
 */
export function formatStatCompact(v) {
  if (v === null || v === undefined || v === '') return '—'
  const x = Number(v)
  if (!Number.isFinite(x)) return '—'

  const abs = Math.abs(x)
  if (abs >= 1000) {
    const k = x / 1000
    return `${trimDecimalString(k.toFixed(2))}k`
  }

  if (Number.isInteger(x) || Math.abs(x - Math.round(x)) < 1e-9) {
    return String(Math.round(x))
  }

  return trimDecimalString(x.toFixed(2))
}

/**
 * @param {unknown} v
 * @param {number} [digits]
 */
export function formatPercentFixed(v, digits = 2) {
  const x = Number(v)
  if (!Number.isFinite(x)) return '—'
  const d = Math.min(Math.max(Number(digits) || 2, 0), 2)
  return `${trimDecimalString(x.toFixed(d))}%`
}

/** 始终两位小数 + %，用于卡片内对齐（不去末尾 0 时可改用本函数） */
export function formatPercentTwoDecimals(v) {
  const x = Number(v)
  if (!Number.isFinite(x)) return '—'
  return `${x.toFixed(2)}%`
}
