import { bookAppearance } from '../bookAppearance'
import type { ShelfBookData } from '../types'

/** 面向展厅时左侧为 01 阶梯平铺展台，右侧为 02 继续阅读端台，左墙为带分区标签馆藏书架，右墙为无标签未刮削书架。 */
export const store = {
  width: 8,
  depth: 9,
  height: 4.2,
  backZ: -2.15,
  island: { width: 2.94, depth: 2.04, height: 0.56, x: -1.76, z: 0.1 },
  featured: { width: 2.94, depth: 0.68, height: 0.9, x: 1.76, z: 0.1 },
  /** 右前侧二次元等身立牌摆放位（用户可自定义立绘、缩放与朝向角）。 */
  standee: { x: 2.66, z: 1.88, baseHeight: 1.68 },
}
export type StoreDimensions = typeof store

/** 日系五层钢架货架尺寸，顶棚灯箱悬挂在 y=3.08..3.66。 */
export const wallShelf = {
  start: -2.05,
  bays: 4,
  span: 1.6,
  rows: 5,
  pitch: 0.56,
  base: 0.24,
  depth: 0.44,
  canopyBottom: 3.08,
  canopyHeight: 0.58,
}

/** 01 阶梯平铺展台的倾斜角度（向入口镜头前倾 16°）与三层阶梯偏移。 */
export const islandWaterfall = {
  tiltX: 0.28,
  tiers: [
    { zOffset: -0.62, y: 0.84 },
    { zOffset: 0.0, y: 0.65 },
    { zOffset: 0.62, y: 0.46 },
  ],
  tierDepth: 0.6,
} as const

export const regions = { island: '漫画推荐', featured: '继续阅读' } as const
export type DisplayRegion = keyof typeof regions
export type DisplayStyle = 'face' | 'flat'
export type Point = [number, number, number]

/** position 为书本中心，尺寸始终按直立封面计；tiltX 使用 YXZ 欧拉序控制前后倾角。 */
export interface BookSlot {
  book: ShelfBookData
  region: DisplayRegion
  style: DisplayStyle
  position: Point
  rotationY: number
  tiltX?: number
  width: number
  height: number
  depth: number
}

const columns = 6
export const LEFT_BAY_LABELS: [string, string, string, string] = ['恋爱日常', '绅士向', '心理悬疑', '奇幻异世界']

const BAY_KEYWORDS: readonly (readonly string[])[] = [
  [
    '恋爱',
    '爱情',
    '纯爱',
    '日常',
    '校园',
    '百合',
    '青春',
    '治愈',
    '甜',
    '喜剧',
    '搞笑',
    '美食',
    '家庭',
    'ラブコメ',
    '恋愛',
    '日常系',
    'romance',
    'slice of life',
    'school',
    'yuri',
    'comedy',
    'wholesome',
    'romcom',
  ],
  [
    '绅士',
    '福利',
    '卖肉',
    '色气',
    '肉番',
    '后宫',
    '成人',
    '工口',
    '官能',
    '诱惑',
    '性感',
    'エロ',
    'ハーレム',
    'r18',
    '18x',
    'nsfw',
    'ecchi',
    'adult',
    'hentai',
    'lewd',
    'erotic',
    'harem',
    'fetish',
    'mature',
  ],
  [
    '心理',
    '悬疑',
    '推理',
    '惊悚',
    '恐怖',
    '黑暗',
    '致郁',
    '智斗',
    '犯罪',
    '侦探',
    '猎奇',
    '生存',
    '诡异',
    '郁',
    'ミステリー',
    'サスペンス',
    'ホラー',
    'psychological',
    'mystery',
    'thriller',
    'horror',
    'suspense',
    'crime',
    'detective',
    'dark',
    'survival',
    'gore',
    'tragedy',
  ],
  [
    '奇幻',
    '异世界',
    '转生',
    '穿越',
    '魔法',
    '冒险',
    '魔物',
    '勇者',
    '魔王',
    '地下城',
    '精灵',
    '剑与魔法',
    'ファンタジー',
    '異世界',
    '転生',
    'fantasy',
    'isekai',
    'magic',
    'adventure',
    'dungeon',
    'demon',
    'elf',
    'reincarnation',
    'supernatural',
  ],
]

/** 根据真实标签（高权重）与标题/简介关键词将左墙书目归入 4 个固定分区；无匹配时返回 -1。 */
function classifyLeftBay(book: ShelfBookData): number {
  const tagsText = (book.tags ?? []).join(' ').toLowerCase()
  const metaText = [book.title, book.subtitle, book.summary].filter(Boolean).join(' ').toLowerCase()
  let bestIdx = -1
  let bestScore = 0
  BAY_KEYWORDS.forEach((keywords, idx) => {
    let score = 0
    for (const kw of keywords) {
      if (tagsText.includes(kw)) score += 3
      else if (metaText.includes(kw)) score += 1
    }
    if (score > bestScore) {
      bestScore = score
      bestIdx = idx
    }
  })
  return bestIdx
}

/** 取真实系列总卷/话数，缺失时回退到卷号或 1，绝不凭空编造不存在的卷册。 */
export function seriesVolumeCount(book: ShelfBookData): number {
  if (typeof book.volumeCount === 'number' && Number.isFinite(book.volumeCount)) {
    return Math.max(1, Math.floor(book.volumeCount))
  }
  const parsed = Number.parseInt(book.volumeNumber, 10)
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 1
}

/** 左侧书架固定使用四类分区标签。 */
export function computeLeftBayLabels(_leftBooks?: BookSlot[]): [string, string, string, string] {
  return [...LEFT_BAY_LABELS] as [string, string, string, string]
}

/**
 * 生成展厅书位：
 * - exploreBooks（探索模块真实推荐）独占 01 漫画推荐展台（最多 24 本，3 层 × 8 列高密度平铺）。
 * - 当前页馆藏中正在阅读的书进入 02 继续阅读（最多 6 本），其余分配到左右书墙（零重复）。
 */
export function planModernBookstoreLayout(
  books: ShelfBookData[],
  { island, featured }: StoreDimensions = store,
  pinIds?: ReadonlySet<string>,
  exploreBooks?: ShelfBookData[],
): BookSlot[] {
  const unique = new Map<string, ShelfBookData>()
  for (const book of books) if (!unique.has(book.id)) unique.set(book.id, book)
  const page = Array.from(unique.values())
  const hasProgress = page.some(book => (book.progress ?? 0) > 0)

  let display: Set<string>
  if (hasProgress) {
    const reading = page.filter(book => book.progress != null && book.progress > 0 && book.progress < 1)
    const ordered = [...reading.filter(b => pinIds?.has(b.id)), ...reading.filter(b => !pinIds?.has(b.id))]
    display = new Set(ordered.slice(0, columns).map(book => book.id))
  } else {
    const pinned = page.filter(book => pinIds?.has(book.id))
    const count = Math.min(columns, Math.max(pinned.length, Math.round(page.length / 4)))
    display = new Set([...pinned, ...page.filter(book => !pinIds?.has(book.id))].slice(0, count).map(book => book.id))
  }

  const flatCount = page.length - display.size
  const rows = Math.max(1, Math.ceil(flatCount / columns))
  let face = 0,
    flat = 0
  const librarySlots = page.map((book): BookSlot => {
    const { w, h, d, leanZ, zJitter } = bookAppearance(book)
    const size = { width: w / 4, height: h / 4, depth: d / 4 }
    const turn = leanZ * 4.5
    const offset = zJitter * 0.2
    if (display.has(book.id)) {
      const x = ((face++ - (display.size - 1) / 2) * featured.width) / columns
      return {
        ...size,
        book,
        region: 'featured',
        style: 'face',
        rotationY: turn * 0.55,
        tiltX: -0.1,
        position: [featured.x + x, featured.height + size.height / 2 + 0.012, featured.z + 0.04 + offset * 0.5],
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
      tiltX: -Math.PI / 2 + islandWaterfall.tiltX,
      position: [island.x + x, island.height + size.depth / 2, z + offset],
    }
  })

  const uniqueExplore = new Map<string, ShelfBookData>()
  for (const item of exploreBooks ?? []) {
    if (!uniqueExplore.has(item.id) && uniqueExplore.size < 24) uniqueExplore.set(item.id, item)
  }
  const exploreSlots = Array.from(uniqueExplore.values()).map((book): BookSlot => {
    const { w, h, d, leanZ } = bookAppearance(book)
    const size = { width: w / 4, height: h / 4, depth: d / 4 }
    return {
      ...size,
      book,
      region: 'island',
      style: 'flat',
      rotationY: leanZ * 2,
      tiltX: -Math.PI / 2 + islandWaterfall.tiltX,
      position: [island.x, island.height + size.depth / 2, island.z],
    }
  })

  return [...librarySlots, ...exploreSlots]
}

export interface WallPlacement {
  side: -1 | 1
  bay: number
  row: number
  z: number
  style: 'face' | 'spine'
  /** 同系列真实卷册中用于紧邻展开的书脊序号（如 2..N），仅在有真实多卷时生成。 */
  companionVolumes: number[]
  spineStep: number
  spineStartZ: number
  spineHeight: number
  spineThickness: number
  spineDepth: number
}

/** 供三维层渲染的真实同系列展开书脊条目，点击直接关联回所属真实系列。 */
export interface CompanionSpine {
  slot: BookSlot
  volume: number
  side: -1 | 1
  position: Point
  thickness: number
  height: number
  depth: number
}

/**
 * 将当前页书目唯一分配到：
 * - 02 继续阅读 / 01 阶梯平铺展台
 * - 左侧钢架（side = -1）：已刮削 / 常规馆藏，按真实标签归入 4 格分区
 * - 右侧钢架（side = +1）：未刮削漫画（scraped === false），无任何标签
 */
export function partitionStoreBooks(slots: BookSlot[], { island }: StoreDimensions = store) {
  const exploreSlots = slots.filter(slot => Boolean(slot.book.exploreComicId))
  const librarySlots = slots.filter(slot => !slot.book.exploreComicId)
  const featured = librarySlots.filter(slot => slot.region === 'featured')
  // 01 漫画推荐展台仅展示来自探索模块的真实推荐；未配置或无数据时保持空台不塞假书。
  const islandShown = exploreSlots.slice(0, 24)
  const wallAll = librarySlots.filter(slot => slot.region !== 'featured')

  // 01 阶梯平铺展台：最多 3 层 × 8 列（共 24 本）紧凑排列，按格宽等比微缩避免宽开本重叠。
  const cols = islandShown.length <= 6 ? Math.max(1, islandShown.length) : Math.min(8, Math.ceil(islandShown.length / 3))
  const tierCount = Math.min(islandWaterfall.tiers.length, Math.max(1, Math.ceil(islandShown.length / cols)))
  const startTier = islandWaterfall.tiers.length - tierCount
  const usableWidth = island.width - 0.14
  const cellWidth = usableWidth / cols
  const relaidIsland = islandShown.map((slot, i): BookSlot => {
    const row = Math.floor(i / cols)
    const rowLen = Math.min(cols, islandShown.length - row * cols)
    const col = i % cols
    const tier = islandWaterfall.tiers[Math.min(islandWaterfall.tiers.length - 1, startTier + row)]
    const fitScale = Math.min(1, (cellWidth * 0.94) / Math.max(0.01, slot.width))
    const width = slot.width * fitScale
    const height = slot.height * fitScale
    const depth = slot.depth * fitScale
    const x = (col - (rowLen - 1) / 2) * cellWidth
    const zJitter = ((i % 2 ? 1 : -1) * 0.014)
    const y = tier.y + (depth / 2) * Math.cos(islandWaterfall.tiltX) + 0.02
    return {
      ...slot,
      width,
      height,
      depth,
      rotationY: slot.rotationY * 0.28,
      tiltX: -Math.PI / 2 + islandWaterfall.tiltX,
      position: [island.x + x, y, island.z + tier.zOffset + zJitter],
    }
  })

  // 未刮削漫画（scraped === false）严格归入右侧无标签书架；其余进入左侧带分区标签书架。
  const leftWall = wallAll.filter(slot => slot.book.scraped !== false)
  const rightWall = wallAll.filter(slot => slot.book.scraped === false)
  const leftBayLabels = computeLeftBayLabels(leftWall)

  const wallById = new Map<string, WallPlacement>()
  const companions: CompanionSpine[] = []

  const placeSeriesInBay = (side: -1 | 1, bay: number, list: BookSlot[], perSeriesCap: number) => {
    if (!list.length) return
    const { start, span, base, pitch } = wallShelf
    const innerSpan = span - 0.14
    const spineThickness = 0.044
    const spineGap = 0.005
    const spineStep = spineThickness + spineGap
    const rowOrder = [3, 4, 2, 1, 0]
    let rowIdx = 0
    let usedInRow = 0

    for (const slot of list) {
      if (rowIdx >= rowOrder.length) break
      const faceWidth = Math.min(0.32, Math.max(0.24, slot.width * 0.88))
      const faceHeight = Math.min(0.45, Math.max(0.36, slot.height * 0.84))
      const totalVols = seriesVolumeCount(slot.book)
      const desiredCompanions = Math.min(perSeriesCap, Math.max(0, totalVols - 1))
      const groupNeed = faceWidth + (desiredCompanions > 0 ? 0.032 + desiredCompanions * spineStep : 0)

      if (usedInRow > 0 && usedInRow + groupNeed > innerSpan) {
        rowIdx++
        usedInRow = 0
        if (rowIdx >= rowOrder.length) break
      }

      const row = rowOrder[rowIdx]
      const bayLeft = start + bay * span + 0.07
      const zStart = bayLeft + usedInRow
      const remaining = Math.max(0, innerSpan - usedInRow - faceWidth - 0.03)
      const fitCount = Math.min(desiredCompanions, Math.floor(remaining / spineStep))
      const companionVolumes = Array.from({ length: fitCount }, (_, k) => k + 2)
      const style: 'face' | 'spine' = row >= 2 || usedInRow === 0 ? 'face' : fitCount > 0 ? 'face' : 'spine'
      const faceCenterZ = zStart + faceWidth / 2
      const spineStartZ = zStart + faceWidth + 0.032 + spineThickness / 2
      const spineHeight = faceHeight * 0.94
      const spineDepth = Math.min(0.28, slot.width * 0.72)

      wallById.set(slot.book.id, {
        side,
        bay,
        row,
        z: faceCenterZ,
        style,
        companionVolumes,
        spineStep,
        spineStartZ,
        spineHeight,
        spineThickness,
        spineDepth,
      })

      const x = side * (store.width / 2 - 0.05 - spineDepth / 2)
      const y = base + row * pitch + spineHeight / 2 + 0.008
      companionVolumes.forEach((volume, k) => {
        companions.push({
          slot,
          volume,
          side,
          position: [x, y, spineStartZ + k * spineStep],
          thickness: spineThickness,
          height: spineHeight,
          depth: spineDepth,
        })
      })

      usedInRow += faceWidth + (fitCount > 0 ? 0.032 + fitCount * spineStep : 0) + 0.055
    }
  }

  // 左侧书架：按 4 个固定分类关键词（真实标签优先，其次标题/简介）归入对应格，无匹配者均衡放入最少的一格。
  const leftBuckets: [BookSlot[], BookSlot[], BookSlot[], BookSlot[]] = [[], [], [], []]
  for (const slot of leftWall) {
    let matched = classifyLeftBay(slot.book)
    if (matched < 0) {
      let minIdx = 0
      for (let i = 1; i < 4; i++) {
        if (leftBuckets[i].length < leftBuckets[minIdx].length) minIdx = i
      }
      matched = minIdx
    }
    leftBuckets[matched].push(slot)
  }
  const leftCap = leftWall.length <= 4 ? 14 : leftWall.length <= 8 ? 9 : leftWall.length <= 14 ? 6 : 4
  leftBuckets.forEach((bucket, bay) => placeSeriesInBay(-1, bay, bucket, leftCap))

  // 右侧书架：仅放未刮削漫画，不按标签分组，直接从第 0 格向后紧凑排布。
  if (rightWall.length) {
    const rightCap = rightWall.length <= 4 ? 12 : rightWall.length <= 8 ? 8 : 5
    const rightBuckets: [BookSlot[], BookSlot[], BookSlot[], BookSlot[]] = [[], [], [], []]
    rightWall.forEach((slot, i) => {
      rightBuckets[i % 4].push(slot)
    })
    rightBuckets.forEach((bucket, bay) => placeSeriesInBay(1, bay, bucket, rightCap))
  }

  const tableSlots = [...featured, ...relaidIsland]
  const displayById = new Map<string, BookSlot>(tableSlots.map(slot => [slot.book.id, slot]))
  return { featured, island: relaidIsland, tableSlots, displayById, wallById, companions, leftBayLabels }
}
