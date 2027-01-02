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
  overhang?: number
  hasHeadband?: boolean
  hasSlipcase?: boolean
  hasDustJacket?: boolean
  bundleCount?: number
  foreEdgeMat?: THREE.MeshStandardMaterial
  headbandMat?: THREE.MeshStandardMaterial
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
      fastScroll = false,
    ): NearBookLevel {
      // 高速惯性滚动期间暂时切至轻量书体，减速落稳后再升档为清晰细节。
      if (fastScroll) return 'simple'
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

/** 首次达到相应占比才构建；按装帧呈现飘口、堵头布、外盒、多卷分缝及护封折口。 */
export function buildBookBody(
  level: NearBookLevel,
  {
    w,
    h,
    d,
    edgeMat,
    frontFaceMat,
    spineMat,
    overhang = 0,
    hasHeadband = false,
    hasSlipcase = false,
    hasDustJacket = true,
    bundleCount = 1,
    foreEdgeMat,
    headbandMat,
  }: BookSurfaces,
  top: THREE.MeshStandardMaterial,
  side: THREE.MeshStandardMaterial,
  rim: THREE.MeshStandardMaterial,
) {
  const group = new THREE.Group()
  group.position.y = h / 2
  const geometries: THREE.BoxGeometry[] = []
  const pageSide = foreEdgeMat ?? side
  function add(geometry: THREE.BoxGeometry, material: THREE.Material | THREE.Material[], x = 0, y = 0, z = 0) {
    const mesh = new THREE.Mesh(geometry, material)
    mesh.position.set(x, y, z)
    mesh.receiveShadow = mesh.castShadow = true
    group.add(mesh)
    if (!geometries.includes(geometry)) geometries.push(geometry)
  }
  if (level === 'simple') {
    const solid = new THREE.BoxGeometry(w + SPINE_LIP, h, d)
    add(solid, groupBookFaces(solid, [pageSide, spineMat, top, top, frontFaceMat, top]), -SPINE_LIP / 2)
  } else {
    const close = level === 'close'
    const segments = close ? 3 : 1
    const boardT = overhang > 0 ? Math.max(JACKET_T, 0.012) : JACKET_T
    const board = new RoundedBoxGeometry(w, h, boardT, segments, boardT * 0.42)
    const face = (d - boardT) / 2
    add(board, groupBookFaces(board, [edgeMat, edgeMat, edgeMat, edgeMat, frontFaceMat, edgeMat]), 0, 0, face)
    add(board, edgeMat, 0, 0, -face)

    const wrap = new RoundedBoxGeometry(SPINE_WRAP_T, h, d + 0.001, segments, Math.min(0.006, d * 0.03))
    add(wrap, groupBookFaces(wrap, [rim, spineMat, rim, rim, rim, rim]), (SPINE_WRAP_T - w) / 2 - SPINE_LIP)

    const pageW = Math.max(0.02, w - boardT * 2 - overhang)
    const pageH = Math.max(0.04, h - 0.006 - overhang * 2)
    const pageD = Math.max(0.02, d - boardT * 2 - (hasSlipcase ? 0.016 : 0))
    const pages = new THREE.BoxGeometry(pageW, pageH, pageD)
    add(pages, groupBookFaces(pages, [pageSide, side, top, top, side, side]), -overhang / 2)

    // 精装/完全/限定版：书脊上下两端加入花布堵头（headband）
    if (hasHeadband && headbandMat) {
      const band = new THREE.BoxGeometry(0.022, 0.016, Math.max(0.02, pageD * 0.94))
      add(band, headbandMat, -w / 2 + 0.018, pageH / 2 + 0.004)
      add(band, headbandMat, -w / 2 + 0.018, -pageH / 2 - 0.004)
    }

    // 多卷套装：在纸口与前背处加入分册压缝（细暗线）
    if (bundleCount > 1) {
      const seam = new THREE.BoxGeometry(0.006, pageH + 0.004, 0.008)
      for (let i = 1; i < bundleCount; i++) {
        const z = (i / bundleCount - 0.5) * pageD
        add(seam, rim, w / 2 - boardT - 0.004, 0, z)
      }
      const topSeam = new THREE.BoxGeometry(pageW + 0.004, 0.006, 0.008)
      for (let i = 1; i < bundleCount; i++) {
        const z = (i / bundleCount - 0.5) * pageD
        add(topSeam, rim, -overhang / 2, pageH / 2 + 0.002, z)
      }
    }

    // 带外盒的限定版：硬壳滑套顶底外壳（内册从前口微微探出）
    if (hasSlipcase) {
      const cap = new THREE.BoxGeometry(w + 0.024, 0.018, d + 0.024)
      add(cap, edgeMat, -0.008, h / 2 + 0.004)
      add(cap, edgeMat, -0.008, -h / 2 - 0.004)
      const back = new THREE.BoxGeometry(w + 0.024, h + 0.022, 0.014)
      add(back, edgeMat, -0.008, 0, -d / 2 - 0.008)
      const frontLip = new THREE.BoxGeometry(0.028, h + 0.02, 0.014)
      add(frontLip, edgeMat, -w / 2 - 0.006, 0, d / 2 + 0.008)
    }

    // 护封在书口内侧向内折返，特写时可见压在纸芯与前后片之间的两条折边。
    if (close && hasDustJacket) {
      const fold = new RoundedBoxGeometry(0.012, h - 0.008, boardT * 2, 2, 0.004)
      add(fold, edgeMat, w / 2 - 0.005, 0, face - boardT / 2)
      add(fold, edgeMat, w / 2 - 0.005, 0, -face + boardT / 2)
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
