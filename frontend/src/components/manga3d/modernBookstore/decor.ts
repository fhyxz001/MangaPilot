import * as THREE from 'three'
import { resolveQuality, type Quality } from '../shelfState'
import { store, wallShelf, type BookSlot } from './layout'

type Tile = [x: number, y: number, width: number, height: number]
const atlasWidth = 1024
const atlasHeight = 768
const paper = '#fff2d4'
const ink = '#303c39'
const red = '#bb4732'
const green = '#386254'

// 所有纸品、装饰和箱体共用一张带留边的图集；不引入新的图片请求。
function printAtlas(quality: Quality, slots: BookSlot[], pinIds: ReadonlySet<string>) {
  const level = resolveQuality(quality)
  const scale = { low: 0.5, standard: 1, high: 1.5 }[level]
  const canvas = document.createElement('canvas')
  canvas.width = atlasWidth * scale
  canvas.height = atlasHeight * scale
  const ctx = canvas.getContext('2d')!
  ctx.scale(scale, scale)
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  function tile(x: number, y: number, w: number, h: number, paint: () => void): Tile {
    ctx.save()
    ctx.translate(x, y)
    ctx.beginPath()
    ctx.rect(0, 0, w, h)
    ctx.clip()
    paint()
    ctx.restore()
    return [x, y, w, h]
  }
  function rect(color: string, x: number, y: number, w: number, h: number) {
    ctx.fillStyle = color
    ctx.fillRect(x, y, w, h)
  }
  function disc(color: string, x: number, y: number, r: number) {
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.arc(x, y, r, 0, 2 * Math.PI)
    ctx.fill()
  }
  function text(value: string, x: number, y: number, color: string, font: string, max: number) {
    ctx.fillStyle = color
    ctx.font = font
    ctx.fillText(value, x, y, max)
  }
  const cards = (['island', 'featured'] as const).map((region, i) => {
    const candidates = slots.filter(slot => slot.region === region)
    const choice = candidates.find(slot => pinIds.has(slot.book.id)) ?? candidates[0]
    if (!choice) return null
    const { book } = choice
    const accent = i ? red : green
    const chars = Array.from(book.title)
    const title = chars.length > 16 ? chars.slice(0, 15).join('') + '…' : book.title
    return tile(i * 512, 0, 512, 256, () => {
      rect(accent, 6, 22, 500, 228)
      rect(paper, 12, 28, 488, 216)
      rect('#e5c585c7', 193, 4, 126, 36)
      rect(accent, 30, 49, 452, 46)
      text(pinIds.has(book.id) ? '★  店 主 推 荐  /  PICK UP' : '★  今 日 选 书  /  STAFF PICK', 256, 73, paper, 'bold 27px serif', 428)
      ctx.rotate(-0.024)
      rect('#ffd077b0', 32, 151, 436, 18)
      text(title, 251, 144, ink, 'bold 46px KaiTi, STKaiti, serif', 436)
      text(book.author || book.volumeLabel, 251, 210, accent, 'bold 26px KaiTi, STKaiti, serif', 415)
    })
  })
  const plant = tile(0, 256, 192, 224, () => {
    for (let i = 0; i < 11; i++) {
      ctx.save()
      ctx.translate(96, 155)
      ctx.rotate((i - 5) * 0.24)
      const reach = 121 - Math.abs(i - 5) * 11 + (i % 2) * 9
      rect(green, -2, -reach, 4, reach)
      ctx.fillStyle = ['#345d49', '#81944d', '#648257'][i % 3]
      ctx.beginPath()
      ctx.ellipse(0, -reach + 12, 13, 31, 0.15, 0, Math.PI * 2)
      ctx.fill()
      ctx.restore()
    }
    rect('#a06248', 52, 150, 88, 70)
    rect('#cd8261', 52, 150, 67, 66)
    rect('#e29c78', 46, 144, 100, 16)
  })
  const frame = tile(192, 256, 192, 224, () => {
    rect('#513b30', 4, 4, 184, 216)
    rect(paper, 13, 13, 166, 198)
    rect('#aac7c1', 22, 22, 148, 148)
    disc('#ffe7a0', 118, 68, 30)
    for (const [x, y, color] of [[22, 150, green], [149, 171, ink]] as const) {
      ctx.fillStyle = color
      ctx.beginPath()
      ctx.arc(x, y, 74, Math.PI, 2 * Math.PI)
      ctx.fill()
    }
    rect(paper, 13, 13, 9, 198)
    rect(paper, 170, 13, 9, 198)
    rect('#513b30', 0, 4, 13, 216)
    rect('#513b30', 179, 4, 13, 216)
    text('山 と 海', 96, 192, ink, 'bold 20px serif', 138)
  })
  const cat = tile(384, 256, 192, 224, () => {
    rect(red, 12, 201, 168, 18)
    disc('#dcc7a6', 104, 144, 62)
    disc(paper, 99, 144, 58)
    for (const x of [63, 139]) {
      ctx.fillStyle = paper
      ctx.beginPath()
      ctx.moveTo(x - 22, 62)
      ctx.lineTo(x, 6)
      ctx.lineTo(x + 22, 62)
      ctx.fill()
      disc('#e39278', x, 42, 8)
    }
    disc(paper, 101, 72, 55)
    for (const x of [80, 122]) disc(ink, x, 70, 5)
    disc(red, 101, 84, 4)
    rect(red, 56, 115, 90, 11)
    disc('#df9a3b', 101, 153, 26)
    text('福', 101, 155, red, 'bold 30px serif', 40)
    rect(paper, 18, 70, 30, 86)
    disc(paper, 33, 66, 15)
    rect(red, 18, 91, 30, 7)
  })
  const box = tile(576, 256, 288, 224, () => {
    rect('#bd9262', 0, 0, 288, 224)
    rect('#936a44', 0, 28, 288, 10)
    rect('#d1ab78', 0, 0, 288, 27)
    rect('#4c3727', 107, 59, 74, 18)
    rect(paper, 69, 113, 150, 69)
    text('ARCHIVE', 144, 136, ink, 'bold 23px serif', 138)
    for (let i = 0; i < 34; i++) rect(ink, 78 + i * 4, 154, (i % 3) + 1, 16)
  })
  const flyer = tile(864, 256, 160, 224, () => {
    rect(paper, 4, 4, 152, 216)
    rect(red, 10, 10, 140, 124)
    disc('#ffc86a', 76, 66, 42)
    text('漫', 80, 76, ink, 'bold 74px serif', 124)
    text('MANGA FAIR', 80, 155, ink, 'bold 21px serif', 136)
    for (let i = 0; i < 3; i++) rect('#8b7460', 22, 176 + 10 * i, 116, 4)
  })
  const labels = ['漫画  /  COMICS', '画廊  /  ART', '周边  /  GOODS', '收纳  /  STOCK'].map((name, i) =>
    tile(0, 480 + 72 * i, 384, 72, () => {
      rect(ink, 4, 4, 376, 64)
      rect('#d3a972', 10, 10, 72, 52)
      text(`0${i + 1}`, 46, 38, ink, 'bold 34px Georgia, serif', 60)
      text(name, 228, 38, paper, 'bold 30px sans-serif', 266)
    }),
  )
  // 价格只印在陈列周边的示意价签上，不伪造馆藏价格或上架时间。
  const price = tile(384, 480, 320, 88, () => {
    rect(paper, 4, 4, 312, 80)
    rect(red, 9, 9, 104, 70)
    text('NEW', 61, 45, paper, 'bold italic 35px sans-serif', 98)
    text('招き猫  ¥880', 214, 45, ink, 'bold 28px serif', 186)
  })
  const kraft = tile(704, 480, 32, 32, () => rect('#9c704b', 0, 0, 32, 32))
  const lid = tile(736, 480, 32, 32, () => rect('#d1aa79', 0, 0, 32, 32))
  const steel = tile(768, 480, 32, 32, () => rect('#475550', 0, 0, 32, 32))
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  map.anisotropy = quality === 'low' ? 1 : 4
  return { map, cards, plant, frame, cat, box, flyer, labels, price, kraft, lid, steel }
}

/** 所有装饰只提交一次，不参与投影和拾取；几何体随展厅根节点统一释放。 */
export function addStoreDecor(root: THREE.Group, slots: BookSlot[], pinIds: ReadonlySet<string>, quality: Quality) {
  const art = printAtlas(quality, slots, pinIds)
  const positions: number[] = []
  const uvs: number[] = []
  const indices: number[] = []
  const axis = new THREE.Euler()
  const vertex = new THREE.Vector3()
  function face(tile: Tile, x: number, y: number, z: number, w: number, h: number, yaw = 0, pitch = 0, roll = 0) {
    const [u, v, tw, th] = tile
    const n = positions.length / 3
    axis.set(pitch, yaw, roll, 'YXZ')
    for (const b of [0, 1]) {
      for (const a of [0, 1]) {
        vertex.set((a - 0.5) * w, (0.5 - b) * h, 0).applyEuler(axis)
        positions.push(vertex.x + x, vertex.y + y, vertex.z + z)
        uvs.push((u + 2 + a * (tw - 4)) / atlasWidth, 1 - (v + 2 + b * (th - 4)) / atlasHeight)
      }
    }
    indices.push(n, n + 2, n + 1, n + 1, n + 2, n + 3)
  }
  const { start, span, depth, base, pitch } = wallShelf
  const split = Math.ceil(slots.length / 2)
  for (const side of [-1, 1]) {
    const front = side * (store.width / 2 - depth)
    const yaw = -side * Math.PI / 2
    const center = (bay: number) => start + (bay + 0.5) * span
    const level = (row: number) => base + row * pitch
    function stand(tile: Tile, bay: number, row: number, offset: number, w: number, h: number) {
      face(tile, front + side * 0.115, level(row) + h / 2, center(bay) + offset, w, h, yaw)
    }
    // 靠后墙首格第 4 层及第二格第 3 层留给用户；只在有真实书的首格放书挡。
    const count = side < 0 ? split : slots.length - split
    if (count) {
      for (const dir of [-1, 1]) {
        const z = center(0) + dir * (count * 0.079 / 2 + 0.055)
        face(art.steel, front + side * 0.18, level(2) + 0.134, z, 0.24, 0.268, dir > 0 ? 0 : Math.PI)
        face(art.steel, front + side * 0.18, level(2) + 0.002, z + dir * 0.048, 0.24, 0.096, yaw, -Math.PI / 2)
      }
    }
    stand(art.plant, 0, side < 0 ? 4 : 1, side * 0.32, 0.36, 0.42)
    stand(art.frame, 1, 3, -side * 0.22, 0.37, 0.43)
    stand(art.flyer, 1, 3, side * 0.18, 0.19, 0.27)
    stand(art.cat, 2, 2, 0.12, 0.29, 0.34)
    stand(art.plant, 2, 4, -0.24, 0.28, 0.33)
    face(art.price, front - side * 0.013, level(2) - 0.036, center(2) + 0.12, 0.28, 0.077, yaw)
    for (const [bay, offset] of [[0, -0.33], [1, 0.25], [3, -0.31], [3, 0.21]]) {
      const z = center(bay) + offset * side
      const y = level(0)
      face(art.box, front + side * 0.04, y + 0.17, z, 0.44, 0.34, yaw)
      face(art.lid, front + side * 0.19, y + 0.34, z, 0.44, 0.3, yaw, -Math.PI / 2)
      for (const dir of [-1, 1]) face(art.kraft, front + side * 0.19, y + 0.17, z + dir * 0.22, 0.3, 0.34, dir > 0 ? 0 : Math.PI)
    }
    art.labels.forEach((tile, bay) => face(tile, front - side * 0.016, level(4) - 0.033, center(bay), 0.5, 0.095, yaw))
  }
  // 夹在前沿而非占用台面，俯视时也不遮挡封面。
  art.cards.forEach((tile, i) => {
    if (!tile) return
    const table = i ? store.featured : store.island
    const sign = i ? -1 : 1
    face(tile, table.x + sign * 0.89, table.height - 0.144, table.z + table.depth / 2 + 0.04, 0.51, 0.255, 0, -0.28, sign * 0.04)
  })
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
  geometry.setIndex(indices)
  const material = new THREE.MeshBasicMaterial({ map: art.map, alphaTest: 0.48, side: THREE.DoubleSide })
  const decor = new THREE.Mesh(geometry, material)
  decor.raycast = () => {}
  root.add(decor)
  return () => {
    material.dispose()
    art.map.dispose()
  }
}
