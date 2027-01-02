import * as THREE from 'three'
import type { CoverCache } from '../coverCache'
import type { Quality } from '../shelfState'
import { store, type BookSlot } from './layout'
import { height, wallSize, width } from './wallStickers'

type Rect = { x: number; y: number; w: number; h: number }
type Placement = { place: string; x: number; y: number; scale: number; canvas: HTMLCanvasElement }
const layouts = new WeakMap<HTMLCanvasElement, Rect[]>()

/** 编辑器提交后才更新占位；只记录旋转、描边后的外接矩形，不持有用户图像。 */
export function setWallBounds(wall: HTMLCanvasElement, items: Placement[]) {
  layouts.set(
    wall,
    items
      .filter(item => item.place === 'wall')
      .map(({ x, y, scale, canvas }) => {
        const w = canvas.width * scale
        const h = canvas.height * scale
        return { x: x - w / 2, y: y - h / 2, w, h }
      }),
  )
}

const ink = '#203447'
const ivory = '#fff6db'
const red = '#b83d32'
const gold = '#f6be51'
const tiles = {
  sign: { x: 6, y: 6, w: 1012, h: 144 },
  poster: { x: 6, y: 164, w: 392, h: 596 },
  sketch: { x: 410, y: 164, w: 270, h: 270 },
  cat: { x: 692, y: 164, w: 326, h: 596 },
  base: { x: 410, y: 456, w: 270, h: 110 },
  strip: { x: 410, y: 576, w: 270, h: 182 },
}

/** 书店自有图案：戴围巾、抱着单行本的黑猫。白描边直接烘焙进模切图。 */
function mascot(ctx: CanvasRenderingContext2D) {
  ctx.save()
  ctx.lineJoin = 'round'
  ctx.lineWidth = 13
  ctx.strokeStyle = ivory
  ctx.fillStyle = ink
  ctx.beginPath()
  ctx.moveTo(38, 22)
  ctx.lineTo(119, 76)
  ctx.quadraticCurveTo(163, 64, 207, 76)
  ctx.lineTo(288, 22)
  ctx.lineTo(301, 185)
  ctx.quadraticCurveTo(309, 248, 247, 283)
  ctx.quadraticCurveTo(295, 370, 268, 491)
  ctx.quadraticCurveTo(319, 519, 279, 569)
  ctx.lineTo(47, 569)
  ctx.quadraticCurveTo(7, 519, 58, 491)
  ctx.quadraticCurveTo(31, 370, 79, 283)
  ctx.quadraticCurveTo(17, 248, 25, 185)
  ctx.closePath()
  ctx.stroke()
  ctx.fill()
  for (const x of [98, 228]) {
    ctx.fillStyle = gold
    ctx.beginPath()
    ctx.ellipse(x, 176, 29, 34, 0, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = ink
    ctx.fillRect(x - 6, 153, 12, 46)
  }
  ctx.fillStyle = red
  ctx.fillRect(153, 210, 20, 12)
  ctx.fillRect(59, 274, 208, 39)
  ctx.fillRect(211, 310, 42, 58)
  ctx.fillStyle = ivory
  ctx.fillRect(40, 344, 246, 141)
  ctx.fillStyle = red
  ctx.fillRect(46, 354, 234, 137)
  ctx.fillStyle = gold
  ctx.fillRect(154, 354, 10, 137)
  ctx.fillStyle = ivory
  ctx.font = 'bold 58px serif'
  ctx.fillText('漫', 100, 443)
  ctx.fillText('画', 221, 443)
  ctx.restore()
}

function artwork(ctx: CanvasRenderingContext2D, title: string, image?: HTMLImageElement) {
  ctx.clearRect(0, 0, 1024, 768)
  ctx.textAlign = 'center'
  function tile(rect: Rect, draw: () => void) {
    ctx.save()
    ctx.translate(rect.x, rect.y)
    ctx.beginPath()
    ctx.rect(0, 0, rect.w, rect.h)
    ctx.clip()
    draw()
    ctx.restore()
  }
  tile(tiles.sign, () => {
    ctx.fillStyle = ink
    ctx.fillRect(0, 0, 1012, 144)
    ctx.fillStyle = red
    ctx.fillRect(12, 12, 120, 120)
    ctx.fillStyle = ivory
    ctx.font = 'bold 84px serif'
    ctx.fillText('漫', 72, 100)
    ctx.font = 'bold 94px Georgia, serif'
    ctx.fillText('MangaPilot', 415, 100, 505)
    ctx.fillStyle = gold
    ctx.font = 'bold 42px sans-serif'
    ctx.fillText('コミック専門店', 841, 90, 289)
  })
  tile(tiles.poster, () => {
    ctx.fillStyle = ivory
    ctx.fillRect(0, 0, 392, 596)
    ctx.fillStyle = red
    ctx.fillRect(10, 10, 372, 56)
    ctx.fillStyle = ivory
    ctx.font = 'bold 34px sans-serif'
    ctx.fillText(title ? '店長のおすすめ' : 'MangaPilot', 196, 51)
    ctx.fillStyle = ink
    ctx.fillRect(10, 73, 372, 450)
    if (image) {
      const fit = Math.min(372 / image.naturalWidth, 450 / image.naturalHeight)
      const w = image.naturalWidth * fit
      const h = image.naturalHeight * fit
      ctx.drawImage(image, 196 - w / 2, 298 - h / 2, w, h)
    } else {
      ctx.save()
      ctx.translate(70, 74)
      ctx.scale(0.76, 0.76)
      mascot(ctx)
      ctx.restore()
    }
    ctx.font = 'bold 33px serif'
    ctx.fillText(title || '物語に、出会う。', 196, 570, 354)
    ctx.fillStyle = '#e4c692'
    for (const x of [14, 314]) ctx.fillRect(x, 0, 64, 15)
  })
  tile(tiles.sketch, () => {
    ctx.fillStyle = gold
    ctx.fillRect(0, 0, 270, 270)
    ctx.fillStyle = ivory
    ctx.fillRect(6, 6, 258, 258)
    ctx.fillStyle = ink
    ctx.font = 'bold 64px serif'
    ctx.fillText('本日も', 128, 106)
    ctx.fillText('読書日和', 132, 183, 224)
    ctx.fillStyle = red
    ctx.fillRect(199, 199, 48, 48)
    ctx.fillStyle = ivory
    ctx.font = 'bold 32px serif'
    ctx.fillText('蔵', 223, 235)
  })
  // 两格黑白分镜：路灯下的夜路与猫眼特写。夹子、卷角和投影直接印入图集。
  tile(tiles.strip, () => {
    ctx.fillStyle = '#583f34'
    ctx.fillRect(6, 12, 264, 170)
    ctx.fillStyle = '#fffdf6'
    ctx.fillRect(0, 6, 264, 170)
    ctx.fillStyle = '#222'
    ctx.fillRect(10, 18, 145, 144)
    ctx.fillRect(162, 18, 92, 144)
    ctx.fillStyle = '#fff'
    for (let i = 0; i < 11; i++) ctx.fillRect(16, 30 + i * 9, 42 + ((i * 13) % 38), 2)
    ctx.fillRect(96, 43, 4, 96)
    ctx.fillRect(96, 43, 32, 4)
    ctx.beginPath()
    ctx.moveTo(119, 50)
    ctx.lineTo(142, 148)
    ctx.lineTo(68, 148)
    ctx.fill()
    for (const x of [188, 229]) {
      ctx.beginPath()
      ctx.ellipse(x, 96, 16, 23, 0, 0, Math.PI * 2)
      ctx.fill()
      ctx.fillStyle = '#222'
      ctx.fillRect(x - 3, 76, 6, 40)
      ctx.fillStyle = '#fff'
    }
    ctx.fillStyle = '#a6a49c'
    ctx.fillRect(112, 0, 40, 15)
    ctx.beginPath()
    ctx.moveTo(264, 144)
    ctx.lineTo(264, 176)
    ctx.lineTo(232, 176)
    ctx.fill()
  })
  tile(tiles.cat, () => mascot(ctx))
  tile(tiles.base, () => {
    ctx.fillStyle = ink
    ctx.strokeStyle = '#c6d6dc'
    ctx.lineWidth = 8
    ctx.beginPath()
    ctx.ellipse(135, 55, 127, 48, 0, 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()
  })
}

/** 后墙空位补印。单张图集、单次绘制，鼠标直接穿过装饰命中原有编辑墙。 */
export function addPosters(
  root: THREE.Group,
  slots: BookSlot[],
  pinIds: ReadonlySet<string>,
  quality: Quality,
  wall: HTMLCanvasElement,
  covers: CoverCache,
  invalidate: () => void,
) {
  const picks = slots.filter(slot => pinIds.has(slot.book.id))
  const book = (picks.find(slot => slot.book.coverUrl) ?? picks[0])?.book
  const canvas = document.createElement('canvas')
  const scale = quality === 'low' ? 0.5 : quality === 'high' ? 1.5 : 1
  canvas.width = 1024 * scale
  canvas.height = 768 * scale
  const ctx = canvas.getContext('2d')!
  ctx.scale(scale, scale)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  const material = new THREE.MeshBasicMaterial({ map: texture, alphaTest: 0.48, color: 0xeee6d8 })
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material)
  mesh.name = 'bookstore-posters'
  mesh.raycast = () => {}
  root.add(mesh)
  let cancel: (() => void) | undefined
  let disposed = false
  let version = 0

  function refreshWall() {
    if (disposed) return
    cancel?.()
    cancel = undefined
    const generation = ++version
    const positions: number[] = []
    const uvs: number[] = []
    const indices: number[] = []
    const occupied = [...(layouts.get(wall) ?? [])]
    const unit = wallSize.width / width
    function face(tile: Rect, x: number, y: number, z: number, w: number, h: number, flat = false) {
      const index = positions.length / 3
      for (const b of [0, 1]) {
        for (const a of [0, 1]) {
          const dy = (0.5 - b) * h
          positions.push(x + (a - 0.5) * w, flat ? y : y + dy, flat ? z - dy : z)
          uvs.push((tile.x + a * tile.w) / 1024, 1 - (tile.y + b * tile.h) / 768)
        }
      }
      indices.push(index, index + 2, index + 1, index + 1, index + 2, index + 3)
    }
    function free(x: number, y: number, w: number, h: number, gap: number) {
      return occupied.every(
        r => x + w + gap <= r.x || x >= r.x + r.w + gap || y + h + gap <= r.y || y >= r.y + r.h + gap,
      )
    }
    function hang(tile: Rect, w: number, top: number, centers: number[]) {
      const h = (w * tile.h) / tile.w
      for (const center of centers) {
        const x = center - w / 2
        if (!free(x, top, w, h, 12)) continue
        occupied.push({ x, y: top, w, h })
        face(
          tile,
          (center - width / 2) * unit,
          store.height - (top + h / 2) * unit,
          store.backZ + 0.014,
          w * unit,
          h * unit,
        )
        return true
      }
      return false
    }

    hang(tiles.sign, 824, 121, [1024, 530, 1518])
    // 默认三张墙贴占据视觉中心时，将精选缩成店招旁的迷你海报。
    const featured =
      hang(tiles.poster, 430, 282, [1024, 470, 1578]) ||
      hang(tiles.poster, 258, 360, [700, 1348]) ||
      hang(tiles.poster, 140, 96, [475, 1573])
    if (quality !== 'low') {
      if (!hang(tiles.sketch, 249, 398, [473, 1575, 1024])) hang(tiles.sketch, 132, 104, [1580, 460])
      if (!hang(tiles.strip, 304, 707, [510, 1538])) hang(tiles.strip, 208, 55, [1770, 278])
    }
    // 立牌靠墙内收，避开两侧柜体和左后方盆栽；留足斜视时底座与贴纸间的视差。
    for (const h of [1.39, 0.71]) {
      const halfW = (h * 0.3) / unit
      const center = [1740, 1360, 690, 1024].find(x => free(x - halfW, height - h / unit, halfW * 2, h / unit, 32))
      if (center === undefined) continue
      const x = (center - width / 2) * unit
      face(tiles.cat, x, h * 0.46 + 0.008, store.backZ + 0.22, h * 0.547, h)
      face(tiles.base, x, 0.008, store.backZ + 0.22, h * 0.6, h * 0.23, true)
      break
    }
    mesh.geometry.dispose()
    mesh.geometry = new THREE.BufferGeometry()
    mesh.visible = indices.length > 0
    if (!mesh.visible) return
    mesh.geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
    mesh.geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
    mesh.geometry.setIndex(indices)
    artwork(ctx, book?.title ?? '')
    texture.needsUpdate = true
    if (featured && book?.coverUrl) {
      cancel = covers.request(book.coverUrl, 100, image => {
        if (disposed || generation !== version || !image) return
        artwork(ctx, book.title, image)
        texture.needsUpdate = true
        invalidate()
      })
    }
  }
  refreshWall()
  return {
    refreshWall,
    dispose() {
      if (disposed) return
      disposed = true
      cancel?.()
      mesh.removeFromParent()
      mesh.geometry.dispose()
      material.dispose()
      texture.dispose()
      canvas.width = canvas.height = 0
    },
  }
}
