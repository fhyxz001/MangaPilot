import { bookAppearance, printReadingMark } from '../bookAppearance'
import { getObiPalette } from '../coverArt'
import type { BookSlot } from './layout'

/** 用书目 ID 产生稳定的随机装帧，翻页、换光和真实封面到达时沿用同一套参数。 */
export function jacketFinish(slot: BookSlot, pinned: boolean) {
  const { wrapped, highlight, aged, roughness, featuredBand, hasObi, readingState } = bookAppearance(slot.book)
  const palette = getObiPalette(slot.book)
  return {
    wrapped,
    highlight,
    aged,
    roughness,
    band: pinned ? '收藏推荐' : slot.region === 'featured' && featuredBand ? '店主精选' : hasObi ? '全新未读' : '',
    readingState,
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
  const { band, wrapped, highlight } = finish
  if (band) {
    const ink = band === '全新未读' ? finish.obiInk : band === '收藏推荐' ? '#99382e' : '#29534b'
    // 窄腰封避开缺图书衣的作者和卷号，书脊两边只露折口，保留竖排作者名。
    const y = h * 0.784
    const thickness = h * 0.084
    ctx.fillStyle = ink
    if (spine) {
      ctx.fillRect(0, y, w * 0.18, thickness)
      ctx.fillRect(w * 0.82, y, w * 0.18, thickness)
    } else {
      ctx.fillStyle = '#1b130c44'
      ctx.fillRect(0, y + thickness, w, h * 0.005)
      ctx.fillStyle = ink
      ctx.fillRect(0, y, w, thickness)
      ctx.fillStyle = band === '全新未读' ? finish.obiAccent : '#efd397'
      ctx.fillRect(w * 0.075, y + thickness * 0.49, w * 0.23, 1)
      ctx.fillRect(w * 0.695, y + thickness * 0.49, w * 0.23, 1)
      ctx.fillStyle = band === '全新未读' ? finish.obiText : '#fff5db'
      ctx.font = `bold ${thickness * 0.62}px serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(band, w / 2, y + thickness / 2, w * 0.36)
    }
  }

  if (wrapped && !spine) {
    const gloss = ctx.createLinearGradient(0, 0, w, h * 0.4)
    gloss.addColorStop(highlight - 0.17, '#ffffff00')
    gloss.addColorStop(highlight - 0.012, '#f3fbff21')
    gloss.addColorStop(highlight, '#ffffff3d')
    gloss.addColorStop(highlight + 0.014, '#ffffff09')
    gloss.addColorStop(highlight + 0.048, '#ffffff1c')
    gloss.addColorStop(highlight + 0.14, '#ffffff00')
    ctx.fillStyle = gloss
    ctx.fillRect(0, 0, w, h)
  }

  // 短边折痕、书角磨白与塑封热压线，全部并入原有漫反射贴图。
  ctx.lineWidth = Math.max(1, h / 540)
  ctx.strokeStyle = wrapped ? '#ffffff96' : '#ffebc748'
  ctx.strokeRect(1, 1, w - 2, h - 2)
  for (const y of [0, h]) {
    const dy = y ? -1 : 1
    const lip = h * (wrapped ? 0.014 : 0.006)
    const fold = ctx.createLinearGradient(0, y, 0, y + dy * lip)
    fold.addColorStop(0, '#35231166')
    fold.addColorStop(0.46, wrapped ? '#ffffff77' : '#fff8ef33')
    fold.addColorStop(1, '#ffffff00')
    ctx.fillStyle = fold
    ctx.fillRect(0, y, w, dy * lip)
    ctx.beginPath()
    ctx.moveTo(w, y + dy * lip * 2.3)
    ctx.lineTo(w - lip * 1.5, y + dy * lip * 0.58)
    ctx.lineTo(w - lip * 3, y)
    ctx.stroke()
  }
  ctx.restore()
  printReadingMark(canvas, finish.readingState, spine)
}
