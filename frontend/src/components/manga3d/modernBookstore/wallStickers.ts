import { store, wallShelf } from './layout'

/** 扣除两侧书柜和踢脚线，编辑器与三维贴图共用同一坐标系。 */
export const wallSize = { width: store.width - 2 * wallShelf.depth, height: store.height - 0.1 }
export const width = 2048
export const height = Math.round((width * wallSize.height) / wallSize.width)
const assets = {
  rin: new URL('./rin.png', import.meta.url).href,
  miku: new URL('./miku.png', import.meta.url).href,
  luka: new URL('./luka.png', import.meta.url).href,
}

/** 旧布局没有样式、位置和缩放字段，读取时沿用原有白边墙贴。 */
export const kinds = {
  sticker: '白边贴纸',
  shikishi: '签名色纸',
  frame: '木质相框',
  polaroid: '拍立得',
  acrylic: '亚克力立牌',
} as const
export const places = { wall: '后墙', left: '左书架', right: '右书架', island: '中央岛台', featured: '精选区' } as const
export type Place = keyof typeof places
export type Kind = keyof typeof kinds

/** 三维场景复用预合成图像，不解码原图；offset 沿书架或展台横向归一化。 */
export type PropImage = {
  place: Exclude<Place, 'wall'>
  canvas: HTMLCanvasElement
  scale: number
  kind: string
  offset: number
}

/** 内置图片只存稳定标识，用户图片只保存缩小后的本地副本。 */
export interface Placement {
  source: keyof typeof assets | Blob
  x: number
  y: number
  size: number
  angle: number
  kind?: Kind
  place?: Place
  scale?: number
  offset?: number
}
export const defaults: Placement[] = [
  { source: 'rin', x: 390, y: 620, size: 535, angle: -0.043 },
  { source: 'miku', x: 1024, y: 580, size: 615, angle: 0 },
  { source: 'luka', x: 1658, y: 600, size: 575, angle: 0.035 },
]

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

// 预先烘焙旋转、模切白边和阴影，拖动与缩放时直接复用位图。
export async function makeSticker(placement: Placement) {
  const { source, angle, size, kind = 'sticker', place = 'wall', scale = 1, offset = 0 } = placement
  const image = new Image()
  const url = typeof source === 'string' ? assets[source] : URL.createObjectURL(source)
  try {
    image.src = url
    await image.decode()
    const card = kind !== 'sticker' && kind !== 'acrylic'
    const fit = Math.min(610 / image.naturalWidth, size / image.naturalHeight)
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
    const padding = place === 'wall' ? 36 : card ? 0 : 14
    canvas.width = Math.ceil(w + h * Math.abs(Math.sin(angle))) + padding
    canvas.height = Math.ceil(h + w * Math.abs(Math.sin(angle))) + padding
    const ctx = canvas.getContext('2d', { willReadFrequently: true })!
    ctx.translate(canvas.width / 2, canvas.height / 2)
    ctx.rotate(angle)
    if (card) printCard(ctx, image, w, h, kind)
    else {
      // 优先缩小一次，再从缩小后的图像绘制轮廓，避免重复缩放原图。
      const thumb = document.createElement('canvas')
      thumb.width = w
      thumb.height = h
      thumb.getContext('2d')!.drawImage(image, 0, 0, w, h)
      for (let i = 0; i < 16; i++) {
        const a = (i * Math.PI) / 8
        ctx.drawImage(thumb, 6 * Math.cos(a) - w / 2, 6 * Math.sin(a) - h / 2)
      }
      ctx.globalCompositeOperation = 'source-in'
      if (kind === 'acrylic') {
        const shine = ctx.createLinearGradient(-w / 2, -h / 2, w / 2, h / 2)
        shine.addColorStop(0, '#a9d2dccf')
        shine.addColorStop(0.4, '#ffffffeb')
        shine.addColorStop(0.62, '#97b7c575')
        shine.addColorStop(1, '#e0f6ffdb')
        ctx.fillStyle = shine
      } else ctx.fillStyle = '#fffdf7'
      ctx.fillRect(-w / 2 - 10, -h / 2 - 10, w + 20, h + 20)
      ctx.globalCompositeOperation = 'source-over'
      ctx.drawImage(thumb, -w / 2, -h / 2)
    }
    if (place === 'wall') {
      ctx.resetTransform()
      ctx.globalCompositeOperation = 'destination-over'
      ctx.shadowColor = 'rgba(45,29,12,.34)'
      ctx.shadowBlur = 7
      ctx.shadowOffsetY = 4
      ctx.drawImage(canvas, 0, 0)
    }
    return { ...placement, place, kind, scale, offset, canvas, ctx }
  } finally {
    if (typeof source !== 'string') URL.revokeObjectURL(url)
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
        tx.oncomplete = () => resolve(items ?? operation.result ?? defaults)
        tx.onabort = () => reject(tx.error)
      } catch (error) {
        reject(error)
      } finally {
        db.close()
      }
    }
  })
}
