import type { ShelfBookData } from '../types'

/** 展厅以地面中心为原点，两个展台共用中轴线。 */
export const store = {
  width: 8,
  depth: 9,
  height: 4.2,
  island: { width: 2.94, depth: 2.14, height: 0.65, z: 0.6 },
  featured: { width: 2.94, depth: 0.65, height: 1.02, x: 0, z: -2.55 },
}
export type StoreDimensions = typeof store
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

const size = { width: 0.395, height: 0.58, depth: 0.079 }
const columns = 6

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
    if (display.has(book)) {
      const x = ((face++ - (display.size - 1) / 2) * featured.width) / columns
      return {
        ...size,
        book,
        region: 'featured',
        style: 'face',
        rotationY: 0,
        position: [featured.x + x, featured.height + size.height / 2, featured.z],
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
      rotationY: 0,
      position: [x, island.height + size.depth / 2, z],
    }
  })
}
