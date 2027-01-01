import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import type { Quality } from '../shelfState'
import { store } from './layout'
import type { StoreMaterials } from './materials'

/** 在家具局部坐标系中按材质合批，尺寸不同时仍共享单位立方体。 */
export function boxBatch(parent: THREE.Group, cube: THREE.BoxGeometry, shadows: boolean) {
  const batches = new Map<THREE.Material, THREE.Matrix4[]>()
  return {
    box(material: THREE.Material, w: number, h: number, d: number, x: number, y: number, z: number) {
      const matrices = batches.get(material) ?? []
      matrices.push(new THREE.Matrix4().makeScale(w, h, d).setPosition(x, y, z))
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

/** 两张展台共享几何和材质，统一交给环境释放。 */
export function addShelves(root: THREE.Group, m: StoreMaterials, quality: Quality, cube: THREE.BoxGeometry) {
  const { island, featured } = store
  const shadows = quality !== 'low'
  const plane = new THREE.PlaneGeometry()
  function footprint(parent: THREE.Group, w: number, d: number, z: number) {
    const shadow = new THREE.Mesh(plane, m.ao)
    shadow.rotation.x = -Math.PI / 2
    shadow.position.set(0, 0.003, z)
    shadow.scale.set(w * 1.26, d * 2.6, 1)
    parent.add(shadow)
  }

  for (const table of [{ ...island, x: 0 }, featured]) {
    const { width: w, depth: d, height: h, x, z } = table
    const group = new THREE.Group()
    group.position.set(x, 0, z)
    root.add(group)
    footprint(group, w, d, 0)
    const { box, build } = boxBatch(group, cube, shadows)
    // 内收踢脚、分扇柜门、哑光金属压边和轻倒角的实木台面。
    box(m.metal, w - 0.31, 0.085, d - 0.29, 0, 0.0425, 0)
    box(m.oak, w - 0.16, h - 0.18, d - 0.2, 0, h / 2 - 0.005, 0)
    const doors = Math.ceil(w / 0.8)
    const span = (w - 0.16) / doors
    for (let i = 0; i < doors; i++) {
      for (const side of [-1, 1]) {
        box(m.wall, span - 0.008, h - 0.18, 0.02, (i - (doors - 1) / 2) * span, h / 2 - 0.005, side * (d / 2 - 0.09))
      }
    }
    box(m.metal, w - 0.12, 0.02, d - 0.12, 0, h - 0.085, 0)
    box(m.strip, w - 0.16, 0.009, 0.012, 0, h - 0.085, d / 2 - 0.055)
    build()
    const top = new THREE.Mesh(new RoundedBoxGeometry(w, 0.075, d, shadows ? 2 : 1, 0.016), m.oak)
    top.position.y = h - 0.0375
    top.castShadow = top.receiveShadow = shadows
    group.add(top)
  }
}
