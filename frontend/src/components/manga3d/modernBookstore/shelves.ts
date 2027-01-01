import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import type { Quality } from '../shelfState'
import { store, wallShelf } from './layout'
import type { StoreMaterials } from './materials'

/** 在家具局部坐标系中按材质合批，尺寸不同时仍共享单位立方体。 */
export function boxBatch(parent: THREE.Group, cube: THREE.BoxGeometry, shadows: boolean) {
  const batches = new Map<THREE.Material, THREE.Matrix4[]>()
  return {
    box(material: THREE.Material, w: number, h: number, d: number, x: number, y: number, z: number) {
      const matrices = batches.get(material) ?? []
      const matrix = new THREE.Matrix4().makeScale(w, h, d)
      // 单位立方体先绕 X 转动，让侧柜立柱的木纹沿高度延伸，不拆分材质批次。
      if (h > w && h > d && material instanceof THREE.MeshStandardMaterial && material.map) {
        matrix.multiply(new THREE.Matrix4().makeRotationX(Math.PI / 2))
      }
      matrices.push(matrix.setPosition(x, y, z))
      batches.set(material, matrices)
    },
    build() {
      for (const [material, matrices] of batches) {
        const mesh = new THREE.InstancedMesh(cube, material, matrices.length)
        matrices.forEach((matrix, index) => mesh.setMatrixAt(index, matrix))
        mesh.receiveShadow = shadows
        mesh.castShadow = shadows && !(material instanceof THREE.MeshBasicMaterial)
        parent.add(mesh)
      }
    },
  }
}

/** 侧柜按材质合批，层板前缘留出一条暖光灯槽。 */
function addWallShelves(root: THREE.Group, m: StoreMaterials, cube: THREE.BoxGeometry) {
  const { start, bays, span, rows, pitch, base, depth } = wallShelf
  const length = bays * span
  const center = start + length / 2
  const height = base + rows * pitch
  const shelves = new THREE.Group()
  shelves.userData.region = 'spine'
  root.add(shelves)
  const { box, build } = boxBatch(shelves, cube, false)
  for (const side of [-1, 1]) {
    const x = side * (store.width / 2 - depth / 2)
    box(m.lining, 0.025, rows * pitch, length, side * (store.width / 2 - 0.014), base + (rows * pitch) / 2, center)
    box(m.oak, depth - 0.04, base, length, x, base / 2, center)
    for (let i = 0; i <= bays; i++) {
      box(m.oak, depth, height, 0.045, x, height / 2, start + i * span)
    }
    for (let row = 0; row <= rows; row++) {
      const y = base + row * pitch
      box(m.oak, depth + 0.012, 0.04, length + 0.045, x, y - 0.02, center)
      if (row) box(m.strip, 0.012, 0.008, length, x - side * (depth / 2 - 0.018), y - 0.044, center)
    }
  }
  build()
}

// 用一组低面数叶片给后墙角落添一盆绿植，花盆沿用柜门的哑光陶白材质。
function addPlanter(root: THREE.Group, m: StoreMaterials) {
  const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.214, 0.158, 0.37, 16), m.wall)
  pot.position.set(-3.12, 0.185, store.backZ + 0.5)
  root.add(pot)
  const leaf = new THREE.OctahedronGeometry(1)
  leaf.translate(0, 1, 0)
  const foliage = new THREE.InstancedMesh(leaf, m.wall, 18)
  foliage.position.set(pot.position.x, 0.35, pot.position.z)
  const transform = new THREE.Object3D()
  const shades = [0x365642, 0x668154, 0x486847, 0x81915a]
  for (let i = 0; i < foliage.count; i++) {
    const layer = i % 6
    transform.rotation.set(0.29 + layer * 0.18, i * 2.4, 0, 'YXZ')
    transform.scale.set(0.075, 0.39 - layer * 0.035, 0.018)
    transform.updateMatrix()
    foliage.setMatrixAt(i, transform.matrix)
    foliage.setColorAt(i, new THREE.Color(shades[i % shades.length]))
  }
  root.add(foliage)
}

/** 两张展台与侧柜共享几何和材质，统一交给环境释放。 */
export function addShelves(root: THREE.Group, m: StoreMaterials, quality: Quality, cube: THREE.BoxGeometry) {
  addWallShelves(root, m, cube)
  addPlanter(root, m)
  const { island, featured } = store
  const shadows = quality !== 'low'
  const tag = new THREE.PlaneGeometry(0.76, 0.154)

  for (const table of [island, featured]) {
    const { width: w, depth: d, height: h, x, z } = table
    const group = new THREE.Group()
    group.userData.region = table === island ? 'island' : 'featured'
    group.position.set(x, 0, z)
    root.add(group)
    const { box, build } = boxBatch(group, cube, shadows)
    // 内收踢脚、分扇柜门、哑光金属压边和轻倒角的实木台面。
    box(m.metal, w - 0.31, 0.085, d - 0.29, 0, 0.0425, 0)
    box(m.oak, w - 0.16, h - 0.18, d - 0.2, 0, h / 2 - 0.005, 0)
    const doors = Math.ceil(w / 0.8)
    const span = (w - 0.16) / doors
    for (let i = 0; i < doors; i++) {
      const doorX = (i - (doors - 1) / 2) * span
      box(m.metal, 0.135, 0.014, 0.023, doorX, h - 0.171, d / 2 - 0.073)
      for (const side of [-1, 1]) {
        box(m.wall, span - 0.008, h - 0.18, 0.02, doorX, h / 2 - 0.005, side * (d / 2 - 0.09))
      }
    }
    box(m.metal, w - 0.12, 0.02, d - 0.12, 0, h - 0.085, 0)
    box(m.strip, w - 0.16, 0.009, 0.012, 0, h - 0.085, d / 2 - 0.055)
    if (table === featured) {
      // 立式漫画后方的通长书挡，正面保留封面和悬停抽出的空间。
      box(m.metal, w - 0.16, 0.014, 0.15, 0, h + 0.007, -0.144)
      box(m.oak, w - 0.16, 0.14, 0.022, 0, h + 0.07, -0.079)
    }
    const sign = new THREE.Mesh(tag, table === island ? m.islandTag : m.featuredTag)
    sign.position.set(0, h * 0.5 - 0.025, d / 2 - 0.052)
    box(m.metal, 0.775, 0.168, 0.025, 0, sign.position.y, d / 2 - 0.066)
    group.add(sign)
    build()
    const surface = new RoundedBoxGeometry(w, 0.075, d, shadows ? 2 : 1, 0.016)
    // 从上方投影木皮，薄侧边只取边缘木纹，避免接触阴影复制到立面。
    const { position, uv } = surface.attributes
    for (let i = 0; i < position.count; i++) {
      uv.setXY(i, 0.5 + position.getX(i) / w, 0.5 - position.getZ(i) / d)
    }
    const top = new THREE.Mesh(surface, table === island ? m.island : m.featured)
    top.position.y = h - 0.0375
    top.castShadow = top.receiveShadow = shadows
    group.add(top)
  }
}
