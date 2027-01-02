import { store, wallShelf } from './layout'

/** 扣除两侧书柜和踢脚线，编辑器与三维贴图共用同一坐标系。 */
export const wallSize = { width: store.width - 2 * wallShelf.depth, height: store.height - 0.1 }
export const width = 2048
export const height = Math.round((width * wallSize.height) / wallSize.width)

/** 旧布局没有样式、位置和缩放字段，读取时沿用原有白边墙贴。 */
export const kinds = {
  sticker: '白边贴纸',
  shikishi: '签名色纸',
  frame: '木质相框',
  polaroid: '拍立得',
  acrylic: '亚克力立牌',
} as const
export const places = {
  wall: '后墙',
  standee: '等身立牌',
  left: '左书架',
  right: '右书架',
  island: '中央岛台',
  featured: '继续阅读',
} as const
export type Place = keyof typeof places
export type Kind = keyof typeof kinds

/** 三维场景复用预合成图像，不解码原图；offset 沿书架或展台横向归一化。 */
export type PropImage = {
  place: Exclude<Place, 'wall' | 'standee'>
  canvas: HTMLCanvasElement
  scale: number
  kind: string
  offset: number
}

/** 右前侧自定义二次元等身立牌图像与姿态（angle 为相对默认朝向的 Y 轴旋转弧度）。 */
export type StandeeImage = {
  canvas: HTMLCanvasElement
  scale: number
  angle: number
  kind: Kind
}

/** 用户图片只保存缩小后的本地副本，默认墙面留空。 */
export interface Placement {
  source: Blob
  x: number
  y: number
  size: number
  angle: number
  kind?: Kind
  place?: Place
  scale?: number
  offset?: number
}
export const defaults: Placement[] = []

// 以成品中心为原点绘制纸张或木框，透明图保留纸底，不裁切人物。
function printCard(ctx: CanvasRenderingContext2D, image: HTMLImageElement, w: number, h: number, kind: Kind) {
  const wood = kind === 'frame'
  const instant = kind === 'polaroid'
  const inset = wood ? 30 : instant ? 16 : 24
  const margin = instant ? 48 : 0
  ctx.save()
  ctx.translate(-w / 2, -h / 2)
  ctx.fillStyle = instant ? '#fffefa' : '#fff5df'
  ctx.fillRect(0, 0, w, h)
  if (wood) {
    const grain = ctx.createLinearGradient(0, 0, w, h)
    for (let i = 0; i <= 36; i++) grain.addColorStop(i / 36, ['#896140', '#ac7c52', '#916443', '#9f704b'][i % 4])
    ctx.strokeStyle = grain
    ctx.lineWidth = 20
    ctx.strokeRect(10, 10, w - 20, h - 20)
    ctx.strokeStyle = '#4d2e1c'
    ctx.lineWidth = 3
    ctx.strokeRect(20, 20, w - 40, h - 40)
  } else if (!instant) {
    ctx.strokeStyle = '#caa15c'
    ctx.lineWidth = 7
    ctx.strokeRect(4, 4, w - 8, h - 8)
  }
  const areaW = w - 2 * inset
  const areaH = h - 2 * inset - margin
  const scale = Math.min(areaW / image.naturalWidth, areaH / image.naturalHeight)
  const iw = image.naturalWidth * scale
  const ih = image.naturalHeight * scale
  if (instant) {
    ctx.fillStyle = '#ded8cc'
    ctx.fillRect(inset, inset, areaW, areaH)
  }
  ctx.drawImage(image, (w - iw) / 2, (h - margin - ih) / 2, iw, ih)
  if (kind === 'shikishi') {
    ctx.translate(w - 68, h - 66)
    ctx.rotate(-0.09)
    ctx.fillStyle = '#99362fee'
    ctx.fillRect(0, 0, 42, 42)
    ctx.fillStyle = '#fff4db'
    ctx.font = 'bold 26px serif'
    ctx.fillText('蔵', 8, 31)
  }
  ctx.restore()
}

// 预先烘焙模切白边或卡片样式，旋转和缩放由绘制阶段实时完成，避免重复解码和边缘裁切。
export async function makeSticker(placement: Placement) {
  const { source, size, kind = 'sticker', place = 'wall', scale = 1, offset = 0 } = placement
  const image = new Image()
  const url = URL.createObjectURL(source)
  try {
    image.src = url
    await image.decode()
    const isStandee = place === 'standee'
    const card = kind !== 'sticker' && kind !== 'acrylic'
    const maxW = isStandee ? 900 : 610
    const fit = Math.min(maxW / image.naturalWidth, size / image.naturalHeight)
    let w = Math.max(1, Math.round(image.naturalWidth * fit))
    let h = Math.max(1, Math.round(image.naturalHeight * fit))
    if (card) {
      if (kind === 'shikishi') {
        w = Math.round(size * 0.89)
        h = size
      } else {
        w = Math.max(178, w + 42)
        h = Math.max(185, h + (kind === 'polaroid' ? 80 : 42))
      }
    }
    const canvas = document.createElement('canvas')
    const rim = card ? 0 : isStandee ? 7 : 6
    const padding = card ? 0 : rim * 2 + 2
    canvas.width = w + padding
    canvas.height = h + padding
    const ctx = canvas.getContext('2d', { willReadFrequently: true })!
    ctx.translate(canvas.width / 2, canvas.height / 2)
    if (card) printCard(ctx, image, w, h, kind)
    else {
      // 优先缩小一次，再从缩小后的图像绘制轮廓，避免重复缩放原图。
      const thumb = document.createElement('canvas')
      thumb.width = w
      thumb.height = h
      thumb.getContext('2d')!.drawImage(image, 0, 0, w, h)
      for (let i = 0; i < 16; i++) {
        const a = (i * Math.PI) / 8
        ctx.drawImage(thumb, rim * Math.cos(a) - w / 2, rim * Math.sin(a) - h / 2)
      }
      ctx.globalCompositeOperation = 'source-in'
      if (kind === 'acrylic') {
        // 亚克力描边保持高不透明度，避免三维 alphaTest 裁切掉人物边缘。
        const shine = ctx.createLinearGradient(-w / 2, -h / 2, w / 2, h / 2)
        shine.addColorStop(0, isStandee ? '#d4ebf4eb' : '#a9d2dccf')
        shine.addColorStop(0.4, '#fffffffa')
        shine.addColorStop(0.62, isStandee ? '#bdd8e4e0' : '#97b7c575')
        shine.addColorStop(1, '#e8f7fff2')
        ctx.fillStyle = shine
      } else ctx.fillStyle = '#fffdf7'
      ctx.fillRect(-w / 2 - rim - 4, -h / 2 - rim - 4, w + rim * 2 + 8, h + rim * 2 + 8)
      ctx.globalCompositeOperation = 'source-over'
      ctx.drawImage(thumb, -w / 2, -h / 2)
    }
    return { ...placement, place, kind, scale, offset, canvas, ctx }
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** 限定上传格式并重新编码，避免保留原图元数据和超大位图。 */
export async function importSticker(file: File) {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 12 * 1024 * 1024) {
    throw new Error('请选择不超过 12 MB 的 PNG、JPG 或 WebP 图片。')
  }
  const bitmap = await createImageBitmap(file)
  try {
    const ratio = Math.min(1, 1024 / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(bitmap.width * ratio))
    canvas.height = Math.max(1, Math.round(bitmap.height * ratio))
    canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(blob => (blob ? resolve(blob) : reject(new Error('无法处理图片'))), 'image/webp', 0.94)
    })
  } finally {
    bitmap.close()
  }
}

/** 将漫画封面直接制成后墙海报并写入本地贴纸库（优先保留已有墙饰，上限 24 张）。 */
export async function addCoverPosterToWall(
  sourceCanvas: HTMLCanvasElement,
): Promise<{ ok: boolean; message: string }> {
  const existing = await wallStorage().catch(() => defaults)
  const wallItems = existing.filter(item => (item.place ?? 'wall') === 'wall')
  if (wallItems.length >= 24) {
    return { ok: false, message: '墙面贴纸已达 24 张上限，请先在「布置书店」中移除一张。' }
  }
  const ratio = Math.min(1, 900 / Math.max(sourceCanvas.width || 1, sourceCanvas.height || 1))
  const out = document.createElement('canvas')
  out.width = Math.max(1, Math.round(sourceCanvas.width * ratio))
  out.height = Math.max(1, Math.round(sourceCanvas.height * ratio))
  out.getContext('2d')!.drawImage(sourceCanvas, 0, 0, out.width, out.height)
  const blob = await new Promise<Blob>((resolve, reject) => {
    out.toBlob(b => (b ? resolve(b) : reject(new Error('无法生成海报图片'))), 'image/webp', 0.92)
  })
  const slots: Array<[number, number, number]> = [
    [220, 260, -0.03],
    [1820, 260, 0.03],
    [680, 235, -0.015],
    [1370, 235, 0.02],
    [230, 900, 0.025],
    [1810, 900, -0.025],
    [1024, 240, 0],
  ]
  const [x, y, angle] = slots[wallItems.length % slots.length]
  const next: Placement[] = [
    ...existing,
    { source: blob, x, y, size: 360, angle, kind: 'frame', place: 'wall', scale: 1, offset: 0 },
  ]
  await wallStorage(next)
  return { ok: true, message: '已将封面制成墙面海报（木质相框），返回现代书店后墙即可看到。' }
}

/** 单次事务读写整面墙，图片与布局同步提交，不占用书架偏好的 localStorage 配额。 */
export function wallStorage(items?: Placement[]) {
  return new Promise<Placement[]>((resolve, reject) => {
    const request = indexedDB.open('mp-modern-wall', 1)
    request.onblocked = () => reject(new Error('本地贴纸库暂不可用'))
    request.onupgradeneeded = () => request.result.createObjectStore('layouts')
    request.onerror = () => reject(request.error)
    request.onsuccess = () => {
      const db = request.result
      try {
        const tx = db.transaction('layouts', items ? 'readwrite' : 'readonly')
        const table = tx.objectStore('layouts')
        const operation = items ? table.put(items, 'wall') : table.get('wall')
        tx.oncomplete = () => {
          const raw = (items ?? operation.result ?? defaults) as Placement[]
          // 过滤历史版本中已移除的内置贴纸标识，仅保留本地图片 Blob。
          resolve(raw.filter(item => item?.source instanceof Blob))
        }
        tx.onabort = () => reject(tx.error)
      } catch (error) {
        reject(error)
      } finally {
        db.close()
      }
    }
  })
}
