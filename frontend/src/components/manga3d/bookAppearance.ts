import { isUnreadBook } from './coverArt'
import type { BookBinding, ShelfBookData } from './types'

function unitRand(seed: number) {
  const a = (seed + 0x6d2b79f5) | 0
  let t = Math.imul(a ^ (a >>> 15), 1 | a)
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}

export const paperColors = {
  aged: 0xf0ddb8,
  fresh: 0xfffaf0,
  ivory: 0xf7efe0,
} as const

/** 近景实体书签与展厅套印书签共用的朱红色。 */
export const bookmarkColor = 0xa83b35

export type PaperBulk = 'thin' | 'standard' | 'thick' | 'heavy'
export type ForeEdgeStyle = 'none' | 'tinted' | 'striped' | 'patterned'
type ReadingState = 'unread' | 'reading' | 'finished'

export const BINDING_LABELS: Record<BookBinding, string> = {
  paperback: '普通平装',
  bunko: '文库本',
  large: '大开本',
  kanzenban: '完全版',
  hardcover: '精装收藏版',
  doujin: '同人志薄册',
  artbook: '全彩画集',
  boxset: '多卷套装',
  limited: '限定盒装版',
}

export const PAPER_BULK_LABELS: Record<PaperBulk, string> = {
  thin: '轻薄纸',
  standard: '常规纸',
  thick: '厚实纸',
  heavy: '重磅纸',
}

export const FORE_EDGE_PALETTES = [
  { main: '#9b3630', accent: '#e7c67e' },
  { main: '#254463', accent: '#d8e3ed' },
  { main: '#2d5c4e', accent: '#ebd396' },
  { main: '#5b3f66', accent: '#e9c8db' },
  { main: '#b98a35', accent: '#fff4d4' },
] as const

function readingState(book: ShelfBookData): ReadingState {
  return isUnreadBook(book) ? 'unread' : (book.progress ?? 0) >= 1 ? 'finished' : 'reading'
}

function hashId(id: string) {
  let seed = 2166136261
  for (let i = 0; i < id.length; i++) seed = Math.imul(seed ^ id.charCodeAt(i), 16777619)
  return seed >>> 0
}

function parsePageHint(book: ShelfBookData) {
  const m = book.volumeLabel?.match(/(\d+)\s*页/)
  return m ? Number(m[1]) : undefined
}

function parseVolumeHint(book: ShelfBookData) {
  const m = book.volumeLabel?.match(/(\d+)\s*卷/)
  return m ? Number(m[1]) : undefined
}

function inferBinding(book: ShelfBookData, seed: number): BookBinding {
  if (book.binding) return book.binding
  const text = `${book.title} ${book.subtitle ?? ''} ${book.publisher ?? ''}`.toLowerCase()
  if (/画集|设定集|原画|artbook|illustration|イラスト/.test(text)) return 'artbook'
  if (/完全版|爱藏版|愛蔵版|kanzenban/.test(text)) return 'kanzenban'
  if (/精装|精裝|典藏|收藏版|hardcover|collector/.test(text)) return 'hardcover'
  if (/限定|特装|特裝|限定版|slipcase|box\s*ed/.test(text)) return 'limited'
  if (/套装|套裝|全集|合集|box\s*set/.test(text)) return 'boxset'
  if (/文库|文庫|bunko/.test(text)) return 'bunko'
  if (/大开本|ワイド|wide|a5/.test(text)) return 'large'
  if (book.source === 'doujin') {
    const pages = parsePageHint(book)
    if (!pages || pages <= 120) return 'doujin'
    return unitRand(seed + 13) < 0.3 ? 'artbook' : 'large'
  }
  const vols = parseVolumeHint(book)
  if (vols && vols >= 12 && unitRand(seed + 29) < 0.28) return 'boxset'
  const r = unitRand(seed + 17)
  if (r < 0.38) return 'paperback'
  if (r < 0.52) return 'bunko'
  if (r < 0.66) return 'large'
  if (r < 0.76) return 'kanzenban'
  if (r < 0.83) return 'hardcover'
  if (r < 0.89) return 'artbook'
  if (r < 0.945) return 'boxset'
  return 'limited'
}

const BINDING_DIMS: Record<
  BookBinding,
  {
    height: number
    ratio: number
    spread: number
    minDepth: number
    depthRange: number
    overhang: number
    hasHeadband: boolean
    hasSlipcase: boolean
    hasDustJacket: boolean
    bundleCount: number
  }
> = {
  paperback: {
    height: 2.22,
    ratio: 0.636,
    spread: 0.012,
    minDepth: 0.175,
    depthRange: 0.068,
    overhang: 0,
    hasHeadband: false,
    hasSlipcase: false,
    hasDustJacket: true,
    bundleCount: 1,
  },
  bunko: {
    height: 1.94,
    ratio: 0.708,
    spread: 0.01,
    minDepth: 0.215,
    depthRange: 0.08,
    overhang: 0,
    hasHeadband: false,
    hasSlipcase: false,
    hasDustJacket: true,
    bundleCount: 1,
  },
  large: {
    height: 2.48,
    ratio: 0.705,
    spread: 0.014,
    minDepth: 0.225,
    depthRange: 0.075,
    overhang: 0,
    hasHeadband: false,
    hasSlipcase: false,
    hasDustJacket: true,
    bundleCount: 1,
  },
  kanzenban: {
    height: 2.58,
    ratio: 0.708,
    spread: 0.01,
    minDepth: 0.285,
    depthRange: 0.082,
    overhang: 0,
    hasHeadband: false,
    hasSlipcase: false,
    hasDustJacket: true,
    bundleCount: 1,
  },
  hardcover: {
    height: 2.64,
    ratio: 0.715,
    spread: 0.012,
    minDepth: 0.27,
    depthRange: 0.085,
    overhang: 0.042,
    hasHeadband: true,
    hasSlipcase: false,
    hasDustJacket: false,
    bundleCount: 1,
  },
  doujin: {
    height: 2.42,
    ratio: 0.712,
    spread: 0.012,
    minDepth: 0.058,
    depthRange: 0.038,
    overhang: 0,
    hasHeadband: false,
    hasSlipcase: false,
    hasDustJacket: false,
    bundleCount: 1,
  },
  artbook: {
    height: 2.72,
    ratio: 0.785,
    spread: 0.014,
    minDepth: 0.21,
    depthRange: 0.075,
    overhang: 0.02,
    hasHeadband: true,
    hasSlipcase: false,
    hasDustJacket: true,
    bundleCount: 1,
  },
  boxset: {
    height: 2.34,
    ratio: 0.642,
    spread: 0.01,
    minDepth: 0.44,
    depthRange: 0.14,
    overhang: 0.018,
    hasHeadband: false,
    hasSlipcase: false,
    hasDustJacket: false,
    bundleCount: 3,
  },
  limited: {
    height: 2.58,
    ratio: 0.712,
    spread: 0.01,
    minDepth: 0.34,
    depthRange: 0.095,
    overhang: 0.028,
    hasHeadband: true,
    hasSlipcase: true,
    hasDustJacket: true,
    bundleCount: 1,
  },
}

/** 在书衣最终像素坐标绘制燕尾书签或读毕印章，不新增透明网格。 */
export function printReadingMark(canvas: HTMLCanvasElement, book: ShelfBookData | ReadingState, spine = false) {
  const state = typeof book === 'string' ? book : readingState(book)
  if (state === 'unread') return
  const ctx = canvas.getContext('2d')!
  const { width, height } = canvas
  const size = Math.min(width * 0.58, height * 0.065)
  ctx.save()
  ctx.resetTransform()
  ctx.translate(spine ? width / 2 : width * 0.86, 0)
  ctx.scale(size, size)
  ctx.shadowColor = '#24140e63'
  ctx.shadowBlur = size * 0.1
  ctx.shadowOffsetY = size * 0.05
  if (state === 'reading') {
    ctx.fillStyle = `#${bookmarkColor.toString(16)}`
    ctx.beginPath()
    ctx.moveTo(-0.39, 0)
    ctx.lineTo(0.39, 0)
    ctx.lineTo(0.39, 1.65)
    ctx.lineTo(0, 1.32)
    ctx.lineTo(-0.39, 1.65)
    ctx.closePath()
    ctx.fill()
    ctx.fillStyle = '#f7db97'
    ctx.fillRect(-0.39, 0.9, 0.78, 0.07)
  } else {
    ctx.translate(0, 0.9)
    ctx.fillStyle = '#2d6256'
    ctx.beginPath()
    ctx.arc(0, 0, 0.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.lineWidth = 0.05
    ctx.strokeStyle = '#f8e4b9'
    ctx.stroke()
    ctx.beginPath()
    ctx.moveTo(-0.26, -0.02)
    ctx.lineTo(-0.07, 0.17)
    ctx.lineTo(0.28, -0.2)
    ctx.lineWidth = 0.11
    ctx.stroke()
  }
  ctx.restore()
}

/** 近景为标准单位；书店仅做等比缩放。同一本书的装帧、纸张与印刷工艺不随位置变化。 */
export function bookAppearance(book: ShelfBookData) {
  const seed = hashId(book.id)
  const binding = inferBinding(book, seed)
  const dims = BINDING_DIMS[binding]
  const h = dims.height + unitRand(seed + 23) * (binding === 'bunko' ? 0.04 : 0.06)
  const flag = Math.imul(seed ^ (seed >>> 16), 0x45d9f3b) >>> 0
  const state = readingState(book)
  const pageHint = parsePageHint(book)

  // 根据页数线索与装帧决定纸张厚重感
  const depthBias = pageHint ? Math.min(1, pageHint / 280) : unitRand(seed + 37)
  const d = dims.minDepth + depthBias * dims.depthRange
  const paperBulk: PaperBulk =
    binding === 'doujin'
      ? 'thin'
      : binding === 'artbook' || binding === 'kanzenban' || binding === 'hardcover' || binding === 'limited'
        ? 'heavy'
        : d > 0.255 || binding === 'bunko' || binding === 'boxset'
          ? 'thick'
          : 'standard'

  const wrapped = binding !== 'doujin' && ((flag & 255) < 108 || binding === 'limited')
  const aged =
    binding === 'artbook' || binding === 'limited'
      ? false
      : binding === 'bunko'
        ? ((flag >>> 16) & 1) === 0
        : ((flag >>> 16) & 3) === 0

  // 书口印刷：完全版、精装、限定版高概率配彩边/斜纹/几何书口，部分平装偶见喷边
  let foreEdgePrint: ForeEdgeStyle = 'none'
  const edgeRoll = unitRand(seed + 61)
  if (binding === 'limited' || binding === 'hardcover') {
    foreEdgePrint = edgeRoll < 0.45 ? 'patterned' : edgeRoll < 0.78 ? 'striped' : 'tinted'
  } else if (binding === 'kanzenban') {
    foreEdgePrint = edgeRoll < 0.42 ? 'striped' : edgeRoll < 0.75 ? 'tinted' : 'none'
  } else if (binding === 'artbook' && edgeRoll < 0.35) {
    foreEdgePrint = 'tinted'
  } else if (binding === 'paperback' && edgeRoll < 0.14) {
    foreEdgePrint = 'tinted'
  }
  const foreEdgePalette = FORE_EDGE_PALETTES[seed % FORE_EDGE_PALETTES.length]

  const foilTitle =
    binding === 'hardcover' ||
    binding === 'kanzenban' ||
    binding === 'limited' ||
    (binding === 'artbook' && unitRand(seed + 79) < 0.65)
  const spotUv =
    binding === 'artbook' ||
    binding === 'limited' ||
    binding === 'kanzenban' ||
    (binding === 'large' && unitRand(seed + 83) < 0.55)
  const holoFoil = binding === 'limited'
  const spineCrease = !binding.match(/hardcover|limited|boxset/) && (state !== 'unread' || aged) && !wrapped
  const shrinkSeam = wrapped
  const jacketFlapCorner = dims.hasDustJacket
  const bundleCount = binding === 'boxset' ? 3 + (seed % 2) : 1

  const paperColor =
    binding === 'artbook' ? paperColors.fresh : aged ? paperColors.aged : binding === 'kanzenban' ? paperColors.ivory : paperColors.fresh

  return {
    binding,
    bindingLabel: BINDING_LABELS[binding],
    h,
    w: h * (dims.ratio + (unitRand(seed + 11) - 0.5) * dims.spread),
    d,
    zJitter: (unitRand(seed + 53) - 0.5) * 0.12,
    leanZ: (unitRand(seed + 71) - 0.5) * 0.018,
    overhang: dims.overhang,
    hasHeadband: dims.hasHeadband,
    hasSlipcase: dims.hasSlipcase,
    hasDustJacket: dims.hasDustJacket,
    bundleCount,
    paperBulk,
    paperBulkLabel: PAPER_BULK_LABELS[paperBulk],
    wrapped,
    shrinkSeam,
    highlight: 0.24 + ((flag >>> 8) & 255) / 500,
    aged,
    paperColor,
    roughness: holoFoil ? 0.26 : wrapped ? 0.34 : binding === 'artbook' ? 0.42 : binding === 'hardcover' ? 0.78 : binding === 'doujin' ? 0.82 : 0.68,
    foreEdgePrint,
    foreEdgePalette,
    spineCrease,
    spotUv,
    jacketFlapCorner,
    foilTitle,
    holoFoil,
    hasObi: state === 'unread' && binding !== 'doujin' && !dims.hasSlipcase,
    readingState: state,
    bookmark: state === 'reading' ? (book.progress ?? null) : null,
    finished: state === 'finished',
    featuredBand: Boolean(flag & 0x40000),
  }
}

export type BookAppearance = ReturnType<typeof bookAppearance>

/** 提取用于在预览卡展示的精炼装帧与工艺标签（不编造缺失元数据）。 */
export function appearanceTags(app: BookAppearance): string[] {
  const tags = [app.bindingLabel, app.paperBulkLabel]
  if (app.aged) tags.push('微黄纸边')
  if (app.foreEdgePrint !== 'none') tags.push('书口印刷')
  if (app.spineCrease) tags.push('书脊折痕')
  if (app.spotUv) tags.push('局部 UV')
  if (app.shrinkSeam) tags.push('塑封接缝')
  if (app.jacketFlapCorner) tags.push('护封折角')
  if (app.foilTitle) tags.push('烫金书名')
  if (app.holoFoil) tags.push('镭射限定')
  return tags
}
