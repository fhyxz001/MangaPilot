import * as THREE from 'three'
import { store, type BookSlot, type DisplayRegion, type Point } from './layout'
import type { ExploreSort } from '../shelfState'
import type { ShelfBookData, ShelfLayoutMode } from '../types'

/** 只在当前来源的内存浏览记录中保留，不写入偏好。 */
export interface StoreView {
  region: DisplayRegion | 'overview' | 'leftShelf' | 'rightShelf'
  yaw: number
  pitch: number
  zoom: number
}

const { island, featured } = store
// 全景以过道为中心；近景正对展台或左右侧书架。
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
  leftShelf: {
    eye: [1.35, 1.85, 1.05],
    look: [-3.65, 1.72, 1.05],
    fov: 50,
    halfWidth: 0.95,
  },
  rightShelf: {
    eye: [-1.35, 1.85, 1.05],
    look: [3.65, 1.72, 1.05],
    fov: 50,
    halfWidth: 0.95,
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
  instant?: boolean
  hover: (book: ShelfBookData | null) => void
  select: (book: ShelfBookData, view: StoreView) => void
  openSpine?: (book?: ShelfBookData) => void
  openDisplay?: (region: DisplayRegion) => void
  openWall?: () => void
  openStandee?: () => void
  changeExploreSort?: (sort: ExploreSort) => void
}

type HitRegion = StoreView['region'] | 'spine' | 'wall' | 'standee'

interface CameraPose {
  eye: THREE.Vector3
  yaw: number
  pitch: number
  fov: number
}

/** 推近只影响镜头的实际姿态，不污染返回用的 StoreView。 */
interface Flight {
  from: CameraPose
  to: CameraPose
  start: number
  duration: number
  done?: () => void
  finished?: boolean
  parked?: boolean
}

export function createInteraction({
  canvas,
  camera,
  scene,
  targets,
  invalidate,
  instant = false,
  hover,
  select,
  openSpine,
  openDisplay,
  openWall,
  openStandee,
  changeExploreSort,
}: Controls) {
  const ray = new THREE.Raycaster()
  const cursor = new THREE.Vector2()
  const pointers = new Map<number, THREE.Vector2>()
  const origin = new THREE.Vector2()
  const eye = new THREE.Vector3()
  const motion = window.matchMedia?.('(prefers-reduced-motion: reduce)')
  const skipMotion = () => instant || motion?.matches
  let flight: Flight | undefined
  let heldId: string | undefined
  let dragged = false
  let hovered: THREE.Mesh | undefined
  let view = pose('overview')
  let yaw = view.yaw,
    pitch = view.pitch,
    fov = 0
  const slot = (mesh: THREE.Mesh) => mesh.userData.slot as BookSlot

  function viewFov() {
    const anchor = views[view.region]
    // 竖屏按水平视野反推垂直视角，避免裁掉两侧的书。
    const fit = THREE.MathUtils.radToDeg(2 * Math.atan(anchor.halfWidth / camera.aspect))
    return THREE.MathUtils.clamp(Math.max(anchor.fov, fit) / view.zoom, 13, 135)
  }

  function applyCamera() {
    camera.rotation.set(pitch, yaw, 0, 'YXZ')
    camera.fov = fov
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
  }

  function currentPose(): CameraPose {
    return { eye: camera.position.clone(), yaw, pitch, fov }
  }

  function restingPose(): CameraPose {
    return { eye: new THREE.Vector3(...views[view.region].eye), yaw: view.yaw, pitch: view.pitch, fov: viewFov() }
  }

  function closePose(mode: ShelfLayoutMode, id: string): (CameraPose & { bookId: string }) | undefined {
    // 侧柜是展台同一本书的独立实体，镜头从过道一侧贴近它，不能由展台坐标外推。
    const wall = mode === 'spine'
    const candidates = wall
      ? scene.children.filter((item): item is THREE.Mesh => item instanceof THREE.Mesh && item.userData.wallBook)
      : targets
    const region = mode === 'arc' ? 'featured' : 'island'
    const mesh =
      candidates.find(item => slot(item).book.id === id) ??
      candidates.find(item =>
        wall ? (yaw >= 0 ? item.position.x < 0 : item.position.x > 0) : slot(item).region === region,
      ) ??
      candidates[0]
    if (!mesh) return
    const target = mesh.position
    const offset = wall
      ? new THREE.Vector3(-Math.sign(target.x) * 1.15, 0.09, 0.04)
      : slot(mesh).style === 'flat'
        ? new THREE.Vector3(0, 1.08, 0.44)
        : new THREE.Vector3(0, 0.18, 1.12)
    return {
      bookId: slot(mesh).book.id,
      eye: target.clone().add(offset),
      yaw: Math.atan2(offset.x, offset.z),
      pitch: Math.atan2(-offset.y, Math.hypot(offset.x, offset.z)),
      fov: THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(2 * Math.atan(0.28 / camera.aspect)), 43, 95),
    }
  }

  function fly(from: CameraPose, to: CameraPose, duration: number, done?: () => void) {
    highlight()
    const next = { from, to, duration, start: performance.now(), done }
    flight = next
    invalidate()
    return next
  }

  function approach(mode: ShelfLayoutMode, id: string, done: (id?: string) => void) {
    if (skipMotion() || heldId || !fov) return
    const to = closePose(mode, id)
    if (!to) return
    const current = fly(currentPose(), to, 210, () => done(to.bookId))
    return () => {
      if (current === flight) fly(currentPose(), restingPose(), 210)
    }
  }

  function arrive(mode: ShelfLayoutMode, id: string) {
    if (skipMotion() || heldId) return
    const from = closePose(mode, id)
    if (from) fly(from, restingPose(), 250)
  }

  /** 投影盒体的八个角；已拿起时仍以空书位为落点，留给上层从预览放回。 */
  function bookOrigin(id: string) {
    const mesh =
      targets.find(item => slot(item).book.id === id) ??
      scene.children.find(
        (item): item is THREE.Mesh =>
          item instanceof THREE.Mesh && item.visible && item.userData.wallBook && slot(item).book.id === id,
      )
    const rect = canvas.getBoundingClientRect()
    if (!mesh || !fov || !rect.width || !rect.height) return
    mesh.updateWorldMatrix(true, false)
    const bounds = new THREE.Box2()
    const point = new THREE.Vector3()
    const screen = new THREE.Vector2()
    for (let i = 0; i < 8; i++) {
      point.set((i & 1) - 0.5, ((i >> 1) & 1) - 0.5, ((i >> 2) & 1) - 0.5)
      point.applyMatrix4(mesh.matrixWorld).project(camera)
      if (point.z < -1 || point.z > 1) return
      bounds.expandByPoint(screen.set(((1 + point.x) * rect.width) / 2, ((1 - point.y) * rect.height) / 2))
    }
    if (bounds.max.x <= 0 || bounds.max.y <= 0 || bounds.min.x >= rect.width || bounds.min.y >= rect.height) return
    return {
      left: rect.left + bounds.min.x,
      top: rect.top + bounds.min.y,
      width: bounds.max.x - bounds.min.x,
      height: bounds.max.y - bounds.min.y,
    }
  }

  function hold(id?: string) {
    if (id === heldId) return
    heldId = id
    if (id) {
      highlight()
      flight = undefined
    }
    invalidate()
  }

  function highlight(hit?: THREE.Mesh | HitRegion | { companion: ShelfBookData; x: number } | { exploreSort: ExploreSort }) {
    canvas.style.cursor = hit ? 'pointer' : 'grab'
    if (hit && typeof hit === 'object' && 'exploreSort' in hit) {
      if (hovered) {
        hovered = undefined
        hover(null)
      }
      invalidate()
      return
    }
    if (hit && typeof hit === 'object' && 'companion' in hit) {
      if (hovered) hovered = undefined
      hover(hit.companion)
      invalidate()
      return
    }
    const mesh = typeof hit === 'string' ? undefined : hit
    if (hovered === mesh) return
    hovered = mesh
    hover(mesh ? slot(mesh).book : null)
    invalidate()
  }

  function navigate(next: StoreView, snap = false) {
    highlight()
    flight = undefined
    view = { ...next }
    if (snap) {
      camera.position.set(...views[view.region].eye)
      yaw = view.yaw
      pitch = view.pitch
      fov = viewFov()
      applyCamera()
    }
    invalidate()
  }

  function focus(id: string) {
    const mesh = targets.find(item => slot(item).book.id === id)
    if (mesh) return navigate(pose(slot(mesh).region, slot(mesh).position), !!heldId || !fov)
    const wall = scene.children.find(
      (item): item is THREE.Mesh =>
        item instanceof THREE.Mesh && item.visible && item.userData.wallBook && slot(item).book.id === id,
    )
    if (wall) navigate(pose('overview', [wall.position.x, wall.position.y, wall.position.z]), !!heldId || !fov)
  }

  function update(dt: number, now = performance.now()) {
    const reduced = skipMotion() || !!heldId
    const t = reduced ? 1 : 1 - Math.exp(-dt * 9)
    let moving = false
    function ease(a: number, b: number) {
      if (Math.abs(a - b) < 0.0001 || reduced) return b
      moving = true
      return a + (b - a) * t
    }
    if (flight) {
      const { from, to, start, duration } = flight
      const progress = reduced ? 1 : THREE.MathUtils.clamp((now - start) / duration, 0, 1)
      const amount = THREE.MathUtils.smoothstep(progress, 0, 1)
      camera.position.lerpVectors(from.eye, to.eye, amount)
      const delta = to.yaw - from.yaw
      yaw = progress === 1 ? to.yaw : from.yaw + Math.atan2(Math.sin(delta), Math.cos(delta)) * amount
      pitch = THREE.MathUtils.lerp(from.pitch, to.pitch, amount)
      fov = THREE.MathUtils.lerp(from.fov, to.fov, amount)
      if (progress < 1) moving = true
      else flight.finished = true
    } else if (!heldId || !fov) {
      eye.set(...views[view.region].eye)
      if (!fov || camera.position.distanceToSquared(eye) < 0.000001 || reduced) camera.position.copy(eye)
      else {
        camera.position.lerp(eye, t)
        moving = true
      }
      yaw = ease(yaw, view.yaw)
      pitch = ease(pitch, view.pitch)
      fov = fov ? ease(fov, viewFov()) : viewFov()
    }
    applyCamera()
    let booksMoved = false
    for (const mesh of targets) {
      const { position, rotationY, style } = slot(mesh)
      const visible = slot(mesh).book.id !== heldId
      if (mesh.visible !== visible) {
        mesh.visible = visible
        booksMoved = true
      }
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
    const hit = ray.intersectObjects(scene.children, true)[0]
    const first = hit?.object
    if (!first) return
    if (first.userData.exploreSort) {
      return { exploreSort: first.userData.exploreSort as ExploreSort }
    }
    if (first instanceof THREE.Mesh && first.userData.companionSlots && hit.faceIndex != null) {
      const idx = Math.floor(hit.faceIndex / 12)
      const entry = first.userData.companionSlots[idx] as { slot?: BookSlot } | undefined
      if (entry?.slot) return { companion: entry.slot.book, x: hit.point.x }
    }
    if (first instanceof THREE.Mesh && first.userData.slot) return first
    const region = (first.userData.region ?? first.parent?.userData.region) as HitRegion | undefined
    if (region === 'spine' && e.type === 'pointerup') {
      const sideShelf = hit.point.x < 0 ? 'leftShelf' : 'rightShelf'
      if (view.region !== sideShelf) return sideShelf
      // 已在当前侧书架正视视角时，点到空层板找同侧最近的一本书。
      const nearest = scene.children
        .filter(
          (item): item is THREE.Mesh =>
            item instanceof THREE.Mesh && item.userData.wallBook && item.position.x * hit.point.x > 0,
        )
        .sort((a, b) => a.position.distanceToSquared(hit.point) - b.position.distanceToSquared(hit.point))[0]
      if (nearest) return nearest
    }
    return region
  }

  function zoom(factor: number) {
    highlight()
    view.zoom = THREE.MathUtils.clamp(view.zoom * factor, 0.78, 6)
    invalidate()
  }
  function wheel(e: WheelEvent) {
    if (heldId || flight?.done) return
    flight = undefined
    e.preventDefault()
    zoom(Math.exp(-e.deltaY * (e.deltaMode ? 0.04 : 0.0015)))
  }
  function down(e: PointerEvent) {
    if (heldId || flight?.done || e.button !== 0 || pointers.size >= 2) return
    flight = undefined
    canvas.setPointerCapture(e.pointerId)
    pointers.set(e.pointerId, new THREE.Vector2(e.clientX, e.clientY))
    dragged = pointers.size > 1
    origin.set(e.clientX, e.clientY)
  }
  function move(e: PointerEvent) {
    if (heldId || flight) return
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
    if (
      heldId ||
      flight ||
      e.type !== 'pointerup' ||
      dragged ||
      Math.hypot(origin.x - e.clientX, origin.y - e.clientY) >= 5
    )
      return
    const hit = pick(e)
    if (hit && typeof hit === 'object' && 'exploreSort' in hit) {
      const sort = hit.exploreSort
      if (sort) changeExploreSort?.(sort)
      return
    }
    if (hit === 'spine') openSpine?.()
    else if (hit === 'wall') {
      if (skipMotion() || !fov || !openWall) {
        openWall?.()
        return
      }
      // 沿中央过道平滑推近后墙，到达正视近景后再淡入贴纸墙编辑器。
      const wallFov = THREE.MathUtils.clamp(
        Math.max(50, THREE.MathUtils.radToDeg(2 * Math.atan(0.95 / Math.max(0.4, camera.aspect)))),
        42,
        92,
      )
      const targetPose: CameraPose = {
        eye: new THREE.Vector3(0, 2.15, store.backZ + 3.05),
        yaw: 0,
        pitch: 0,
        fov: wallFov,
      }
      fly(currentPose(), targetPose, 420, () => {
        flight = undefined
        openWall()
      })
    } else if (hit === 'standee') openStandee?.()
    else if (hit && typeof hit === 'object' && 'companion' in hit) {
      const sideShelf = hit.x < 0 ? 'leftShelf' : 'rightShelf'
      if (view.region === sideShelf) openSpine?.(hit.companion)
      else navigate(pose(sideShelf))
    } else if (hit === 'island' || hit === 'featured') {
      // 首次点击先将镜头移至对应展台的俯视图/正视图，已在该展台视角时再次点击才切换模式。
      if (view.region === hit && openDisplay) openDisplay(hit)
      else navigate(pose(hit))
    } else if (typeof hit === 'string') navigate(pose(hit))
    else if (hit?.userData.wallBook) {
      const sideShelf = hit.position.x < 0 ? 'leftShelf' : 'rightShelf'
      if (view.region === sideShelf) openSpine?.(slot(hit).book)
      else navigate(pose(sideShelf))
    } else if (hit) select(slot(hit).book, { ...view })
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
    afterDraw() {
      if (!flight?.finished || flight.parked) return
      const { done } = flight
      if (!done) {
        flight = undefined
        return
      }
      // 向父级交出最后一帧；若需要额外一帧截取画布，不允许正常环顾逻辑拉回镜头。
      flight.parked = true
      invalidate()
      done()
    },
    bookOrigin,
    approach,
    arrive,
    hold,
    focus,
    go: (region: StoreView['region']) => navigate(pose(region)),
    restore: (saved: StoreView) => navigate(saved, true),
    snapshot: () => ({ ...view }),
    dispose() {
      flight = undefined
      listeners.abort()
      pointers.clear()
      highlight()
    },
  }
}
