import { bookAppearance, printReadingMark } from '../bookAppearance'
import { getObiPalette } from '../coverArt'
import type { BookSlot } from './layout'

/** 用书目 ID 产生稳定的装帧与印刷工艺，翻页、换光和真实封面到达时沿用同一套参数。 */
export function jacketFinish(slot: BookSlot, pinned: boolean) {
  const app = bookAppearance(slot.book)
  const palette = getObiPalette(slot.book)
  const progress = slot.book.progress
  const volCount = slot.book.volumeCount ?? (Number.parseInt(slot.book.volumeNumber, 10) || 0)
  let band = ''
  if (slot.book.exploreComicId) band = slot.book.rating ? `推荐 ★ ${slot.book.rating}` : '探索推荐'
  else if (pinned) band = '收藏推荐'
  else if (progress != null && progress > 0 && progress < 1) band = `在读 ${Math.round(progress * 100)}%`
  else if (progress === 1) band = '已读完'
  else if (app.hasObi) band = volCount > 1 ? `共 ${volCount} 卷` : '全新未读'
  return {
    binding: app.binding,
    wrapped: app.wrapped,
    shrinkSeam: app.shrinkSeam,
    highlight: app.highlight,
    aged: app.aged,
    roughness: app.roughness,
    foilTitle: app.foilTitle,
    holoFoil: app.holoFoil,
    spotUv: app.spotUv,
    spineCrease: app.spineCrease,
    jacketFlapCorner: app.jacketFlapCorner,
    foreEdgePrint: app.foreEdgePrint,
    foreEdgePalette: app.foreEdgePalette,
    bundleCount: app.bundleCount,
    hasSlipcase: app.hasSlipcase,
    band,
    readingState: app.readingState,
    obiInk: palette.bg,
    obiText: palette.fg,
    obiAccent: palette.accent,
  }
}

type Finish = ReturnType<typeof jacketFinish>

/** 仅在书衣生成或封面替换时套印，不在每帧创建透明层或更新材质。 */
export function printJacketFinish(canvas: HTMLCanvasElement, finish: Finish, spine = false) {
  const ctx = canvas.getContext('2d')!
  const { width: w, height: h } = canvas
  ctx.save()
  // 书衣生成器的画布可能仍带着印刷坐标系缩放。
  ctx.resetTransform()
  const { band, wrapped, shrinkSeam, highlight, foilTitle, holoFoil, spotUv, spineCrease, jacketFlapCorner, bundleCount } = finish

  // 多卷套装：宽书脊上印制细腻分册暗缝，直观区分成套单行本。
  if (spine && bundleCount > 1) {
    ctx.fillStyle = '#1b140e66'
    for (let i = 1; i < bundleCount; i++) {
      const sx = (w * i) / bundleCount
      ctx.fillRect(sx - 1, 0, 2, h)
      ctx.fillStyle = '#ffffff44'
      ctx.fillRect(sx + 1, 0, 1, h)
      ctx.fillStyle = '#1b140e66'
    }
  }

  // 细小书脊折痕（仅翻阅过或陈旧平装）
  if (spine && spineCrease) {
    ctx.fillStyle = '#1c151038'
    for (const ratio of [0.16, 0.28, 0.82]) {
      ctx.fillRect(w * ratio, 0, Math.max(1, w * 0.025), h)
      ctx.fillStyle = '#ffffff26'
      ctx.fillRect(w * ratio + Math.max(1, w * 0.025), 0, 1, h)
      ctx.fillStyle = '#1c151038'
    }
  }

  // 局部 UV 亮光斜带（不遮盖封面图文，强化标题区与边框光泽反差）
  if (spotUv && !spine) {
    const uv = ctx.createLinearGradient(0, 0, w, h * 0.7)
    uv.addColorStop(0.18, '#ffffff00')
    uv.addColorStop(0.28, '#ffffff22')
    uv.addColorStop(0.32, '#ffffff38')
    uv.addColorStop(0.36, '#ffffff14')
    uv.addColorStop(0.45, '#ffffff00')
    ctx.fillStyle = uv
    ctx.fillRect(0, 0, w, h)
    ctx.strokeStyle = '#ffffff48'
    ctx.lineWidth = Math.max(1, h / 420)
    ctx.strokeRect(w * 0.06, h * 0.05, w * 0.88, h * 0.2)
  }

  // 镭射限定版虹彩流光
  if (holoFoil && !spine) {
    const holo = ctx.createLinearGradient(0, h, w, 0)
    holo.addColorStop(0, '#ff8ad828')
    holo.addColorStop(0.28, '#7cf3ff36')
    holo.addColorStop(0.52, '#ffe8852c')
    holo.addColorStop(0.76, '#8dffbf32')
    holo.addColorStop(1, '#b18cff2c')
    ctx.fillStyle = holo
    ctx.fillRect(0, 0, w, h)
  }

  // 烫金书名边框与典藏角印（克制不挡真实封面主画面）
  if (foilTitle && !spine) {
    const foil = ctx.createLinearGradient(0, 0, w, h)
    foil.addColorStop(0, '#d8aa4c')
    foil.addColorStop(0.5, '#fff0b3')
    foil.addColorStop(1, '#b8832c')
    ctx.strokeStyle = foil
    ctx.lineWidth = Math.max(2, h / 280)
    ctx.strokeRect(w * 0.032, h * 0.024, w * 0.936, h * 0.952)
  }

  if (band) {
    const isExplore = band === '探索推荐' || band.startsWith('推荐 ★ ')
    const isReading = band.startsWith('在读 ')
    const isDone = band === '已读完'
    const isPin = band === '收藏推荐'
    const ink = isExplore ? '#13479a' : isReading ? '#f5c21a' : isDone ? '#1e694d' : isPin ? '#b4352d' : finish.obiInk
    const textInk = isExplore || isDone || isPin ? '#fffdf6' : isReading ? '#152e5c' : finish.obiText
    const lineInk = isExplore ? '#f5c216aa' : isReading ? '#152e5c66' : isDone || isPin ? '#f5dc99' : finish.obiAccent
    // 窄腰封避开缺图书衣的作者和卷号，书脊两边只露折口，保留竖排作者名。
    const y = h * 0.784
    const thickness = h * 0.088
    ctx.fillStyle = ink
    if (spine) {
      ctx.fillRect(0, y, w * 0.18, thickness)
      ctx.fillRect(w * 0.82, y, w * 0.18, thickness)
    } else {
      ctx.fillStyle = '#12182444'
      ctx.fillRect(0, y + thickness, w, h * 0.005)
      ctx.fillStyle = ink
      ctx.fillRect(0, y, w, thickness)
      ctx.fillStyle = lineInk
      ctx.fillRect(w * 0.06, y + thickness * 0.49, w * 0.2, 1.5)
      ctx.fillRect(w * 0.74, y + thickness * 0.49, w * 0.2, 1.5)
      ctx.fillStyle = textInk
      ctx.font = `bold ${thickness * 0.6}px sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(band, w / 2, y + thickness / 2, w * 0.44)
    }
  }

  // 塑封高光与热封接缝线
  if (wrapped && !spine) {
    const gloss = ctx.createLinearGradient(0, 0, w, h * 0.4)
    gloss.addColorStop(Math.max(0, highlight - 0.17), '#ffffff00')
    gloss.addColorStop(Math.max(0, highlight - 0.012), '#f3fbff24')
    gloss.addColorStop(Math.min(1, highlight), '#ffffff44')
    gloss.addColorStop(Math.min(1, highlight + 0.014), '#ffffff0a')
    gloss.addColorStop(Math.min(1, highlight + 0.048), '#ffffff20')
    gloss.addColorStop(Math.min(1, highlight + 0.14), '#ffffff00')
    ctx.fillStyle = gloss
    ctx.fillRect(0, 0, w, h)
  }
  if (shrinkSeam && !spine) {
    ctx.strokeStyle = '#ffffff88'
    ctx.lineWidth = Math.max(1, w / 300)
    ctx.beginPath()
    ctx.moveTo(w * 0.94, 0)
    ctx.lineTo(w * 0.94, h)
    ctx.moveTo(0, h * 0.04)
    ctx.lineTo(w, h * 0.04)
    ctx.stroke()
    ctx.strokeStyle = '#20303833'
    ctx.beginPath()
    ctx.moveTo(w * 0.94 + 1.5, 0)
    ctx.lineTo(w * 0.94 + 1.5, h)
    ctx.stroke()
  }

  // 短边折痕、书角磨白与防尘护封折角
  ctx.lineWidth = Math.max(1, h / 540)
  ctx.strokeStyle = wrapped ? '#ffffff96' : '#ffebc748'
  ctx.strokeRect(1, 1, w - 2, h - 2)
  if (jacketFlapCorner && !spine) {
    for (const y of [0, h]) {
      const dy = y ? -1 : 1
      const lip = h * (wrapped ? 0.016 : 0.01)
      const fold = ctx.createLinearGradient(0, y, 0, y + dy * lip)
      fold.addColorStop(0, '#35231166')
      fold.addColorStop(0.46, wrapped ? '#ffffff88' : '#fff8ef44')
      fold.addColorStop(1, '#ffffff00')
      ctx.fillStyle = fold
      ctx.fillRect(0, y, w, dy * lip)
      ctx.beginPath()
      ctx.moveTo(w, y + dy * lip * 2.6)
      ctx.lineTo(w - lip * 1.6, y + dy * lip * 0.6)
      ctx.lineTo(w - lip * 3.2, y)
      ctx.stroke()
    }
  }
  ctx.restore()
  printReadingMark(canvas, finish.readingState, spine)
}
