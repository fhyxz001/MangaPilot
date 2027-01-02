import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { BookSlot } from './layout'

const columns = 6
const cell = 128
const height = 144

/** 一页共用一张图。展台和墙柜各一批；只改索引切换可见书，不重建几何。 */
export function createBookAtlas(scene: THREE.Scene, slots: BookSlot[]) {
  const canvas = document.createElement('canvas')
  canvas.width = columns * cell
  canvas.height = Math.max(1, Math.ceil(slots.length / columns)) * height
  const ctx = canvas.getContext('2d')!
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  // 与 books.ts 高清书衣材质保持相近粗糙度与反射强度，避免缩放跨越 LOD 阈值时发生亮度/反光闪烁。
  const material = new THREE.MeshStandardMaterial({ map, roughness: 0.48, metalness: 0.04, envMapIntensity: 0.65 })

  function paint(index: number, front?: HTMLCanvasElement, spine?: HTMLCanvasElement) {
    const { book } = slots[index]
    const x = (index % columns) * cell
    const y = Math.floor(index / columns) * height
    ctx.fillStyle = '#f4efe4'
    ctx.fillRect(x, y, cell, height)
    ctx.fillStyle = book.bgPrimary
    ctx.fillRect(x, y, 116, height)
    ctx.fillStyle = book.accent
    ctx.fillRect(x, y + 109, 116, 17)
    ctx.fillStyle = book.secondaryAccent
    ctx.textAlign = 'center'
    ctx.font = 'bold 12px serif'
    ctx.fillText(book.title, x + 48, y + 32, 84)
    Array.from(book.title)
      .slice(0, 7)
      .forEach((char, i) => ctx.fillText(char, x + 106, y + 17 + i * 14, 12))
    if (front) ctx.drawImage(front, x, y, 96, height)
    if (spine) ctx.drawImage(spine, x + 96, y, 20, height)
    map.needsUpdate = true
  }
  slots.forEach((_, index) => paint(index))

  function batch(wall: boolean) {
    const boxes = slots.map((_, index) => {
      const box = new THREE.BoxGeometry()
      const uv = box.attributes.uv
      for (let i = 0; i < uv.count; i++) {
        const face = Math.floor(i / 4)
        const spine = face === (wall ? 4 : 1)
        const front = !wall && face === 4
        // 格间内缩避免 mip 采样把相邻书名带进纸边。
        const x = (index % columns) * cell + (spine ? 98 : front ? 2 : 122)
        const y = Math.floor(index / columns) * height + 2
        uv.setXY(
          i,
          (x + uv.getX(i) * (spine ? 16 : front ? 92 : 0)) / canvas.width,
          1 - (y + (1 - uv.getY(i)) * (height - 4)) / canvas.height,
        )
      }
      return box
    })
    const geometry = boxes.length ? mergeGeometries(boxes) : new THREE.BoxGeometry()
    for (const box of boxes) box.dispose()
    const mesh = new THREE.Mesh(geometry, material)
    mesh.raycast = () => {}
    mesh.receiveShadow = !wall
    mesh.castShadow = !wall
    mesh.frustumCulled = false
    scene.add(mesh)
    const indices = geometry.getIndex()!
    const source = indices.array.slice()
    const positions = geometry.attributes.position
    const base = positions.clone()
    const point = new THREE.Vector3()
    const transforms = slots.map(() => new THREE.Matrix4())
    const active = new Set<number>()
    let dirty = true
    return {
      set(index: number, proxy: THREE.Mesh, enabled: boolean) {
        if (active.has(index) !== enabled) {
          if (enabled) active.add(index)
          else active.delete(index)
          dirty = true
        }
        // 法线只随目录重排改变，悬停只平移顶点。
        if (!enabled || transforms[index].equals(proxy.matrixWorld)) return
        const first = transforms[index].equals(identity)
        transforms[index].copy(proxy.matrixWorld)
        const normal = geometry.attributes.normal
        const normalMatrix = first ? new THREE.Matrix3().getNormalMatrix(proxy.matrixWorld) : null
        for (let i = index * 24; i < (index + 1) * 24; i++) {
          point.fromBufferAttribute(base, i).applyMatrix4(proxy.matrixWorld)
          positions.setXYZ(i, point.x, point.y, point.z)
          if (normalMatrix) {
            point.fromBufferAttribute(normal, i).applyNormalMatrix(normalMatrix)
            normal.setXYZ(i, point.x, point.y, point.z)
          }
        }
        positions.needsUpdate = true
        if (first) normal.needsUpdate = true
      },
      flush() {
        if (!dirty) return
        dirty = false
        let offset = 0
        for (const index of active) {
          indices.array.set(source.subarray(index * 36, index * 36 + 36), offset)
          offset += 36
        }
        indices.needsUpdate = true
        geometry.setDrawRange(0, offset)
        mesh.visible = offset > 0
      },
      dispose() {
        mesh.removeFromParent()
        geometry.dispose()
      },
    }
  }
  const identity = new THREE.Matrix4()
  const display = batch(false)
  const wall = batch(true)
  return {
    paint,
    display,
    wall,
    dispose() {
      display.dispose()
      wall.dispose()
      material.dispose()
      map.dispose()
      canvas.width = canvas.height = 0
    },
  }
}
