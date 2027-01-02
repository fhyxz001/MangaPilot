import { wallSize } from './wallStickers'

/** 日系实体书店哑光浅灰白背墙：顶部柔和冷白灯槽洗墙与细腻墙面肌理，衬托彩色墙贴与钢架。 */
export function paintPlaster(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext('2d')!
  const { width: w, height: h } = canvas
  const base = ctx.createLinearGradient(0, 0, 0, h)
  base.addColorStop(0, '#cfd5de')
  base.addColorStop(0.06, '#e8ecf2')
  base.addColorStop(0.5, '#f2f4f7')
  base.addColorStop(0.92, '#dfe4ec')
  base.addColorStop(1, '#c4cbd6')
  ctx.fillStyle = base
  ctx.fillRect(0, 0, w, h)
  // 极细墙板竖向接缝
  ctx.fillStyle = 'rgba(42, 52, 68, 0.06)'
  for (let i = 1; i < 6; i++) {
    ctx.fillRect((w * i) / 6, 0, 2, h)
  }
  for (const side of [-1, 1]) {
    const x = side < 0 ? 0 : w
    const shade = ctx.createLinearGradient(x, 0, x - side * w * 0.075, 0)
    shade.addColorStop(0, '#1e273644')
    shade.addColorStop(0.35, '#1e273618')
    shade.addColorStop(1, '#1e273600')
    ctx.fillStyle = shade
    ctx.fillRect(0, 0, w, h)
    ctx.save()
    ctx.translate(w * (0.5 + (side * 2.1) / wallSize.width), h * 0.14)
    ctx.scale(w * 0.25, h * 0.62)
    const pool = ctx.createRadialGradient(0, 0, 0, 0, 0, 1)
    pool.addColorStop(0, '#ffffffeb')
    pool.addColorStop(0.45, '#f4f8ff96')
    pool.addColorStop(1, '#edf3ff00')
    ctx.fillStyle = pool
    ctx.fillRect(-1, -1, 2, 2)
    ctx.restore()
  }
  const tile = document.createElement('canvas')
  tile.width = tile.height = 128
  const grain = tile.getContext('2d')!
  const pixels = grain.createImageData(128, 128)
  for (let i = 3; i < pixels.data.length; i += 4) pixels.data[i] = Math.random() * 5
  grain.putImageData(pixels, 0, 0)
  ctx.fillStyle = ctx.createPattern(tile, 'repeat')!
  ctx.fillRect(0, 0, w, h)
}
