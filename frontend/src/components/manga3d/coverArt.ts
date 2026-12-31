import type { ShelfBookData } from './types'

const FRONT_W = 600
const FRONT_H = 860
const SPINE_W = 128
const SPINE_H = 860
const BACK_W = 600
const BACK_H = 860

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

const BOOK_FONT = '"Songti SC", "Noto Serif SC", "SimSun", serif'
const PAPER = '#f4e9cf'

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

function drawHinge(ctx: CanvasRenderingContext2D) {
  const shade = ctx.createLinearGradient(0, 0, 44, 0)
  shade.addColorStop(0, 'rgba(20,14,9,0.26)')
  shade.addColorStop(0.23, 'rgba(255,253,243,0.11)')
  shade.addColorStop(0.48, 'rgba(24,16,12,0.18)')
  shade.addColorStop(0.72, 'rgba(255,253,243,0.05)')
  shade.addColorStop(1, 'rgba(255,253,243,0)')
  ctx.fillStyle = shade
  ctx.fillRect(0, 0, 44, FRONT_H)
}

/** 没有真实封面时印制书名页。卷号和作者印在纸上，评分留给详情界面。 */
export function generateFrontCoverCanvas(book: ShelfBookData, width = FRONT_W): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(width, Math.round((width * FRONT_H) / FRONT_W))
  ctx.scale(width / FRONT_W, canvas.height / FRONT_H)
  drawPrint(ctx, book)
  const vertical = ['bamboo', 'torii', 'forest', 'sakura'].includes(book.artKind || '') && [...book.title].length <= 6
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  const ink = book.secondaryAccent
  if (vertical) {
    // 竖题签让出画心，浅色纸面遮住穿过字形的枝叶。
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
  drawPaperGrain(ctx, FRONT_W, FRONT_H, hashString(book.id), 0.085)
  drawHinge(ctx)
  return canvas
}

/** 书脊的弧面由模型完成，只在装订折边压暗。 */
export function generateSpineCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(SPINE_W, SPINE_H)
  ctx.fillStyle = book.bgPrimary
  ctx.fillRect(0, 0, SPINE_W, SPINE_H)
  ctx.fillStyle = book.secondaryAccent
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillRect(23, 42, 82, 3)
  ctx.font = 'bold 43px Georgia, serif'
  ctx.fillText(book.volumeNumber, 64, 94, 78)
  ctx.fillRect(32, 137, 64, 1.5)
  const chars = [...book.title].slice(0, 11)
  const step = Math.min(78, 405 / chars.length)
  ctx.font = `bold ${step * 0.83}px ${BOOK_FONT}`
  chars.forEach((char, i) => ctx.fillText(char, 64, 219 + i * step))
  ctx.save()
  ctx.translate(64, 675)
  ctx.rotate(Math.PI / 2)
  ctx.font = `bold 24px ${BOOK_FONT}`
  ctx.fillText(book.author, 0, 0, 119)
  ctx.restore()
  ctx.fillStyle = book.accent
  ctx.fillRect(37, 766, 54, 54)
  ctx.fillStyle = book.bgPrimary
  ctx.font = 'bold 23px Georgia, serif'
  ctx.fillText('MP', 64, 794)
  const edge = ctx.createLinearGradient(0, 0, SPINE_W, 0)
  edge.addColorStop(0, '#1b151037')
  edge.addColorStop(0.22, '#1b151000')
  edge.addColorStop(0.78, '#1b151000')
  edge.addColorStop(1, '#1b151041')
  ctx.fillStyle = edge
  ctx.fillRect(0, 0, SPINE_W, SPINE_H)
  drawPaperGrain(ctx, SPINE_W, SPINE_H, hashString(book.id) + 17)
  return canvas
}

/** 封底与书脊沿用同一纸色。 */
export function generateBackCoverCanvas(book: ShelfBookData): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(BACK_W, BACK_H)
  ctx.fillStyle = book.bgPrimary
  ctx.fillRect(0, 0, BACK_W, BACK_H)
  ctx.fillStyle = book.secondaryAccent
  ctx.font = `bold 36px ${BOOK_FONT}`
  ctx.fillText(book.title, 66, 289, 465)
  ctx.font = `23px ${BOOK_FONT}`
  const summary = [...book.summary]
  for (let i = 0; i < 7 && i * 19 < summary.length; i++) {
    ctx.fillText(summary.slice(i * 19, (i + 1) * 19).join(''), 66, 355 + i * 38, 465)
  }
  ctx.font = 'bold 18px Georgia, serif'
  ctx.fillText(book.publisher, 66, 796, 465)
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
