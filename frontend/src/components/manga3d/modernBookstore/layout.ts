import type { ShelfBookData } from '../types'

/** 面向展厅时左侧为平铺岛台，右侧为立式精选台，中间留出通道。 */
export const store = {
  width: 8,
  depth: 9,
  height: 4.2,
  backZ: -2.15,
  island: { width: 2.94, depth: 2.14, height: 0.65, x: -1.76, z: 0.1 },
  featured: { width: 2.94, depth: 0.65, height: 1.02, x: 1.76, z: 0.1 },
}
export type StoreDimensions = typeof store

/** 侧柜从后墙延伸至入口，层板与书本共用每格的底面中心。 */
export const wallShelf = {
  start: -2.05,
  bays: 4,
  span: 1.6,
  rows: 6,
  pitch: 0.56,
  base: 0.24,
  depth: 0.4,
}
export const regions = { island: '中央岛台', featured: '精选区' } as const
export type DisplayRegion = keyof typeof regions
export type DisplayStyle = 'face' | 'flat'
export type Point = [number, number, number]

/** position 为书本中心，尺寸始终按直立封面计。 */
export interface BookSlot {
  book: ShelfBookData
  region: DisplayRegion
  style: DisplayStyle
  position: Point
  rotationY: number
  width: number
  height: number
  depth: number
}

const columns = 6

// 由书目 ID 固定开本与摆放偏差，换画质、切换主题不会让书本跳位。
function edition(id: string) {
  let seed = 5381
  for (const char of id) seed = Math.imul(seed, 33) ^ char.charCodeAt(0)
  const variation = (bit: number) => ((seed >>> bit) & 15) / 7.5 - 1
  const scale = 1 + variation(0) * 0.032
  return {
    size: { width: 0.395 * scale, height: 0.58 * scale, depth: 0.078 + variation(4) * 0.012 },
    turn: variation(8) * 0.045,
    offset: variation(12) * 0.014,
  }
}

/** 每页 24 本：精选台一排、岛台三排。优先展示本页已加入精选的书，不改变目录顺序。 */
export function planModernBookstoreLayout(
  books: ShelfBookData[],
  { island, featured }: StoreDimensions = store,
  pinIds?: ReadonlySet<string>,
): BookSlot[] {
  const unique = new Map<string, ShelfBookData>()
  for (const book of books) if (!unique.has(book.id)) unique.set(book.id, book)
  const page = Array.from(unique.values())
  const pinned = page.filter(book => pinIds?.has(book.id))
  const count = Math.min(columns, Math.max(pinned.length, Math.round(page.length / 4)))
  const display = new Set([...pinned, ...page.filter(book => !pinIds?.has(book.id))].slice(0, count))
  const flatCount = page.length - display.size
  const rows = Math.ceil(flatCount / columns)
  let face = 0,
    flat = 0
  return page.map((book): BookSlot => {
    const { size, turn, offset } = edition(book.id)
    if (display.has(book)) {
      const x = ((face++ - (display.size - 1) / 2) * featured.width) / columns
      return {
        ...size,
        book,
        region: 'featured',
        style: 'face',
        rotationY: turn * 0.65,
        position: [featured.x + x, featured.height + size.height / 2, featured.z + offset],
      }
    }
    const row = Math.floor(flat / columns)
    const length = Math.min(columns, flatCount - row * columns)
    const x = (((flat++ % columns) - (length - 1) / 2) * island.width) / columns
    const z = island.z + (((rows - 1) / 2 - row) * island.depth) / 3
    return {
      ...size,
      book,
      region: 'island',
      style: 'flat',
      rotationY: turn,
      position: [island.x + x, island.height + size.depth / 2, z + offset],
    }
  })
}
