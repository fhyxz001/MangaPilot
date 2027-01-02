import type { ShelfBookData } from './types'

const FRONT_W = 600
const FRONT_H = 860
const SPINE_W = 144
const SPINE_H = 1024
const BACK_W = 600
const BACK_H = 860

// 书脊五段式排版区域（归一化高度百分比 -> 像素坐标，参考真实日漫单行本背表紙）
const SPINE_THUMB_TOP = Math.round(SPINE_H * 0.485)
const SPINE_THUMB_BOTTOM = Math.round(SPINE_H * 0.775)
const SPINE_THUMB_H = SPINE_THUMB_BOTTOM - SPINE_THUMB_TOP

// 经典漫画单行本卷号徽章色盘：每卷配一色，白底方脊成排陈列时极具漫画专柜韵律
const BADGE_PALETTE = [
  '#e0a21e',
  '#c93832',
  '#6a3d8a',
  '#225ca8',
  '#1f845a',
  '#56992e',
  '#d14d72',
  '#354b8c',
  '#2576a8',
  '#c76322',
]

const SPINE_PAPER = '#faf9f5'
const SPINE_INK = '#1c1917'
const SPINE_PUBLISHER_RED = '#c8322b'
const SPINE_SANS = '"PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "Microsoft YaHei", sans-serif'
const BOOK_FONT = '"Songti SC", "Noto Serif SC", "SimSun", serif'
const PAPER = '#f4e9cf'

/** 日本漫画书店经典腰封（帯 / おび）配色表，低饱和耐看且兼具新书辨识度。 */
export interface ObiPalette {
  bg: string
  fg: string
  accent: string
  muted: string
}

const OBI_PALETTES: ObiPalette[] = [
  { bg: '#b93a32', fg: '#faf6ee', accent: '#f3d48c', muted: 'rgba(250,246,238,0.78)' },
  { bg: '#f4efe4', fg: '#221d19', accent: '#b93a32', muted: 'rgba(34,29,25,0.68)' },
  { bg: '#252321', fg: '#f2eadc', accent: '#e3be76', muted: 'rgba(242,234,220,0.72)' },
  { bg: '#244973', fg: '#f6f1e6', accent: '#ebd08a', muted: 'rgba(246,241,230,0.76)' },
  { bg: '#d9a42a', fg: '#231d17', accent: '#a82c26', muted: 'rgba(35,29,23,0.74)' },
  { bg: '#2c6b53', fg: '#f5f0e6', accent: '#f0d693', muted: 'rgba(245,240,230,0.76)' },
]

/** 判断书籍是否属于尚未阅读的新书（进度为空或 0 时套用腰封）。 */
export function isUnreadBook(book: ShelfBookData): boolean {
  return !(book.progress && book.progress > 0)
}

/** 根据作品 ID 稳定选择一条低饱和书店风格腰封配色。 */
export function getObiPalette(book: ShelfBookData): ObiPalette {
  return OBI_PALETTES[hashString(book.id) % OBI_PALETTES.length]
}

function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function hashString(str: string): number {
  let h = 2166136261
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}

function isLatinText(text: string): boolean {
  return /^[\x20-\x7E\u00C0-\u024F]+$/.test(text.trim())
}

function createCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')!
  return [canvas, ctx]
}

function drawPaperGrain(ctx: CanvasRenderingContext2D, w: number, h: number, seed: number, alpha = 0.045) {
  const rand = mulberry32(seed)
  ctx.save()
  for (let i = 0; i < 2400; i += 1) {
    const x = rand() * w
    const y = rand() * h
    const bright = rand() > 0.5
    ctx.fillStyle = bright ? `rgba(255,255,255,${alpha})` : `rgba(0,0,0,${alpha * 1.15})`
    ctx.fillRect(x, y, rand() * 2 + 0.6, rand() * 2 + 0.6)
  }
  ctx.restore()
}

/** 根据书目序号和 ID 稳定挑选漫画卷号徽章色彩。 */
export function getSpineBadgeColor(book: ShelfBookData): string {
  const num = Number.parseInt(book.volumeNumber, 10)
  const idx = Number.isFinite(num) && num > 0 ? num - 1 : hashString(book.id)
  return BADGE_PALETTE[idx % BADGE_PALETTE.length]
}

/** 提取适合放进底部红标方块的简洁出版社印记（1~2 字符）。 */
export function getPublisherMonogram(publisher: string): string {
  const clean = publisher.trim()
  if (!clean || /mangapilot|library|本地|同人|115/i.test(clean)) return 'MP'
  const cjk = clean.replace(/出版社|出版|文化|发行|书店|社/g, '').trim()
  if (/^[\u4e00-\u9fff]/.test(cjk)) return [...cjk][0]
  return clean.slice(0, 2).toUpperCase()
}

/** 典藏书衣的套色插画。各版共用纸张和版式，按书名选景，不给馆藏原图调色。 */
function drawPrint(ctx: CanvasRenderingContext2D, book: ShelfBookData) {
  const rand = mulberry32(hashString(book.id))
  const { artKind: kind, accent, bgPrimary, bgSecondary } = book
  const ink = kind === 'train' || kind === 'katana' ? '#432e2b' : '#20333a'
  const sky = ctx.createLinearGradient(0, 0, 0, 610)
  sky.addColorStop(0, bgPrimary)
  sky.addColorStop(1, bgSecondary)
  ctx.fillStyle = sky
  ctx.fillRect(0, 0, FRONT_W, FRONT_H)

  function disc(x: number, y: number, r: number, color: string) {
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
  }
  function path(d: string, color: string, width = 0) {
    if (width) {
      ctx.strokeStyle = color
      ctx.lineWidth = width
      ctx.stroke(new Path2D(d))
    } else {
      ctx.fillStyle = color
      ctx.fill(new Path2D(d))
    }
  }
  function birds(x: number, y: number) {
    for (let i = 0; i < 7; i++) {
      const dx = x + rand() * 170
      const dy = y + rand() * 66
      path(`M${dx} ${dy} q5 -1 9 4 q3 -6 11 -8`, ink, 1.9)
    }
  }
  function hills(y: number, color: string, trees = false) {
    const phase = rand() * 6.28
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.moveTo(0, FRONT_H)
    for (let x = 0; x <= 602; x += 2) {
      const ridge = y + Math.sin(x * 0.011 + phase) * 47 + Math.cos(x * 0.033 + phase) * 12 + rand() * 6
      ctx.lineTo(x, ridge)
      if (trees && rand() < 0.4) {
        const size = 18 + rand() ** 2 * 74
        ctx.lineTo(x - size * 0.17, ridge)
        for (let i = 0; i < 19; i++) {
          const t = i / 19
          ctx.lineTo(x - (1 - t) * size * (i % 2 ? 0.06 : 0.18), ridge - t * size)
        }
        ctx.lineTo(x, ridge - size)
        for (let i = 18; i >= 0; i--) {
          const t = i / 19
          ctx.lineTo(x + (1 - t) * size * (i % 2 ? 0.05 : 0.16), ridge - t * size)
        }
      }
    }
    ctx.lineTo(600, FRONT_H)
    ctx.fill()
  }
  function ripples(y: number) {
    for (let i = 0; i < 380; i++) {
      ctx.fillStyle = rand() < 0.55 ? '#fff3d744' : '#16282c44'
      ctx.fillRect(rand() * 600, y + rand() * (820 - y), 1 + rand() ** 2 * 70, rand() * 2 + 0.5)
    }
  }

  switch (kind) {
    case 'eclipse':
    case 'astrolabe': {
      for (let i = 0; i < 360; i++) disc(rand() * 600, rand() * 590, rand() ** 3 * 2.2 + 0.35, PAPER)
      const isMoon = kind === 'eclipse'
      ctx.save()
      ctx.translate(307, 407)
      ctx.rotate(-0.32)
      ctx.strokeStyle = accent
      for (const r of isMoon ? [139, 156, 204] : [76, 108, 149, 161, 172]) {
        ctx.beginPath()
        ctx.arc(0, 0, r, 0, Math.PI * 2)
        ctx.lineWidth = r === 156 || r === 149 ? 2.6 : 1.2
        ctx.stroke()
      }
      for (let i = 0; i < 120; i++) {
        ctx.rotate(Math.PI / 60)
        ctx.fillStyle = accent
        ctx.fillRect(0, 160, i % 5 ? 1.1 : 2.2, i % 5 ? 4 : 12)
      }
      if (isMoon) {
        disc(0, 0, 113, accent)
        disc(-13, -10, 106, '#1a2a34')
        disc(85, 77, 5, PAPER)
      } else {
        path('M0 -136 L19 -20 L113 0 L19 20 L0 136 L-19 20 L-113 0 L-19 -20 Z', accent)
        disc(0, 0, 28, ink)
        disc(0, 0, 19, PAPER)
      }
      ctx.beginPath()
      ctx.ellipse(0, 0, 275, 34, 0, 0, Math.PI)
      ctx.lineWidth = 3
      ctx.stroke()
      disc(-248, 15, 7, PAPER)
      ctx.restore()
      hills(590, '#a19883')
      hills(622, '#5a6c70')
      hills(667, '#344956')
      hills(733, '#162b36', true)
      break
    }
    case 'bamboo': {
      disc(260, 407, 204, '#d9cdb3')
      for (const [x, tilt, size, alpha] of [
        [306, -0.22, 11, 0.32],
        [213, 0.18, 15, 0.55],
        [65, 0.29, 24, 0.95],
        [333, -0.16, 17, 0.86],
      ]) {
        ctx.save()
        ctx.translate(x, 860)
        ctx.rotate(tilt)
        ctx.globalAlpha = alpha
        for (let j = 0; j < 7; j++) {
          ctx.translate(0, -148)
          path(`M0 0 Q${size / 4} 65 0 144 H${size} Q${size * 0.82} 58 ${size} 0 Z`, ink)
          path(`M-4 4 Q${size / 2} -2 ${size + 4} 2`, ink, 5)
          if (rand() > 0.65) continue
          ctx.save()
          if (j % 2) ctx.scale(-1, 1)
          path('M4 0 Q54 -72 158 -92', ink, 3)
          for (let i = 0; i < 10; i++) {
            ctx.save()
            const x = 52 + i * 10
            ctx.translate(x, -x * 0.95 + x * x * 0.0023)
            ctx.rotate((i % 2 ? 0.6 : -1.3) + rand() * 0.5)
            path(`M0 0 Q25 -14 ${45 + rand() * 58} 4 Q31 8 0 0`, ink)
            ctx.restore()
          }
          ctx.restore()
        }
        ctx.restore()
      }
      hills(772, '#39443d')
      break
    }
    case 'torii': {
      disc(239, 375, 165, accent)
      hills(520, '#b79876')
      hills(583, '#847356', true)
      hills(648, '#494d3f', true)
      ctx.fillStyle = '#a29476'
      ctx.fillRect(0, 643, 600, 217)
      path(
        'M146 412 L166 412 L153 685 L125 685 Z M328 412 L348 412 L368 685 L339 685 Z M97 473 H395 V489 H97 Z M237 409 H255 V482 H237 Z',
        '#75382b',
      )
      path(
        'M55 373 Q246 419 438 373 L421 407 Q247 437 71 407 Z M87 412 Q250 435 405 412 L400 426 Q246 449 92 426Z',
        '#332f2b',
      )
      path('M130 684 L156 684 L144 817 Z M338 684 L364 684 L350 816Z', '#6b4835')
      ripples(644)
      birds(61, 220)
      hills(814, '#3b3732')
      break
    }
    case 'train':
    case 'forest': {
      const forest = kind === 'forest'
      disc(188, 360, 108, PAPER)
      birds(237, 306)
      hills(462, forest ? '#909b7a' : '#d0986f')
      hills(528, forest ? '#687e6b' : '#b7744e', forest)
      hills(598, forest ? '#415f53' : '#885040', true)
      if (!forest) {
        path('M0 608 H600 V631 H0Z M98 622 H118 V815 H98Z M421 622 H441 V815 H421Z', ink)
        for (let i = 0; i < 4; i++) {
          const x = 28 + i * 149
          ctx.fillStyle = ink
          ctx.fillRect(x, 558, 145, 47)
          ctx.fillStyle = '#b35136'
          ctx.fillRect(x, 586, 145, 8)
          for (let j = 0; j < 7; j++) {
            ctx.fillStyle = rand() > 0.25 ? PAPER : '#a99878'
            ctx.fillRect(x + 8 + j * 19, 565, 13, 15)
          }
        }
        path('M70 460 V614 M444 460 V614 M46 473 H94 M420 473 H468', ink, 6)
        path('M-100 496 Q40 489 70 471 Q252 545 444 471 Q562 506 650 501', ink, 2)
      }
      hills(733, forest ? '#233e39' : ink, true)
      break
    }
    case 'wave': {
      disc(346, 358, 105, accent)
      birds(68, 291)
      for (let i = 0; i < 6; i++) {
        ctx.save()
        ctx.translate(0, 469 + i * 56)
        if (i % 2) {
          ctx.translate(600, 0)
          ctx.scale(-1, 1)
        }
        const wave = 'M-20 10 C110 42 215 112 330 8 S486 -132 537 -87 C454 -104 437 18 642 -21 L642 400 H-20 Z'
        path(wave, ['#9bb6b5', '#7599a2', '#527d8f', '#365f76', '#2b4d62', ink][i])
        path(wave, PAPER, 4)
        for (let j = 0; j < 6; j++) {
          ctx.translate(0, 5 + rand() * 7)
          path('M-8 14 C110 46 214 118 332 10 Q428 -76 466 -76', '#e0eedc88', 1.6)
        }
        ctx.restore()
      }
      break
    }
    case 'cyber':
    case 'mecha': {
      disc(303, 364, 131, accent)
      for (const [layer, color] of ['#69777a', '#465b63', '#213943'].entries()) {
        for (let x = -4; x < 600; x += 37) {
          const y = Math.round(337 + layer * 130 + rand() * 190)
          ctx.fillStyle = color
          ctx.fillRect(x, y, 40, 860 - y)
          ctx.fillRect(x + 14, y - 42, 3, 48)
          ctx.fillRect(x + 7, y - 10, 25, 12)
          ctx.fillStyle = '#eacca0'
          for (let n = 0; n < 40; n++)
            if (rand() < 0.38) ctx.fillRect(x + 6 + 7 * (n % 4), y + 9 + Math.floor(n / 4) * 13, 4, 6)
        }
      }
      if (kind === 'mecha') {
        path('M103 283 L256 361 L302 298 L346 361 L497 283 L449 501 L299 612 L151 501 Z', ink)
        path('M126 310 L302 390 L478 310 L352 419 H248Z M302 425 L330 524 L302 553 L274 524 Z', PAPER)
        path('M183 412 L280 434 L263 464 Z M421 412 L323 434 L341 464Z', accent)
      } else {
        for (let i = 0; i < 180; i++) path(`M${rand() * 680} ${220 + rand() * 640} l-19 62`, '#e3f0eb57', 1.5)
      }
      break
    }
    case 'sakura': {
      disc(246, 410, 178, PAPER)
      path('M-8 830 Q137 396 432 238 Q173 437 36 860 M107 601 Q183 523 523 483 Q245 480 107 578', ink)
      for (let i = 0; i < 350; i++) {
        const x = rand() * 450
        const y = (rand() < 0.65 ? 603 - x * 0.84 : 603 - x * 0.28) + (rand() - 0.5) * 174
        ctx.save()
        ctx.translate(x, y)
        const r = 3 + rand() * 10
        for (let k = 0; k < 5; k++) {
          ctx.rotate(Math.PI * 0.4)
          disc(r, 0, r * 0.74, rand() < 0.6 ? '#d8958a' : '#e6b9a2')
        }
        disc(0, 0, r * 0.35, accent)
        ctx.restore()
      }
      hills(789, '#5d4443')
      break
    }
    case 'katana':
    case 'origami':
    case 'crystal': {
      disc(306, 434, 180, kind === 'katana' ? '#d7ad7d' : '#fbf2dc66')
      if (kind === 'katana') {
        path('M58 723 Q414 351 540 222 Q445 372 82 738 Z', PAPER)
        path('M0 806 L146 612 M103 595 L172 648', ink, 19)
      } else if (kind === 'origami') {
        path('M69 527 L231 419 L155 302 L325 409 L510 281 L384 483 L316 589 L260 484Z', accent)
        path('M69 527 L231 419 L267 459 L155 302 L338 439 L510 281 L316 574 L325 468Z', PAPER)
        path('M325 468 L265 459 L510 281Z', '#7b6e62')
      } else {
        path('M300 201 L442 374 L396 545 L302 653 L164 486 L163 348Z', '#675d80')
        path('M300 201 L442 374 L325 421 L302 653 L250 376 Z', '#b8a5bb')
        path('M300 201 L325 421 L250 376 Z M396 545 L325 421 L442 374Z', PAPER)
      }
      hills(708, '#74666c')
      hills(782, ink)
      break
    }
  }
}

/** 护封开封压痕线（スジ入れ）：日本单行本平装护封距书脊约 4% 处的细微折影。 */
function drawHinge(ctx: CanvasRenderingContext2D) {
  const shade = ctx.createLinearGradient(0, 0, 34, 0)
  shade.addColorStop(0, 'rgba(18,12,8,0.18)')
  shade.addColorStop(0.28, 'rgba(255,252,244,0.14)')
  shade.addColorStop(0.46, 'rgba(20,14,10,0.14)')
  shade.addColorStop(0.64, 'rgba(255,252,244,0.08)')
  shade.addColorStop(1, 'rgba(255,252,244,0)')
  ctx.fillStyle = shade
  ctx.fillRect(0, 0, 34, FRONT_H)
}

/** 书脊两侧极微弱的方脊折边阴影，保持白底清爽的同时与相邻书本自然分册。 */
function drawSpineEdges(ctx: CanvasRenderingContext2D) {
  const edge = ctx.createLinearGradient(0, 0, SPINE_W, 0)
  edge.addColorStop(0, 'rgba(20,14,10,0.14)')
  edge.addColorStop(0.08, 'rgba(20,14,10,0)')
  edge.addColorStop(0.92, 'rgba(20,14,10,0)')
  edge.addColorStop(1, 'rgba(20,14,10,0.16)')
  ctx.fillStyle = edge
  ctx.fillRect(0, 0, SPINE_W, SPINE_H)
}

/** 没有真实封面时印制书名页。卷号和作者印在纸上，评分留给详情界面。 */
export function generateFrontCoverCanvas(book: ShelfBookData, width = FRONT_W): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(width, Math.round((width * FRONT_H) / FRONT_W))
  ctx.scale(width / FRONT_W, canvas.height / FRONT_H)
  drawPrint(ctx, book)
  ctx.save()
  ctx.strokeStyle = book.secondaryAccent
  ctx.globalAlpha = 0.16
  ctx.lineWidth = 1.6
  ctx.strokeRect(24, 22, FRONT_W - 48, FRONT_H - 44)
  ctx.restore()
  const vertical = ['bamboo', 'torii', 'forest', 'sakura'].includes(book.artKind || '') && [...book.title].length <= 6
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  const ink = book.secondaryAccent
  if (vertical) {
    ctx.fillStyle = book.bgPrimary
    ctx.fillRect(429, 0, 120, 502)
    ctx.fillStyle = ink
    const step = Math.min(87, 368 / [...book.title].length)
    ctx.font = `bold ${step * 0.89}px ${BOOK_FONT}`
    ;[...book.title].forEach((char, i) => ctx.fillText(char, 489, 80 + i * step))
    ctx.fillStyle = book.accent
    ctx.fillRect(465, 430, 48, 48)
    ctx.fillStyle = PAPER
    ctx.font = `bold 31px ${BOOK_FONT}`
    ctx.fillText(book.volumeNumber, 489, 455, 44)
    ctx.fillStyle = ink
    ctx.textAlign = 'left'
    ctx.font = `bold 19px ${BOOK_FONT}`
    ctx.fillText(book.subtitle || book.publisher, 57, 46, 346)
  } else {
    ctx.fillStyle = ink
    ctx.font = `bold 84px ${BOOK_FONT}`
    ctx.fillText(book.title, 310, 107, 502)
    ctx.font = `24px ${BOOK_FONT}`
    ctx.fillText(book.subtitle || book.publisher, 310, 181, 339)
    ctx.fillRect(80, 179, 38, 2)
    ctx.fillRect(501, 179, 38, 2)
  }
  ctx.fillStyle = PAPER
  ctx.font = `bold 27px ${BOOK_FONT}`
  ctx.textAlign = 'left'
  ctx.fillText(book.author, 54, 783, 366)
  ctx.font = '16px Georgia, serif'
  ctx.fillText(book.publisher.toUpperCase(), 54, 819, 370)
  if (!vertical) {
    ctx.textAlign = 'right'
    ctx.font = '53px Georgia, serif'
    ctx.fillText(book.volumeNumber, 553, 799, 110)
  }
  // 缺图程序化单行本底部绘制极克制的腰封（帯）感饰线；真实封面绝不叠加。
  ctx.save()
  ctx.fillStyle = book.accent
  ctx.globalAlpha = 0.88
  ctx.fillRect(0, FRONT_H - 12, FRONT_W, 12)
  ctx.fillStyle = 'rgba(255,255,255,0.28)'
  ctx.fillRect(0, FRONT_H - 14, FRONT_W, 2)
  ctx.restore()
  drawPaperGrain(ctx, FRONT_W, FRONT_H, hashString(book.id), 0.085)
  drawHinge(ctx)
  return canvas
}

/** 在书脊中部满幅窗口中绘入插画或真实封面缩略图（cover 等比居中偏上裁切，取人物主体）。 */
function drawSpineThumbFallback(ctx: CanvasRenderingContext2D, book: ShelfBookData) {
  const [tmp, tmpCtx] = createCanvas(FRONT_W, FRONT_H)
  drawPrint(tmpCtx, book)
  ctx.save()
  ctx.beginPath()
  ctx.rect(0, SPINE_THUMB_TOP, SPINE_W, SPINE_THUMB_H)
  ctx.clip()
  // 从插画中心选取最饱满的一条竖幅裁切进书脊窗口
  const srcW = Math.round(FRONT_H * (SPINE_W / SPINE_THUMB_H) * 0.72)
  const srcX = Math.round((FRONT_W - srcW) / 2)
  ctx.drawImage(tmp, srcX, 110, srcW, FRONT_H - 220, 0, SPINE_THUMB_TOP, SPINE_W, SPINE_THUMB_H)
  ctx.restore()
}

function drawSpineThumbFrameLines(ctx: CanvasRenderingContext2D) {
  ctx.fillStyle = 'rgba(20,16,12,0.14)'
  ctx.fillRect(0, SPINE_THUMB_TOP, SPINE_W, 2)
  ctx.fillRect(0, SPINE_THUMB_BOTTOM - 2, SPINE_W, 2)
}

/** 真实封面图加载完成后，仅重绘书脊中部的封面缩略图窗口，保留原图色彩不做滤镜。 */
export function drawRealImageOnSpine(canvas: HTMLCanvasElement, img: HTMLImageElement) {
  const ctx = canvas.getContext('2d')
  if (!ctx || !img.naturalWidth || !img.naturalHeight) return
  const scaleX = canvas.width / SPINE_W
  const scaleY = canvas.height / SPINE_H
  const tw = SPINE_W
  const th = SPINE_THUMB_H
  const coverScale = Math.max(tw / img.naturalWidth, th / img.naturalHeight)
  const drawW = img.naturalWidth * coverScale
  const drawH = img.naturalHeight * coverScale
  const dx = (tw - drawW) / 2
  // 垂直锚点偏上（0.38），避开顶部空白标题，更好呈现漫画人物主体
  const dy = SPINE_THUMB_TOP + (th - drawH) * 0.38

  ctx.save()
  ctx.setTransform(scaleX, 0, 0, scaleY, 0, 0)
  ctx.beginPath()
  ctx.rect(0, SPINE_THUMB_TOP, tw, th)
  ctx.clip()
  ctx.fillStyle = SPINE_PAPER
  ctx.fillRect(0, SPINE_THUMB_TOP, tw, th)
  ctx.drawImage(img, dx, dy, drawW, drawH)
  ctx.restore()

  ctx.save()
  ctx.setTransform(scaleX, 0, 0, scaleY, 0, 0)
  drawSpineThumbFrameLines(ctx)
  drawSpineEdges(ctx)
  ctx.restore()
}

/** 参考真实日本漫画单行本白底五段式方脊：名称 → 序号徽章 → 封面缩略图 → 作者 → 出版社红标。 */
export function generateSpineCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(SPINE_W, SPINE_H)

  // 清爽微暖白护封纸底
  ctx.fillStyle = SPINE_PAPER
  ctx.fillRect(0, 0, SPINE_W, SPINE_H)

  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'

  // 1. 顶部：作品名称（主标题黑体竖排；若含短英文副标则紧接在下方顺时针 90° 排印）
  const titleText = book.title.trim()
  const latinSub = book.subtitle && isLatinText(book.subtitle) && book.subtitle.trim().length <= 18
  const titleBottom = latinSub ? 196 : 368
  if (isLatinText(titleText)) {
    ctx.save()
    ctx.translate(SPINE_W / 2, (28 + titleBottom) / 2)
    ctx.rotate(Math.PI / 2)
    ctx.fillStyle = SPINE_INK
    ctx.font = `900 44px ${SPINE_SANS}`
    ctx.fillText(titleText, 0, 0, titleBottom - 44)
    ctx.restore()
  } else {
    const chars = [...titleText].slice(0, latinSub ? 4 : 8)
    const availH = titleBottom - 36
    const step = Math.min(latinSub ? 42 : 52, availH / Math.max(chars.length, 1))
    const fontSize = Math.max(24, Math.min(48, step * 0.92))
    const startY = 36 + (availH - (chars.length - 1) * step) / 2
    ctx.fillStyle = SPINE_INK
    ctx.font = `900 ${fontSize}px ${SPINE_SANS}`
    chars.forEach((char, i) => ctx.fillText(char, SPINE_W / 2, startY + i * step))
  }

  if (latinSub) {
    ctx.save()
    ctx.translate(SPINE_W / 2, 286)
    ctx.rotate(Math.PI / 2)
    ctx.fillStyle = '#2b2420'
    ctx.font = `900 32px Impact, "Arial Black", ${SPINE_SANS}`
    ctx.fillText(book.subtitle!.trim().toUpperCase(), 0, 0, 166)
    ctx.restore()
  }

  // 2. 序号：彩色徽章（圆角盾徽 + 醒目数字）
  const badgeColor = getSpineBadgeColor(book)
  const badgeY = 428
  const badgeR = 35
  ctx.save()
  ctx.fillStyle = badgeColor
  ctx.beginPath()
  ctx.arc(SPINE_W / 2, badgeY - 4, badgeR, 0, Math.PI * 2)
  ctx.fill()
  // 底部两道漫画徽章小装饰角
  ctx.fillRect(SPINE_W / 2 - 22, badgeY + 18, 44, 18)
  ctx.fillStyle = SPINE_PAPER
  ctx.font = `900 36px ${SPINE_SANS}`
  ctx.fillText(String(Number.parseInt(book.volumeNumber, 10) || book.volumeNumber), SPINE_W / 2, badgeY - 1, 58)
  ctx.restore()

  // 3. 封面缩略图（满幅贴边竖长窗口，加载真图后会由 drawRealImageOnSpine 原位刷新）
  drawSpineThumbFallback(ctx, book)
  drawSpineThumbFrameLines(ctx)

  // 4. 作者名（竖排清爽小字 + 末尾菱形点 ◆）
  const authorText = [...book.author.split('/')[0].trim()].slice(0, 6)
  const authorAvail = 96
  const authorStep = Math.min(20, authorAvail / Math.max(authorText.length, 1))
  const authorStart = 804 + (authorAvail - (authorText.length - 1) * authorStep) / 2
  ctx.fillStyle = '#2a2522'
  ctx.font = `600 ${Math.max(15, Math.min(22, authorStep * 0.94))}px ${SPINE_SANS}`
  authorText.forEach((ch, i) => ctx.fillText(ch, SPINE_W / 2, authorStart + i * authorStep))
  // 菱形装饰点 ◆
  const diamondY = authorStart + (authorText.length - 1) * authorStep + 18
  if (diamondY < 914) {
    ctx.save()
    ctx.translate(SPINE_W / 2, diamondY)
    ctx.rotate(Math.PI / 4)
    ctx.fillStyle = SPINE_INK
    ctx.fillRect(-5, -5, 10, 10)
    ctx.restore()
  }

  // 5. 底部：出版社经典红底白标方框
  const boxX = 8
  const boxY = 924
  const boxW = SPINE_W - 16
  const boxH = 88
  ctx.fillStyle = SPINE_PUBLISHER_RED
  ctx.beginPath()
  ctx.roundRect(boxX, boxY, boxW, boxH, 6)
  ctx.fill()
  ctx.strokeStyle = '#ffffff'
  ctx.lineWidth = 4
  ctx.beginPath()
  ctx.arc(SPINE_W / 2, boxY + boxH / 2, 26, 0, Math.PI * 2)
  ctx.stroke()
  ctx.fillStyle = '#ffffff'
  const mono = getPublisherMonogram(book.publisher)
  ctx.font = `900 ${mono.length > 1 ? 23 : 30}px ${SPINE_SANS}`
  ctx.fillText(mono, SPINE_W / 2, boxY + boxH / 2 + 1, 46)

  drawPaperGrain(ctx, SPINE_W, SPINE_H, hashString(book.id) + 17, 0.018)
  drawSpineEdges(ctx)
  return canvas
}

/** 封底与书脊沿用同一纸色，底部补齐典藏条码框与出版社落款。 */
export function generateBackCoverCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(BACK_W, BACK_H)
  ctx.fillStyle = SPINE_PAPER
  ctx.fillRect(0, 0, BACK_W, BACK_H)
  // 极细内框线
  ctx.strokeStyle = 'rgba(40,34,28,0.14)'
  ctx.lineWidth = 2
  ctx.strokeRect(36, 36, BACK_W - 72, BACK_H - 72)
  ctx.fillStyle = SPINE_INK
  ctx.font = `bold 36px ${SPINE_SANS}`
  ctx.fillText(book.title, 66, 260, 465)
  ctx.fillStyle = '#75685d'
  ctx.font = `600 18px ${SPINE_SANS}`
  ctx.fillText([book.author, book.volumeLabel].filter(Boolean).join(' · '), 66, 298, 465)
  ctx.fillStyle = '#3b342f'
  ctx.font = `23px ${SPINE_SANS}`
  const summary = [...(book.summary || '翻开这一册，开始新的故事。')]
  for (let i = 0; i < 7 && i * 19 < summary.length; i++) {
    ctx.fillText(summary.slice(i * 19, (i + 1) * 19).join(''), 66, 355 + i * 38, 465)
  }
  ctx.fillStyle = SPINE_PUBLISHER_RED
  ctx.fillRect(66, 754, 42, 42)
  ctx.fillStyle = '#ffffff'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = `900 18px ${SPINE_SANS}`
  ctx.fillText(getPublisherMonogram(book.publisher), 87, 775)
  ctx.textAlign = 'left'
  ctx.fillStyle = SPINE_INK
  ctx.font = `bold 18px ${SPINE_SANS}`
  ctx.fillText(book.publisher, 122, 775, 250)
  // 书号示意条码框（仅作装帧排版装饰，不编造真实 ISBN/价格）
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(408, 728, 128, 70)
  ctx.strokeStyle = 'rgba(28,25,23,0.28)'
  ctx.lineWidth = 1.5
  ctx.strokeRect(408, 728, 128, 70)
  ctx.fillStyle = '#24201c'
  const seed = hashString(book.id)
  for (let i = 0; i < 26; i++) {
    const bw = ((seed + i * 13) % 3) + 1
    ctx.fillRect(420 + i * 4, 738, bw, 44)
  }
  drawPaperGrain(ctx, BACK_W, BACK_H, seed + 59, 0.022)
  return canvas
}

/** 翻开封面后的扉页与衬纸：展示作品标题、藏书章与装帧工艺注记。 */
export function generateEndpaperCanvas(
  book: ShelfBookData,
  bindingLabel = '普通平装',
  craftNote = '',
): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(FRONT_W, FRONT_H)
  ctx.fillStyle = '#faf4e6'
  ctx.fillRect(0, 0, FRONT_W, FRONT_H)
  drawPaperGrain(ctx, FRONT_W, FRONT_H, hashString(book.id) + 313, 0.036)
  // 左侧装订中缝阴影
  const gutter = ctx.createLinearGradient(0, 0, 56, 0)
  gutter.addColorStop(0, 'rgba(32,22,12,0.26)')
  gutter.addColorStop(0.45, 'rgba(32,22,12,0.06)')
  gutter.addColorStop(1, 'rgba(32,22,12,0)')
  ctx.fillStyle = gutter
  ctx.fillRect(0, 0, 56, FRONT_H)
  // 双线内框
  ctx.strokeStyle = 'rgba(143,107,65,0.45)'
  ctx.lineWidth = 2
  ctx.strokeRect(44, 48, FRONT_W - 88, FRONT_H - 96)
  ctx.strokeStyle = 'rgba(143,107,65,0.22)'
  ctx.lineWidth = 1
  ctx.strokeRect(54, 58, FRONT_W - 108, FRONT_H - 116)
  // 藏书票 / Ex Libris
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = '#8f6b41'
  ctx.font = '600 18px Georgia, serif'
  ctx.fillText('E X   L I B R I S   ·   M A N G A P I L O T', FRONT_W / 2, 134)
  ctx.fillStyle = book.accent || '#a83b35'
  ctx.fillRect(FRONT_W / 2 - 42, 162, 84, 3)
  // 扉页主标题与副标
  ctx.fillStyle = '#261f1a'
  ctx.font = `700 48px ${BOOK_FONT}`
  ctx.fillText(book.title, FRONT_W / 2, 310, 440)
  if (book.subtitle) {
    ctx.fillStyle = '#6c5c4d'
    ctx.font = `500 22px ${BOOK_FONT}`
    ctx.fillText(book.subtitle, FRONT_W / 2, 372, 420)
  }
  ctx.fillStyle = '#3f352e'
  ctx.font = `600 24px ${SPINE_SANS}`
  ctx.fillText(book.author, FRONT_W / 2, 466, 400)
  ctx.fillStyle = '#756657'
  ctx.font = `500 18px ${SPINE_SANS}`
  ctx.fillText(book.volumeLabel, FRONT_W / 2, 508, 360)
  // 朱印装饰
  ctx.fillStyle = '#a83b35'
  ctx.fillRect(FRONT_W / 2 - 26, 566, 52, 52)
  ctx.strokeStyle = '#faf4e6'
  ctx.lineWidth = 2
  ctx.strokeRect(FRONT_W / 2 - 20, 572, 40, 40)
  ctx.fillStyle = '#faf4e6'
  ctx.font = `bold 26px ${BOOK_FONT}`
  ctx.fillText('蔵', FRONT_W / 2, 594)
  // 底部装帧版本说明
  ctx.fillStyle = '#5f5245'
  ctx.font = `600 18px ${SPINE_SANS}`
  ctx.fillText(`${book.publisher} · ${bindingLabel}`, FRONT_W / 2, 706, 440)
  if (craftNote) {
    ctx.fillStyle = '#8b7b6a'
    ctx.font = `15px ${SPINE_SANS}`
    ctx.fillText(craftNote, FRONT_W / 2, 742, 440)
  }
  return canvas
}

/** 保留真实封面的原有图文和色彩，仅做居中裁切并压出装订线。 */
export function drawRealImageOnFrontCover(canvas: HTMLCanvasElement, img: HTMLImageElement) {
  const ctx = canvas.getContext('2d')
  if (!ctx || !img.naturalWidth || !img.naturalHeight) return
  const scale = Math.max(FRONT_W / img.naturalWidth, FRONT_H / img.naturalHeight)
  const w = img.naturalWidth * scale
  const h = img.naturalHeight * scale
  ctx.save()
  ctx.setTransform(canvas.width / FRONT_W, 0, 0, canvas.height / FRONT_H, 0, 0)
  ctx.fillStyle = PAPER
  ctx.fillRect(0, 0, FRONT_W, FRONT_H)
  ctx.drawImage(img, (FRONT_W - w) / 2, (FRONT_H - h) / 2, w, h)
  drawHinge(ctx)
  ctx.restore()
}

/** 生成正面腰封（帯）贴图：仅套在未读新书底部约 19% 处，印有「未读」小印章、卷数与作者。 */
export function generateObiFrontCanvas(book: ShelfBookData): HTMLCanvasElement {
  const w = 512
  const h = 148
  const [canvas, ctx] = createCanvas(w, h)
  const pal = getObiPalette(book)

  ctx.fillStyle = pal.bg
  ctx.fillRect(0, 0, w, h)

  // 上下极细纸张切边光影与微纹理，区分于光面护封
  ctx.fillStyle = 'rgba(255,255,255,0.22)'
  ctx.fillRect(0, 0, w, 2)
  ctx.fillStyle = 'rgba(0,0,0,0.12)'
  ctx.fillRect(0, h - 2, w, 2)
  drawPaperGrain(ctx, w, h, hashString(book.id) + 109, 0.032)

  // 左侧经典竖排「新刊 / 未读」印章块
  ctx.fillStyle = pal.accent
  ctx.beginPath()
  ctx.roundRect(22, 20, 42, 108, 4)
  ctx.fill()
  ctx.fillStyle = pal.accent === '#b93a32' || pal.accent === '#a82c26' ? '#faf6ee' : '#1d1814'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = `900 22px ${SPINE_SANS}`
  ctx.fillText('未', 43, 52)
  ctx.fillText('读', 43, 94)

  // 中间大字标语（卷数或标题简称）+ 作者与出版信息
  ctx.textAlign = 'left'
  ctx.fillStyle = pal.fg
  ctx.font = `900 38px ${SPINE_SANS}`
  const headline = book.volumeLabel || '全新未读'
  ctx.fillText(headline, 84, 58, 300)

  ctx.fillStyle = pal.muted
  ctx.font = `600 18px ${SPINE_SANS}`
  const meta = [book.author.split('/')[0].trim(), book.publisher].filter(Boolean).join(' · ')
  ctx.fillText(meta, 84, 104, 310)

  // 右侧圆形推荐/评分或「新」字小章
  ctx.strokeStyle = pal.accent
  ctx.lineWidth = 2.5
  ctx.beginPath()
  ctx.arc(452, 74, 32, 0, Math.PI * 2)
  ctx.stroke()
  ctx.textAlign = 'center'
  ctx.fillStyle = pal.fg
  if (book.rating) {
    ctx.font = `900 20px ${SPINE_SANS}`
    ctx.fillText(book.rating.toFixed(1), 452, 66)
    ctx.fillStyle = pal.accent
    ctx.font = `700 11px ${SPINE_SANS}`
    ctx.fillText('★ SCORE', 452, 88)
  } else {
    ctx.font = `900 18px ${SPINE_SANS}`
    ctx.fillText('NEW', 452, 67)
    ctx.fillStyle = pal.accent
    ctx.font = `700 11px ${SPINE_SANS}`
    ctx.fillText('初版', 452, 88)
  }
  return canvas
}

/** 生成书脊侧腰封贴图：与正面腰封同色无缝成环，简洁印有「未読」标识。 */
export function generateObiSpineCanvas(book: ShelfBookData): HTMLCanvasElement {
  const w = 144
  const h = 196
  const [canvas, ctx] = createCanvas(w, h)
  const pal = getObiPalette(book)

  ctx.fillStyle = pal.bg
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = 'rgba(255,255,255,0.2)'
  ctx.fillRect(0, 0, w, 3)
  ctx.fillStyle = 'rgba(0,0,0,0.14)'
  ctx.fillRect(0, h - 3, w, 3)
  drawPaperGrain(ctx, w, h, hashString(book.id) + 211, 0.028)

  ctx.fillStyle = pal.accent
  ctx.fillRect(22, 22, w - 44, 4)

  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = pal.fg
  ctx.font = `900 42px ${SPINE_SANS}`
  ctx.fillText('未', w / 2, 74)
  ctx.fillText('读', w / 2, 124)

  ctx.fillStyle = pal.muted
  ctx.font = `700 16px ${SPINE_SANS}`
  ctx.fillText('NEW', w / 2, 166)

  const edge = ctx.createLinearGradient(0, 0, w, 0)
  edge.addColorStop(0, 'rgba(0,0,0,0.18)')
  edge.addColorStop(0.14, 'rgba(0,0,0,0)')
  edge.addColorStop(0.86, 'rgba(0,0,0,0)')
  edge.addColorStop(1, 'rgba(0,0,0,0.18)')
  ctx.fillStyle = edge
  ctx.fillRect(0, 0, w, h)
  return canvas
}

/** 生成封底腰封贴图：闭环呼应正面腰封。 */
export function generateObiBackCanvas(book: ShelfBookData): HTMLCanvasElement {
  const w = 512
  const h = 148
  const [canvas, ctx] = createCanvas(w, h)
  const pal = getObiPalette(book)

  ctx.fillStyle = pal.bg
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = 'rgba(255,255,255,0.2)'
  ctx.fillRect(0, 0, w, 2)
  ctx.fillStyle = 'rgba(0,0,0,0.12)'
  ctx.fillRect(0, h - 2, w, 2)
  drawPaperGrain(ctx, w, h, hashString(book.id) + 307, 0.03)

  ctx.fillStyle = pal.fg
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  ctx.font = `800 24px ${SPINE_SANS}`
  ctx.fillText(book.title, 34, 56, 330)
  ctx.fillStyle = pal.muted
  ctx.font = `500 16px ${SPINE_SANS}`
  ctx.fillText(book.publisher, 34, 96, 330)

  // 右侧仿书店条码小饰框
  ctx.fillStyle = 'rgba(255,255,255,0.92)'
  ctx.fillRect(386, 34, 96, 78)
  ctx.fillStyle = '#1c1917'
  for (let x = 394; x < 474; x += 4) {
    const thick = (x * 7 + book.seriesId) % 3 === 0 ? 2.5 : 1.2
    ctx.fillRect(x, 42, thick, 48)
  }
  ctx.font = `600 11px monospace`
  ctx.textAlign = 'center'
  ctx.fillText(book.volumeNumber.padStart(4, '0'), 434, 102)
  return canvas
}
