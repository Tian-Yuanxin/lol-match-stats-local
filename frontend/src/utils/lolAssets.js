/**
 * Data Dragon 静态资源（物品、法术、符文）。版本与后端 champions.DDRAGON_VERSION 对齐思路一致，可偶尔手动更新。
 */
export const DDRAGON_VERSION = '14.23.1'

const IMG_BASE = `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VERSION}`

/** @param {number|string} itemId */
export function ddragonItemIconUrl(itemId) {
  const id = Number(itemId)
  if (!Number.isFinite(id) || id <= 0) return ''
  return `${IMG_BASE}/img/item/${id}.png`
}

let summonerSpellCache = null
let summonerPromise = null

async function loadSummonerSpellMap() {
  if (summonerSpellCache) return summonerSpellCache
  if (!summonerPromise) {
    summonerPromise = fetch(`${IMG_BASE}/data/zh_CN/summoner.json`)
      .then((r) => r.json())
      .then((data) => {
        const map = new Map()
        const raw = data?.data || {}
        for (const v of Object.values(raw)) {
          const sid = Number(v?.key)
          const img = v?.image?.full
          if (Number.isFinite(sid) && img) map.set(sid, `${IMG_BASE}/img/spell/${img}`)
        }
        summonerSpellCache = map
        return map
      })
      .catch(() => {
        summonerSpellCache = new Map()
        return summonerSpellCache
      })
  }
  return summonerPromise
}

/** @param {number|string} spellId */
export async function ddragonSummonerSpellIconUrl(spellId) {
  const id = Number(spellId)
  if (!Number.isFinite(id) || id <= 0) return ''
  const map = await loadSummonerSpellMap()
  return map.get(id) || ''
}

let perkIconCache = null
let perkPromise = null

async function loadPerkIconMap() {
  if (perkIconCache) return perkIconCache
  if (!perkPromise) {
    perkPromise = fetch(`${IMG_BASE}/data/zh_CN/runesReforged.json`)
      .then((r) => r.json())
      .then((trees) => {
        const map = new Map()
        if (!Array.isArray(trees)) return map
        for (const tree of trees) {
          if (tree?.id != null && tree.icon) {
            map.set(Number(tree.id), `https://ddragon.leagueoflegends.com/cdn/img/${tree.icon}`)
          }
          for (const slot of tree.slots || []) {
            for (const rune of slot.runes || []) {
              if (rune?.id != null && rune.icon) {
                map.set(Number(rune.id), `https://ddragon.leagueoflegends.com/cdn/img/${rune.icon}`)
              }
            }
          }
        }
        perkIconCache = map
        return map
      })
      .catch(() => {
        perkIconCache = new Map()
        return perkIconCache
      })
  }
  return perkPromise
}

/** @param {number|string} perkOrStyleId rune id 或 perk 树 id */
export async function ddragonPerkIconUrl(perkOrStyleId) {
  const id = Number(perkOrStyleId)
  if (!Number.isFinite(id) || id <= 0) return ''
  const map = await loadPerkIconMap()
  return map.get(id) || ''
}
