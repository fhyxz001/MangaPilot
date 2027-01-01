import { wallSize } from './wallStickers'

/** 将两盏洗墙灯、转角遮蔽和漆面颗粒直接画进原有墙贴纹理。 */
export function paintPlaster(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')!
  const { width: w, height: h } = canvas
  const base = ctx.createLinearGradient(0, 0, 0, h)
  base.addColorStop(0, '#bcb2a1')
  base.addColorStop(0.055, '#e6dece')
  base.addColorStop(0.48, '#ede7dc')
  base.addColorStop(0.91, '#dbd3c5')
  base.addColorStop(1, '#b1a491')
  ctx.fillStyle = base
  ctx.fillRect(0, 0, w, h)
  for (const side of [-1, 1]) {
    const x = side < 0 ? 0 : w
    const shade = ctx.createLinearGradient(x, 0, x - side * w * 0.085, 0)
    shade.addColorStop(0, '#4f352c59')
    shade.addColorStop(0.3, '#6144311c')
    shade.addColorStop(1, '#61443100')
    ctx.fillStyle = shade
    ctx.fillRect(0, 0, w, h)
    ctx.save()
    ctx.translate(w * (0.5 + (side * 2.2) / wallSize.width), h * 0.17)
    ctx.scale(w * 0.225, h * 0.68)
    const pool = ctx.createRadialGradient(0, 0, 0, 0, 0, 1)
    pool.addColorStop(0, '#fffbebef')
    pool.addColorStop(0.42, '#fff5dba0')
    pool.addColorStop(1, '#fff0ce00')
    ctx.fillStyle = pool
    ctx.fillRect(-1, -1, 2, 2)
    ctx.restore()
  }
  const tile = document.createElement('canvas')
  tile.width = tile.height = 128
  const grain = tile.getContext('2d')!
  const pixels = grain.createImageData(128, 128)
  for (let i = 3; i < pixels.data.length; i += 4) pixels.data[i] = Math.random() * 8
  grain.putImageData(pixels, 0, 0)
  ctx.fillStyle = ctx.createPattern(tile, 'repeat')!
  ctx.fillRect(0, 0, w, h)
}
