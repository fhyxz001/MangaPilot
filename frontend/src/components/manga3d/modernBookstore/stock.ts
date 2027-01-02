import * as THREE from 'three'
import type { Quality } from '../shelfState'
import { store, wallShelf, type BookSlot } from './layout'

type Tile = [x: number, y: number, width: number, height: number]
const paper: Tile = [384, 256, 128, 128]
const metal: Tile = [384, 384, 128, 64]
const rail: Tile = [384, 448, 128, 64]
const accents = ['#b54136', '#287d82', '#335780', '#c28429', '#664d88', '#587354', '#c4707d', '#423a42']

// 上半张为同系列深浅两套装帧；下半张为无字风景面陈、书口与五金。留边避免相邻格串色。
function printStock(quality: Quality) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = quality === 'low' ? 256 : 512
  const ctx = canvas.getContext('2d')!
  ctx.scale(canvas.width / 512, canvas.height / 512)
  for (let i = 0; i < 16; i++) {
    const x = i * 32
    const accent = accents[i % 8]
    const ink = i < 8 ? accent : '#fff4dc'
    ctx.fillStyle = i < 8 ? '#fffaf0' : accent
    ctx.fillRect(x, 0, 32, 256)
    ctx.fillStyle = ink
    ctx.fillRect(x, 10, 32, 9)
    ctx.fillRect(x + 11, 32, 10, 41 + (i % 3) * 12)
    ctx.fillRect(x + 13, 108, 6, 21)
    ctx.fillRect(x, 187, 32, 34)
    ctx.fillRect(x + 10, 232, 12, 8)
    ctx.fillStyle = i < 8 ? '#ffedc5' : accent
    ctx.fillRect(x, 193, 32, 3)
    const fold = ctx.createLinearGradient(x, 0, x + 32, 0)
    fold.addColorStop(0, '#24181099')
    fold.addColorStop(0.24, '#ffffff22')
    fold.addColorStop(0.73, '#ffffff00')
    fold.addColorStop(1, '#24181088')
    ctx.fillStyle = fold
    ctx.fillRect(x, 0, 32, 256)
  }
  for (let i = 0; i < 3; i++) {
    const x = i * 128
    ctx.fillStyle = ['#e2c9a1', '#9dcac7', '#dab4b3'][i]
    ctx.fillRect(x, 256, 128, 256)
    ctx.fillStyle = ['#c84c32', '#fff5d3', '#ffdd8d'][i]
    ctx.beginPath()
    ctx.arc(x + 42 + 21 * i, 338, 26, 0, Math.PI * 2)
    ctx.fill()
    for (let j = 0; j < 3; j++) {
      ctx.fillStyle = accents[i * 2 + j]
      ctx.beginPath()
      ctx.moveTo(x, 390 + j * 32)
      ctx.lineTo(x + ((i + j) % 2 ? 36 : 92), 348 + j * 42)
      ctx.lineTo(x + 128, 396 + j * 25)
      ctx.lineTo(x + 128, 512)
      ctx.lineTo(x, 512)
      ctx.fill()
    }
    ctx.fillStyle = '#fff8e8'
    ctx.fillRect(x, 474, 128, 8)
  }
  ctx.fillStyle = '#f0e8d6'
  ctx.fillRect(...paper)
  ctx.fillStyle = '#98856838'
  for (let i = 0; i < 128; i += 5) ctx.fillRect(384, 256 + i, 128, 1)
  ctx.fillStyle = '#667077'
  ctx.fillRect(...metal)
  // 乳白嵌条上烘焙透明夹边的反光，不加透明通道或额外光源。
  ctx.fillStyle = '#d9d8ce'
  ctx.fillRect(...rail)
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(384, 455, 128, 8)
  ctx.fillStyle = '#8f9797'
  ctx.fillRect(384, 498, 128, 7)
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  map.anisotropy = quality === 'low' ? 1 : 4
  return map
}

// 空出实书、用户格、纸箱、盆栽、相框与招财猫。格号从后墙开始，层号从下向上。
function reserved(side: number, bay: number, row: number) {
  if (row === 0) return bay !== 2
  if (bay === 0) return row === 2 || row === 3 || row === 4 || (side > 0 && row === 1)
  if (bay === 1) return row === 2 || row === 3
  return bay === 2 && (row === 2 || row === 4)
}

/** 两侧的背景书籍合成一个静态批次，只依赖本页册数，不持有书目、封面和拾取代理。 */
export function addWallStock(root: THREE.Group, slots: BookSlot[], quality: Quality): () => void {
  if (!slots.length) return () => {}
  const { base, pitch, rows, start, bays, span, depth } = wallShelf
  const positions: number[] = []
  const uvs: number[] = []
  const indices: number[] = []
  const cube = new THREE.BoxGeometry()
  const point = new THREE.Vector3()
  const transform = new THREE.Object3D()
  const { position, uv } = cube.attributes
  const source = cube.getIndex()!
  const fill = Math.min(1, slots.length / 24)

  for (const side of [-1, 1]) {
    for (let bay = 0; bay < bays; bay++) {
      const center = start + (bay + 0.5) * span
      for (let row = 0; row < rows; row++) {
        if (reserved(side, bay, row)) continue
        let seed = Math.imul((side + 2) * 1031 + bay * 149 + row * 71, 0x9e3779b1)
        const random = () => {
          seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
          return seed / 4294967296
        }
        // 小书库留空部分层板，不因切页或同页排序让原有格位的形态跳动。
        if (random() > 0.28 + fill * 0.72) continue
        const floor = base + row * pitch
        // 局部 +Z 朝过道，按柜侧旋转。截去贴背面，只收集可见面，不为单册保留 Mesh。
        function box(tile: Tile, u: number, y: number, inset: number, w: number, h: number, d: number, tilt = 0) {
          transform.position.set(side * (store.width / 2 - depth + inset + d / 2), floor + y, center + side * u)
          transform.rotation.set(0, (-side * Math.PI) / 2, tilt, 'YXZ')
          transform.scale.set(w, h, d)
          transform.updateMatrix()
          const first = positions.length / 3
          for (let face = 0; face < 5; face++) {
            const [x, top, width, height] = face === 4 || tile === metal || tile === rail ? tile : paper
            for (let i = face * 4; i < face * 4 + 4; i++) {
              point.fromBufferAttribute(position, i).applyMatrix4(transform.matrix)
              positions.push(point.x, point.y, point.z)
              uvs.push((x + 2 + uv.getX(i) * (width - 4)) / 512, 1 - (top + 2 + (1 - uv.getY(i)) * (height - 4)) / 512)
            }
          }
          for (let i = 0; i < 30; i++) indices.push(first + source.getX(i))
        }
        const edge = span / 2 - 0.055
        const feature = random()
        const stack = feature < 0.23
        const cover = feature > 0.78
        const end = edge - (stack ? 0.51 : cover ? 0.36 : 0)
        let u = -edge
        const spine = (id: number): Tile => [id * 32, 0, 32, 256]
        while (u + 0.07 < end) {
          const size = 0.36 + random() * 0.107
          const thickness = 0.045 + random() * 0.022
          const run = Math.min(4 + Math.floor(random() * 7), Math.floor((end - u) / thickness))
          const ink = Math.floor(random() * 8) + (random() < 0.25 ? 8 : 0)
          for (let i = 0; i < run; i++) {
            const h = size - random() * 0.01
            const gap = end - u - thickness
            const lean = i === run - 1 && gap < 0.07 ? Math.min(0.095, Math.max(0, gap) / h) : 0
            const inset = 0.048 + random() * 0.023 - (random() < 0.08 ? 0.03 : 0)
            box(
              spine(ink),
              u + (thickness + h * Math.sin(lean)) / 2,
              (h * Math.cos(lean) + thickness * Math.sin(lean)) / 2,
              inset,
              thickness - 0.002,
              h,
              0.29,
              -lean,
            )
            u += thickness + h * Math.sin(lean)
          }
        }
        if (stack) {
          const count = 3 + Math.floor(random() * 4)
          for (let i = 0; i < count; i++) {
            box(
              spine((row + i) % 8),
              edge - 0.23 + random() * 0.012,
              (i + 0.5) * 0.053,
              0.04 + random() * 0.02,
              0.052,
              0.42,
              0.288,
              Math.PI / 2,
            )
          }
        } else if (cover) {
          box([128 * Math.floor(random() * 3), 256, 128, 256], edge - 0.16, 0.226, 0.036, 0.302, 0.452, 0.056)
        }
        if (quality !== 'low') {
          box(metal, end + 0.007, 0.127, 0.043, 0.008, 0.254, 0.216)
          box(rail, -edge + 0.19, -0.02, -0.011, 0.32, 0.029, 0.006)
        }
      }
    }
  }
  cube.dispose()
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  const map = printStock(quality)
  const material = new THREE.MeshStandardMaterial({ map, roughness: 0.86 })
  const stock = new THREE.Mesh(geometry, material)
  stock.name = 'wall-stock'
  stock.raycast = () => {}
  root.add(stock)
  return () => {
    stock.removeFromParent()
    geometry.dispose()
    material.dispose()
    map.dispose()
    map.image.width = map.image.height = 0
  }
}
