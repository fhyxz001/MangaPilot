import { isUnreadBook } from './coverArt'
import type { ShelfBookData } from './types'

function unitRand(seed: number) {
  const a = (seed + 0x6d2b79f5) | 0
  let t = Math.imul(a ^ (a >>> 15), 1 | a)
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}

export const paperColors = { aged: 0xf5e5c9, fresh: 0xfff9ee } as const

/** 近景为标准单位；书店仅做等比缩放。同一本书的判型、纸色与护封不随陈列位置变化。 */
export function bookAppearance(book: ShelfBookData) {
  let seed = 2166136261
  for (let i = 0; i < book.id.length; i++) seed = Math.imul(seed ^ book.id.charCodeAt(i), 16777619)
  // 新書判、B6、A5：基准高度、宽高比、比例浮动、书厚下限及浮动。
  const roll = unitRand(seed + 17)
  const [height, ratio, spread, minDepth, depthRange] =
    roll < 0.62
      ? [2.22, 0.636, 0.012, 0.175, 0.068]
      : roll < 0.9
        ? [2.33, 0.703, 0.014, 0.215, 0.072]
        : [2.52, 0.705, 0.012, 0.248, 0.076]
  const h = height + unitRand(seed + 23) * 0.06
  const binding = Math.imul(seed ^ (seed >>> 16), 0x45d9f3b)
  const wrapped = (binding & 255) < 102
  const aged = ((binding >>> 16) & 3) === 0
  return {
    h,
    w: h * (ratio + (unitRand(seed + 11) - 0.5) * spread),
    d: minDepth + unitRand(seed + 37) * depthRange,
    zJitter: (unitRand(seed + 53) - 0.5) * 0.12,
    leanZ: (unitRand(seed + 71) - 0.5) * 0.018,
    wrapped,
    highlight: 0.24 + ((binding >>> 8) & 255) / 500,
    aged,
    paperColor: aged ? paperColors.aged : paperColors.fresh,
    roughness: wrapped ? 0.38 : 0.69,
    hasObi: isUnreadBook(book),
    featuredBand: Boolean(binding & 0x40000),
  }
}
