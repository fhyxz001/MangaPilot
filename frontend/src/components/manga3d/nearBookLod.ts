import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { groupBookFaces } from './bookMeshes'

/** 三种书体共享印刷材质、原点与尺寸；拾取、书签与腰封不属于任何一级。 */
export type NearBookLevel = 'simple' | 'jacket' | 'close'

interface BookSize {
  w: number
  h: number
  d: number
}

interface BookSurfaces extends BookSize {
  edgeMat: THREE.MeshStandardMaterial
  frontFaceMat: THREE.MeshStandardMaterial
  spineMat: THREE.MeshStandardMaterial
}

export const JACKET_T = 0.0055
export const SPINE_LIP = 0.002
const SPINE_WRAP_T = 0.012

/** 按可见印刷面的投影量分档，不让书脊旁露出的长书口误触发特写。 */
export function createBookProjection() {
  const view = new THREE.Matrix4()
  const mvp = new THREE.Matrix4()
  const box = new THREE.Box3()
  const size = new THREE.Vector2()
  function area() {
    box.applyMatrix4(mvp)
    const width = Math.max(0, Math.min(1, box.max.x) - Math.max(-1, box.min.x))
    const height = Math.max(0, Math.min(1, box.max.y) - Math.max(-1, box.min.y))
    return width * height * 0.25
  }
  return {
    begin(camera: THREE.Camera, renderer: THREE.WebGLRenderer) {
      view.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
      renderer.getSize(size)
    },
    level(
      group: THREE.Group,
      { w, h, d }: BookSize,
      spine: boolean,
      active: boolean,
      low: boolean,
      previous?: NearBookLevel,
    ): NearBookLevel {
      // 书架父组恒为单位矩阵，使用本帧的局部姿态，不依赖上一帧渲染留下的 matrixWorld。
      group.updateMatrix()
      mvp.multiplyMatrices(view, group.matrix)
      box.min.set(-w / 2, 0, -d / 2)
      box.max.set(-w / 2, h, d / 2)
      let fraction = area()
      if (!spine) {
        box.min.set(-w / 2, 0, d / 2)
        box.max.set(w / 2, h, d / 2)
        fraction = Math.max(fraction, area())
      }
      // CSS 像素限制小窗口开销，双阈值防止弹簧回摆或动态 DPR 造成反复切换。
      const pixels = fraction * size.x * size.y
      const close = previous === 'close'
      if (!low && pixels > (close ? 88000 : 110000) && fraction > (close ? 0.055 : 0.07)) return 'close'
      const detailed = previous && previous !== 'simple'
      if (active || (!low && pixels > (detailed ? 18000 : 24000) && fraction > (detailed ? 0.015 : 0.02))) {
        return 'jacket'
      }
      return 'simple'
    },
  }
}

/** 首次达到相应占比才构建。不同等级不共用已重排过面组的几何体。 */
export function buildBookBody(
  level: NearBookLevel,
  { w, h, d, edgeMat, frontFaceMat, spineMat }: BookSurfaces,
  top: THREE.MeshStandardMaterial,
  side: THREE.MeshStandardMaterial,
  rim: THREE.MeshStandardMaterial,
) {
  const group = new THREE.Group()
  group.position.y = h / 2
  const geometries: THREE.BoxGeometry[] = []
  function add(geometry: THREE.BoxGeometry, material: THREE.Material | THREE.Material[], x = 0, z = 0) {
    const mesh = new THREE.Mesh(geometry, material)
    mesh.position.set(x, 0, z)
    mesh.receiveShadow = mesh.castShadow = true
    group.add(mesh)
    if (!geometries.includes(geometry)) geometries.push(geometry)
  }
  if (level === 'simple') {
    const solid = new THREE.BoxGeometry(w + SPINE_LIP, h, d)
    add(solid, groupBookFaces(solid, [top, spineMat, top, top, frontFaceMat, top]), -SPINE_LIP / 2)
  } else {
    const close = level === 'close'
    const segments = close ? 3 : 1
    const board = new RoundedBoxGeometry(w, h, JACKET_T, segments, JACKET_T * 0.45)
    const face = (d - JACKET_T) / 2
    add(board, groupBookFaces(board, [edgeMat, edgeMat, edgeMat, edgeMat, frontFaceMat, edgeMat]), 0, face)
    add(board, edgeMat, 0, -face)
    const wrap = new RoundedBoxGeometry(SPINE_WRAP_T, h, d + 0.001, segments, Math.min(0.006, d * 0.03))
    add(wrap, groupBookFaces(wrap, [rim, spineMat, rim, rim, rim, rim]), (SPINE_WRAP_T - w) / 2 - SPINE_LIP)
    const pages = new THREE.BoxGeometry(w - JACKET_T * 2, h - 0.006, d - JACKET_T * 2)
    add(pages, groupBookFaces(pages, [side, side, top, top, side, side]))
    if (close) {
      // 护封在书口内侧向内折返，特写时可见压在纸芯与前后片之间的两条折边。
      const fold = new RoundedBoxGeometry(0.012, h - 0.008, JACKET_T * 2, 2, 0.004)
      add(fold, edgeMat, w / 2 - 0.005, face - JACKET_T / 2)
      add(fold, edgeMat, w / 2 - 0.005, -face + JACKET_T / 2)
    }
  }
  return {
    group,
    dispose() {
      group.removeFromParent()
      for (const geometry of geometries) geometry.dispose()
    },
  }
}
