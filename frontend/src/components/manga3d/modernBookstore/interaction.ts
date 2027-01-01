import * as THREE from 'three'
import { store, type BookSlot, type DisplayRegion, type Point } from './layout'
import type { ShelfBookData } from '../types'

/** 只在当前来源的内存浏览记录中保留，不写入偏好。 */
export interface StoreView {
  region: DisplayRegion | 'overview'
  yaw: number
  pitch: number
  zoom: number
}

const { island, featured } = store
// 全景以过道为中心；近景正对展台，平铺书从上方看，立式书从正面看。
const views: Record<StoreView['region'], { eye: Point; look: Point; fov: number; halfWidth: number }> = {
  overview: { eye: [0, 2.85, 4.15], look: [0, 1.35, 0.1], fov: 54, halfWidth: 0.92 },
  island: {
    eye: [island.x, 3.65, island.z + 1.9],
    look: [island.x, island.height, island.z + 0.12],
    fov: 44,
    halfWidth: 0.56,
  },
  featured: {
    eye: [featured.x, 2.1, featured.z + 2.85],
    look: [featured.x, featured.height + 0.08, featured.z],
    fov: 54,
    halfWidth: 0.62,
  },
}

function pose(region: StoreView['region'], point?: Point): StoreView {
  const { eye, look } = views[region]
  const delta = new THREE.Vector3(...(point ?? look)).sub(new THREE.Vector3(...eye))
  return {
    region,
    yaw: Math.atan2(-delta.x, -delta.z),
    pitch: Math.atan2(delta.y, Math.hypot(delta.x, delta.z)),
    zoom: point ? 1.75 : 1,
  }
}

interface Controls {
  canvas: HTMLCanvasElement
  camera: THREE.PerspectiveCamera
  targets: THREE.Mesh[]
  scene: THREE.Scene
  invalidate: () => void
  hover: (book: ShelfBookData | null) => void
  select: (book: ShelfBookData, view: StoreView) => void
  openSpine?: (book?: ShelfBookData) => void
  openDisplay?: (region: DisplayRegion) => void
  openWall?: () => void
}

type HitRegion = StoreView['region'] | 'spine' | 'wall'

export function createInteraction({
  canvas,
  camera,
  scene,
  targets,
  invalidate,
  hover,
  select,
  openSpine,
  openDisplay,
  openWall,
}: Controls) {
  const ray = new THREE.Raycaster()
  const cursor = new THREE.Vector2()
  const pointers = new Map<number, THREE.Vector2>()
  const origin = new THREE.Vector2()
  const eye = new THREE.Vector3()
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  let dragged = false
  let hovered: THREE.Mesh | undefined
  let view = pose('overview')
  let yaw = view.yaw,
    pitch = view.pitch,
    fov = 0
  const slot = (mesh: THREE.Mesh) => mesh.userData.slot as BookSlot

  function highlight(hit?: THREE.Mesh | HitRegion) {
    canvas.style.cursor = hit ? 'pointer' : 'grab'
    const mesh = typeof hit === 'string' ? undefined : hit
    if (hovered === mesh) return
    hovered = mesh
    hover(mesh ? slot(mesh).book : null)
    invalidate()
  }

  function navigate(next: StoreView, snap = false) {
    highlight()
    view = { ...next }
    if (snap) {
      eye.set(...views[view.region].eye)
      yaw = view.yaw
      pitch = view.pitch
      fov = 0
    }
    invalidate()
  }

  function focus(id: string) {
    const mesh = targets.find(item => slot(item).book.id === id)
    if (mesh) navigate(pose(slot(mesh).region, slot(mesh).position))
  }

  function update(dt: number) {
    const t = reduced ? 1 : 1 - Math.exp(-dt * 9)
    let moving = false
    function ease(a: number, b: number) {
      if (Math.abs(a - b) < 0.0001 || reduced) return b
      moving = true
      return a + (b - a) * t
    }
    const anchor = views[view.region]
    eye.set(...anchor.eye)
    if (!fov || camera.position.distanceToSquared(eye) < 0.000001 || reduced) camera.position.copy(eye)
    else {
      camera.position.lerp(eye, t)
      moving = true
    }
    yaw = ease(yaw, view.yaw)
    pitch = ease(pitch, view.pitch)
    camera.rotation.set(pitch, yaw, 0, 'YXZ')
    // 按水平视野反推垂直视角，避免竖屏裁掉两侧的书。
    const fit = THREE.MathUtils.radToDeg(2 * Math.atan(anchor.halfWidth / camera.aspect))
    const targetFov = THREE.MathUtils.clamp(Math.max(anchor.fov, fit) / view.zoom, 13, 135)
    fov = fov ? ease(fov, targetFov) : targetFov
    camera.fov = fov
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
    let booksMoved = false
    for (const mesh of targets) {
      const { position, rotationY, style } = slot(mesh)
      const lift = mesh === hovered ? 0.048 : 0
      const out = style === 'flat' ? 0 : lift
      const x = ease(mesh.position.x, position[0] + out * Math.sin(rotationY))
      const y = ease(mesh.position.y, position[1] + (style === 'flat' ? lift : 0))
      const z = ease(mesh.position.z, position[2] + out * Math.cos(rotationY))
      if (x !== mesh.position.x || y !== mesh.position.y || z !== mesh.position.z) {
        mesh.position.set(x, y, z)
        booksMoved = true
      }
    }
    if (moving) invalidate()
    return booksMoved
  }

  function pick(e: PointerEvent) {
    const rect = canvas.getBoundingClientRect()
    cursor.set((2 * (e.clientX - rect.left)) / rect.width - 1, 1 - (2 * (e.clientY - rect.top)) / rect.height)
    ray.setFromCamera(cursor, camera)
    // 只处理最前面的实体，柜门和台面共享父组上的区域标记。
    const first = ray.intersectObjects(scene.children, true)[0]?.object
    if (!first) return
    if (first instanceof THREE.Mesh && first.userData.slot) return first
    return (first.userData.region ?? first.parent?.userData.region) as HitRegion | undefined
  }

  function zoom(factor: number) {
    highlight()
    view.zoom = THREE.MathUtils.clamp(view.zoom * factor, 0.78, 6)
    invalidate()
  }
  function wheel(e: WheelEvent) {
    e.preventDefault()
    zoom(Math.exp(-e.deltaY * (e.deltaMode ? 0.04 : 0.0015)))
  }
  function down(e: PointerEvent) {
    if (e.button !== 0 || pointers.size >= 2) return
    canvas.setPointerCapture(e.pointerId)
    pointers.set(e.pointerId, new THREE.Vector2(e.clientX, e.clientY))
    dragged = pointers.size > 1
    origin.set(e.clientX, e.clientY)
  }
  function move(e: PointerEvent) {
    const point = pointers.get(e.pointerId)
    if (!point) {
      if (!pointers.size && e.pointerType === 'mouse') highlight(pick(e))
      return
    }
    const other = [...pointers.values()].find(p => p !== point)
    if (other) {
      const before = point.distanceTo(other)
      point.set(e.clientX, e.clientY)
      if (before > 1) zoom(point.distanceTo(other) / before)
      return
    }
    if (!dragged && Math.hypot(origin.x - e.clientX, origin.y - e.clientY) < 5) return
    dragged = true
    highlight()
    const scale = (camera.fov * Math.PI) / 180 / Math.max(1, canvas.clientHeight)
    const center = pose(view.region).yaw
    view.yaw = THREE.MathUtils.clamp(view.yaw + (e.clientX - point.x) * scale, center - 1.43, center + 1.43)
    view.pitch = THREE.MathUtils.clamp(view.pitch + (e.clientY - point.y) * scale, -1.55, 0.74)
    point.set(e.clientX, e.clientY)
    invalidate()
  }
  function end(e: PointerEvent) {
    if (!pointers.delete(e.pointerId)) return
    if (canvas.hasPointerCapture(e.pointerId)) canvas.releasePointerCapture(e.pointerId)
    highlight()
    if (e.type !== 'pointerup' || dragged || Math.hypot(origin.x - e.clientX, origin.y - e.clientY) >= 5) return
    const hit = pick(e)
    if (hit === 'spine') openSpine?.()
    else if (hit === 'wall') openWall?.()
    else if ((hit === 'island' || hit === 'featured') && openDisplay) openDisplay(hit)
    else if (typeof hit === 'string') navigate(pose(hit))
    else if (hit?.userData.wallBook) openSpine?.(slot(hit).book)
    else if (hit) select(slot(hit).book, { ...view })
  }

  const listeners = new AbortController()
  const { signal } = listeners
  canvas.addEventListener('pointerdown', down, { signal })
  canvas.addEventListener('pointermove', move, { signal })
  canvas.addEventListener('pointerup', end, { signal })
  canvas.addEventListener('pointercancel', end, { signal })
  canvas.addEventListener('lostpointercapture', end, { signal })
  canvas.addEventListener('pointerleave', () => highlight(), { signal })
  canvas.addEventListener('wheel', wheel, { signal, passive: false })
  return {
    update,
    focus,
    go: (region: StoreView['region']) => navigate(pose(region)),
    restore: (saved: StoreView) => navigate(saved, true),
    snapshot: () => ({ ...view }),
    dispose() {
      listeners.abort()
      pointers.clear()
      highlight()
    },
  }
}
