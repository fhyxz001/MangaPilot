import * as THREE from 'three'
import { store, type BookSlot, type DisplayRegion, type Point } from './layout'
import type { ShelfBookData } from '../types'

/** 只在当前来源的内存浏览记录中保留，不写入偏好。 */
export interface StoreView {
  region: DisplayRegion
  yaw: number
  pitch: number
  zoom: number
}

const { island, featured } = store
// 岛台视角同时带入后方精选台，切换时沿中轴线向前推近。
const views: Record<StoreView['region'], { eye: Point; look: Point; fov: number }> = {
  island: { eye: [0, 3.48, island.z + 3.15], look: [0, island.height, island.z - 0.58], fov: 57 },
  featured: { eye: [0, 1.85, featured.z + 2.65], look: [0, featured.height + 0.29, featured.z], fov: 44 },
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
  change: (region: StoreView['region']) => void
}

export function createInteraction({ canvas, camera, scene, targets, invalidate, hover, select, change }: Controls) {
  const ray = new THREE.Raycaster()
  const cursor = new THREE.Vector2()
  const pointers = new Map<number, THREE.Vector2>()
  const origin = new THREE.Vector2()
  const eye = new THREE.Vector3()
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  let dragged = false
  let hovered: THREE.Mesh | undefined
  let view = pose('island')
  let yaw = view.yaw,
    pitch = view.pitch,
    fov = 0
  const slot = (mesh: THREE.Mesh) => mesh.userData.slot as BookSlot

  function highlight(mesh?: THREE.Mesh) {
    if (hovered === mesh) return
    hovered = mesh
    hover(mesh ? slot(mesh).book : null)
    canvas.style.cursor = mesh ? 'pointer' : 'grab'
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
    change(view.region)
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
    const base = Math.min(100, Math.max(anchor.fov, (anchor.fov * 1.18) / camera.aspect))
    const targetFov = THREE.MathUtils.clamp(base / view.zoom, 13, 105)
    fov = fov ? ease(fov, targetFov) : targetFov
    camera.fov = fov
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
    for (const mesh of targets) {
      const { position, rotationY, style } = slot(mesh)
      const lift = mesh === hovered ? 0.048 : 0
      const out = style === 'flat' ? 0 : lift
      mesh.position.set(
        ease(mesh.position.x, position[0] + out * Math.sin(rotationY)),
        ease(mesh.position.y, position[1] + (style === 'flat' ? lift : 0)),
        ease(mesh.position.z, position[2] + out * Math.cos(rotationY)),
      )
    }
    if (moving) invalidate()
  }

  function pick(e: PointerEvent) {
    const rect = canvas.getBoundingClientRect()
    cursor.set((2 * (e.clientX - rect.left)) / rect.width - 1, 1 - (2 * (e.clientY - rect.top)) / rect.height)
    ray.setFromCamera(cursor, camera)
    const hit = ray.intersectObjects(targets, false)[0]
    if (!hit) return
    // 书架立柱、层板和岛台均会遮挡书本。
    const first = ray.intersectObjects(scene.children, true)[0]
    if (first && first.distance < hit.distance - 0.001) return
    return hit.object as THREE.Mesh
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
    const mesh = pick(e)
    if (mesh) select(slot(mesh).book, { ...view })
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
