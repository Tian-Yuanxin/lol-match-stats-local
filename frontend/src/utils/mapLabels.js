/** 常见 map_id（LCU / match history）；未知则返回数字字符串 */
export const MAP_ID_ZH = {
  11: '召唤师峡谷',
  12: '嚎哭深渊',
  21: '极限闪击',
  30: '斗魂竞技场',
  34: '奥德赛',
  35: '奥德赛（专用）',
  42: '无尽狂潮',
  43: '无尽狂潮（专用）',
  44: '竞技场相关',
  45: '云顶之弈（占位）',
  101: '扭曲丛林（旧）'
}

export function mapLabel(mapId) {
  if (mapId == null || mapId === '') return '—'
  const k = Number(mapId)
  if (!Number.isFinite(k)) return String(mapId)
  return MAP_ID_ZH[k] ?? `地图 ${k}`
}
