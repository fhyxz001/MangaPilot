import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { Quality } from '../shelfState'
import type { BookSlot } from './layout'

/** 纵向重复一册的纸边、压痕和护封细线。书堆始终是一个盒子，即使拿起顶册也不重建。 */
function pageEdges() {
  const pixels = new Uint8Array(32 * 4)
  for (let i = 0; i < 32; i++) {
    const shade = i === 0 ? 78 : i === 1 || i === 31 ? 165 : i % 4 === 1 ? 232 : 255
    pixels.set([shade, shade, shade, 255], i * 4)
  }
  const map = new THREE.DataTexture(pixels, 1, 32)
  map.wrapT = THREE.RepeatWrapping
  map.magFilter = THREE.LinearFilter
  map.minFilter = THREE.LinearMipmapLinearFilter
  map.generateMipmaps = true
  map.needsUpdate = true
  return map
}

/** 下层纸边和支架合为一批，非节能档再合一批透光挡板。全部仅供陈列，不加入选书代理。 */
export function addPiles(root: THREE.Group, slots: BookSlot[], quality: Quality): () => void {
  const solids: THREE.BoxGeometry[] = []
  const acrylic: THREE.BoxGeometry[] = []
  const group = new THREE.Group()
  group.name = 'display-piles'
  const rim = new THREE.Color(0xb1cbcf)
  const paper = new THREE.Color(0xfaf0da)
  const glass = new THREE.Color(0xc4e3ed)
  for (const slot of slots) {
    const {
      position: [x, y, z],
      width,
      height,
      depth,
      rotationY,
      pile,
    } = slot
    const flat = slot.style === 'flat'
    const bottom = y - (flat ? depth : height) / 2
    const yaw = pile?.rotationY ?? rotationY
    const cover = pile ? new THREE.Color(slot.book.bgPrimary ?? 0x455567) : paper
    // 所有坐标相对真实顶册底面，先局部倾斜再跟随书位朝向；几何合并后不再逐帧更新。
    function part(w: number, h: number, d: number, dy: number, dz: number, tint: THREE.Color, tilt = 0) {
      const box = new THREE.BoxGeometry(w, h, d)
      const { uv, position } = box.attributes
      const colors = new THREE.BufferAttribute(new Float32Array(position.count * 3), 3)
      for (let i = 0; i < position.count; i++) {
        const face = Math.floor(i / 4)
        const ink = pile && (face === 1 || face === 2) ? cover : tint
        colors.setXYZ(i, ink.r, ink.g, ink.b)
        uv.setY(i, pile && face !== 2 && face !== 3 ? uv.getY(i) * (pile.copies - 1) : 0.515625)
      }
      box.setAttribute('color', colors)
      box.rotateX(tilt).translate(0, dy, dz).rotateY(yaw).translate(x, bottom, z)
      if (tint === glass) acrylic.push(box)
      else solids.push(box)
    }
    if (flat) {
      if (pile) part(width, pile.height, height, -pile.height / 2, 0, paper)
      continue
    }

    // 书托跨在后侧木挡上方，前方给悬停抽出预留 0.048 的行程。
    const stand = width * 0.68
    const lip = depth / 2 + 0.06
    const back = -depth / 2 - 0.024
    part(stand, 0.005, 0.005, 0.021, lip, rim)
    part(stand, 0.006, 0.05, 0.142, back - 0.022, rim)
    part(stand, 0.005, 0.005, 0.265, back + 0.018, rim)
    if (quality === 'low') {
      part(stand, 0.018, 0.003, 0.009, lip, rim)
      part(0.04, 0.127, 0.004, 0.203, back, rim, 0.29)
    } else {
      part(stand, 0.02, 0.003, 0.01, lip, glass)
      part(stand, 0.13, 0.004, 0.203, back, glass, 0.29)
    }
  }

  const meshes: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>[] = []
  function batch(parts: THREE.BoxGeometry[], transparent: boolean) {
    if (!parts.length) return
    const geometry = mergeGeometries(parts)
    for (const part of parts) part.dispose()
    const material = new THREE.MeshStandardMaterial({
      vertexColors: true,
      map: transparent ? null : pageEdges(),
      roughness: transparent ? 0.2 : 0.8,
      transparent,
      opacity: transparent ? 0.27 : 1,
      depthWrite: !transparent,
    })
    const mesh = new THREE.Mesh(geometry, material)
    mesh.raycast = () => {}
    mesh.castShadow = mesh.receiveShadow = !transparent && quality !== 'low'
    group.add(mesh)
    meshes.push(mesh)
  }
  batch(solids, false)
  batch(acrylic, true)
  if (meshes.length) root.add(group)
  return () => {
    group.removeFromParent()
    for (const mesh of meshes) {
      mesh.geometry.dispose()
      mesh.material.map?.dispose()
      mesh.material.dispose()
    }
    group.clear()
    meshes.length = 0
  }
}
