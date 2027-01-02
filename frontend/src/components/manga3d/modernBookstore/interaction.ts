import * as THREE from 'three'
import { EXPLORE_SORT_OPTIONS, type ExploreSort } from '../shelfState'
import {
  LEFT_BAY_LABELS,
  store,
  wallShelf,
  type BookSlot,
  type CompanionSpine,
  type DisplayRegion,
  type Point,
} from './layout'
import type { HoverHighlight } from './materials'
import {
  eyeLevel,
  smartApproachTarget,
  stepWalk,
  walkRoute,
  walkSpeed,
  walkTarget,
  type ObstacleBounds,
  type WalkTarget,
} from './walking'
import type { ShelfBookData, ShelfLayoutMode } from '../types'

/** 只在当前来源的内存浏览记录中保留，不写入偏好。 */
export interface StoreView {
  region: DisplayRegion | 'overview' | 'leftShelf' | 'rightShelf' | 'wall' | 'standee'
  yaw: number
  pitch: number
  zoom: number
  bayIndex?: number
  eye?: Point
}

const { island, featured } = store
// 全景以过道为中心；近景正对展台、左右侧书架、后墙或等身立牌。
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
  wall: {
    eye: [0, 2.15, store.backZ + 3.05],
    look: [0, 2.15, store.backZ],
    fov: 50,
    halfWidth: 0.95,
  },
  standee: {
    eye: [store.standee.x - 1.05, 1.45, store.standee.z + 2.0],
    look: [store.standee.x, 1.05, store.standee.z],
    fov: 48,
    halfWidth: 0.62,
  },
}

const VALID_REGIONS = new Set<StoreView['region']>([
  'overview',
  'island',
  'featured',
  'leftShelf',
  'rightShelf',
  'wall',
  'standee',
])

function bayAnchor(index: number) {
  const bay = Math.max(0, Math.min(wallShelf.bays - 1, Math.trunc(index)))
  const bayZ = wallShelf.start + (bay + 0.5) * wallShelf.span
  return {
    bay,
    bayZ,
    eye: [0.35, 1.88, THREE.MathUtils.clamp(bayZ, -0.65, 3.45)] as Point,
    fov: 46,
    halfWidth: 0.52,
  }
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

function tapTolerance(pointerType?: string) {
  if (pointerType === 'touch') return 12
  if (pointerType === 'pen') return 6
  return 5
}

function formatCompanionHint(entry: CompanionSpine) {
  const vol = entry.volume
  const state = vol.gap
    ? '缺卷待补'
    : vol.disabled
      ? vol.issue
        ? `不可用 · ${vol.issue}`
        : '暂不可用'
      : vol.finished || (vol.progress != null && vol.progress >= 1)
        ? '已读'
        : vol.progress != null && vol.progress > 0
          ? `阅读 ${Math.round(vol.progress * 100)}%`
          : '可阅读'
  return `${entry.slot.book.title} · ${vol.label} · ${state}`
}

interface Controls {
  canvas: HTMLCanvasElement
  camera: THREE.PerspectiveCamera
  targets: THREE.Mesh[]
  scene: THREE.Scene
  invalidate: () => void
  instant?: boolean
  still?: boolean
  sensitivity?: number
  previewing?: boolean
  walking?: boolean
  standeeBounds?: ObstacleBounds | null
  bayLabels?: readonly string[]
  hover: (book: ShelfBookData | null) => void
  select: (book: ShelfBookData, view: StoreView) => void
  openSpine?: (book?: ShelfBookData) => void
  openDisplay?: (region: DisplayRegion) => void
  openWall?: () => void
  openStandee?: () => void
  changeExploreSort?: (sort: ExploreSort) => void
  onCategory?: (index: number) => void
  onToggleFeatured?: () => void
  hint?: (text: string) => void
  quick?: (book: ShelfBookData, coords: { x: number; y: number }) => void
  setHoverHighlight?: (target: HoverHighlight | null) => boolean
  regionChange?: (region: StoreView['region']) => void
  onWalkingChange?: (walking: boolean) => void
}

type PickResult =
  | { kind: 'book'; mesh: THREE.Mesh; book: ShelfBookData }
  | { kind: 'companion'; entry: CompanionSpine; sideShelf: 'leftShelf' | 'rightShelf' }
  | { kind: 'bay'; index: number }
  | { kind: 'featuredToggle' }
  | { kind: 'sort'; sort: ExploreSort; index: number }
  | { kind: 'canopyLeft' }
  | { kind: 'region'; region: StoreView['region']; point: THREE.Vector3 }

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

function findRegion(obj: THREE.Object3D | null): string | undefined {
  let curr = obj
  while (curr) {
    if (typeof curr.userData.region === 'string') return curr.userData.region
    curr = curr.parent
  }
  return undefined
}

export function createInteraction({
  canvas,
  camera,
  scene,
  targets,
  invalidate,
  instant = false,
  still = false,
  sensitivity = 1,
  previewing = false,
  walking = false,
  standeeBounds = null,
  bayLabels: initialBayLabels,
  hover,
  select,
  changeExploreSort,
  onCategory,
  onToggleFeatured,
  hint,
  quick,
  setHoverHighlight,
  regionChange,
  onWalkingChange,
}: Controls) {
  const ray = new THREE.Raycaster()
  const cursor = new THREE.Vector2()
  const pointers = new Map<number, THREE.Vector2>()
  const origin = new THREE.Vector2()
  const eye = new THREE.Vector3()
  const motion = typeof window !== 'undefined' ? window.matchMedia?.('(prefers-reduced-motion: reduce)') : undefined

  let isStill = still
  let isInstant = instant
  let isPreviewing = previewing
  let isWalking = walking
  let orbitSensitivity = THREE.MathUtils.clamp(sensitivity, 0.5, 2)
  let currentStandeeBounds: ObstacleBounds | null = standeeBounds
  let bayLabels: readonly string[] = initialBayLabels?.length ? initialBayLabels : LEFT_BAY_LABELS

  const skipMotion = () => isStill || isInstant || !!motion?.matches

  let flight: Flight | undefined
  let heldId: string | undefined
  let dragged = false
  let hovered: THREE.Mesh | undefined
  let hoveredBook: ShelfBookData | null = null
  let lastHint = ''
  let view = pose('overview')
  let lastRegion: StoreView['region'] = view.region
  let preWalkView: StoreView | undefined
  let walkPath: THREE.Vector3[] = []
  let walkEndLook: { yaw: number; pitch: number } | undefined
  const walkPos = new THREE.Vector3(0, eyeLevel, 3.25)
  const keysDown = new Set<string>()
  let longPressTimer: number | undefined
  let longPressPointer: number | undefined
  let longPressed = false
  let yaw = view.yaw,
    pitch = view.pitch,
    fov = 0

  const slot = (mesh: THREE.Mesh) => mesh.userData.slot as BookSlot

  function cloneView(v: StoreView): StoreView {
    return { ...v, ...(v.eye ? { eye: [...v.eye] as Point } : {}) }
  }

  function emitRegion(next: StoreView['region']) {
    if (next === lastRegion) return
    lastRegion = next
    regionChange?.(next)
  }

  function emitHint(text: string) {
    if (text === lastHint) return
    lastHint = text
    hint?.(text)
  }

  function anchorFor(v: StoreView) {
    if (v.eye) return { eye: v.eye, fov: 56, halfWidth: 0.92 }
    if (v.region === 'leftShelf' && v.bayIndex != null) {
      const bay = bayAnchor(v.bayIndex)
      return { eye: bay.eye, fov: bay.fov, halfWidth: bay.halfWidth }
    }
    return views[v.region]
  }

  function viewFov() {
    const anchor = anchorFor(view)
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
    return { eye: new THREE.Vector3(...anchorFor(view).eye), yaw: view.yaw, pitch: view.pitch, fov: viewFov() }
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

  function clearLongPress() {
    if (longPressTimer !== undefined) {
      window.clearTimeout(longPressTimer)
      longPressTimer = undefined
    }
    longPressPointer = undefined
  }

  function hold(id?: string) {
    if (id === heldId) return
    heldId = id
    if (id) {
      clearLongPress()
      highlight()
      flight = undefined
      walkPath = []
      walkEndLook = undefined
    }
    invalidate()
  }

  function highlight(res?: PickResult) {
    if (isPreviewing) {
      res = undefined
    }
    let nextMesh: THREE.Mesh | undefined
    let nextBook: ShelfBookData | null = null
    let nextMaterial: HoverHighlight | null = null
    let nextHint = ''
    let nextCursor = isWalking ? 'pointer' : 'grab'

    if (res) {
      nextCursor = 'pointer'
      switch (res.kind) {
        case 'book':
          nextMesh = res.mesh
          nextBook = res.book
          break
        case 'companion':
          nextBook = { ...res.entry.slot.book, selectedVolume: res.entry.volume }
          nextHint = formatCompanionHint(res.entry)
          break
        case 'bay': {
          const label = bayLabels[res.index]?.trim() || LEFT_BAY_LABELS[res.index] || `0${res.index + 1}`
          nextMaterial = { kind: 'bay', index: res.index }
          nextHint = `分类：${label} · 点击查看该分类`
          break
        }
        case 'featuredToggle':
          nextMaterial = { kind: 'featuredToggle' }
          nextHint = '02 展台 · 点击切换继续阅读 / 个人精选'
          break
        case 'sort': {
          const opt = EXPLORE_SORT_OPTIONS[res.index]
          nextMaterial = { kind: 'sort', index: res.index }
          nextHint = `排序：${opt?.label ?? res.sort}`
          break
        }
        case 'canopyLeft':
          nextMaterial = { kind: 'canopyLeft' }
          nextHint = '左侧书架 · 点击靠近查看'
          break
        case 'region':
          if (res.region === 'wall') {
            nextMaterial = { kind: 'wall' }
            nextHint = '后墙布置 · 点击查看海报与墙贴'
          } else if (res.region === 'standee') {
            nextMaterial = { kind: 'standee' }
            nextHint = '等身立牌 · 点击查看与调整'
          } else if (res.region === 'leftShelf') {
            nextHint = '左侧书架 · 点击靠近查看'
          } else if (res.region === 'rightShelf') {
            nextHint = '右侧未刮削书架 · 点击靠近查看'
          } else if (res.region === 'island') {
            nextMaterial = { kind: 'island' }
            nextHint = '01 漫画推荐 · 点击俯视查看'
          } else if (res.region === 'featured') {
            nextMaterial = { kind: 'featured' }
            nextHint = '02 继续阅读 · 点击正视查看'
          } else if (res.region === 'overview') {
            nextCursor = isWalking ? 'pointer' : 'grab'
            nextHint = isWalking ? '地板 · 点击移动到此处' : ''
          }
          break
      }
    } else {
      nextCursor = 'grab'
    }

    canvas.style.cursor = nextCursor
    const matChanged = setHoverHighlight?.(nextMaterial) ?? false
    emitHint(nextHint)
    if (hovered !== nextMesh || hoveredBook !== nextBook) {
      hovered = nextMesh
      hoveredBook = nextBook
      hover(nextBook)
      invalidate()
    } else if (matChanged) {
      invalidate()
    }
  }

  function navigate(next: StoreView, snap = false) {
    highlight()
    flight = undefined
    walkPath = []
    walkEndLook = undefined
    view = cloneView(next)
    if (view.eye) walkPos.fromArray(view.eye)
    emitRegion(view.region)
    if (snap) {
      camera.position.set(...anchorFor(view).eye)
      yaw = view.yaw
      pitch = view.pitch
      fov = viewFov()
      applyCamera()
    }
    invalidate()
  }

  function walkTo(
    target: WalkTarget,
    targetRegion?: StoreView['region'],
    targetYaw?: number,
    targetPitch?: number,
    bayIndex?: number,
  ) {
    highlight()
    flight = undefined
    const safeStart = walkTarget(walkPos.x, walkPos.z, currentStandeeBounds)
    walkPos.set(safeStart.x, eyeLevel, safeStart.z)
    walkPath = walkRoute(walkPos, target, currentStandeeBounds)
    walkEndLook = targetYaw != null && targetPitch != null ? { yaw: targetYaw, pitch: targetPitch } : undefined
    if (targetYaw != null) view.yaw = targetYaw
    if (targetPitch != null) view.pitch = targetPitch
    view.bayIndex = bayIndex
    if (targetRegion) {
      view.region = targetRegion
      emitRegion(targetRegion)
    }
    invalidate()
  }

  function goCategory(index: number) {
    const bay = Math.max(0, Math.min(wallShelf.bays - 1, Math.trunc(index)))
    if (isWalking) {
      const target = smartApproachTarget('leftShelf', bay, currentStandeeBounds)
      walkTo(target, 'leftShelf', target.yaw, target.pitch, bay)
      return
    }
    const anchor = bayAnchor(bay)
    const delta = new THREE.Vector3(-3.65, 1.72, anchor.bayZ).sub(new THREE.Vector3(...anchor.eye))
    navigate({
      region: 'leftShelf',
      bayIndex: bay,
      yaw: Math.atan2(-delta.x, -delta.z),
      pitch: Math.atan2(delta.y, Math.hypot(delta.x, delta.z)),
      zoom: 1,
    })
  }

  function setWalking(active: boolean) {
    if (active === isWalking) return
    highlight()
    flight = undefined
    walkPath = []
    walkEndLook = undefined
    keysDown.clear()
    if (active) {
      preWalkView = cloneView(view)
      isWalking = true
      const start = fov
        ? walkTarget(camera.position.x, camera.position.z, currentStandeeBounds)
        : walkTarget(0, 3.25, currentStandeeBounds)
      walkPos.set(start.x, eyeLevel, start.z)
      view = {
        ...view,
        region: 'overview',
        bayIndex: undefined,
        eye: [start.x, eyeLevel, start.z],
        pitch: THREE.MathUtils.clamp(fov ? pitch : view.pitch, -0.65, 0.55),
        zoom: 1,
      }
      emitRegion(view.region)
      onWalkingChange?.(true)
      invalidate()
    } else {
      isWalking = false
      const restoreTarget = preWalkView
      preWalkView = undefined
      onWalkingChange?.(false)
      if (restoreTarget) navigate(restoreTarget)
      else navigate(pose('overview'))
    }
  }

  function back(): boolean {
    if (isWalking) {
      setWalking(false)
      return true
    }
    if (view.region !== 'overview') {
      navigate(pose('overview'))
      return true
    }
    return false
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
    const t = reduced ? 1 : 1 - Math.exp(-Math.max(0, dt) * 9)
    let moving = false
    function ease(a: number, b: number) {
      if (Math.abs(a - b) < 0.0001 || reduced) return b
      moving = true
      return a + (b - a) * t
    }
    function easeAngle(a: number, b: number) {
      const diff = Math.atan2(Math.sin(b - a), Math.cos(b - a))
      if (Math.abs(diff) < 0.0001 || reduced) return b
      moving = true
      return a + diff * t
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
    } else if (isWalking && !heldId) {
      let forward = 0
      let strafe = 0
      if (keysDown.has('KeyW') || keysDown.has('ArrowUp')) forward += 1
      if (keysDown.has('KeyS') || keysDown.has('ArrowDown')) forward -= 1
      if (keysDown.has('KeyD') || keysDown.has('ArrowRight')) strafe += 1
      if (keysDown.has('KeyA') || keysDown.has('ArrowLeft')) strafe -= 1

      if (forward || strafe) {
        walkPath = []
        walkEndLook = undefined
        const step = stepWalk(walkPos, yaw, forward, strafe, Math.max(dt, 0.016), currentStandeeBounds)
        walkPos.set(step.x, eyeLevel, step.z)
        camera.position.copy(walkPos)
        view.eye = [walkPos.x, eyeLevel, walkPos.z]
        moving = true
      } else if (walkPath.length) {
        if (reduced) {
          const dest = walkPath[walkPath.length - 1]
          walkPos.copy(dest)
          walkPath = []
        } else {
          let budget = walkSpeed * Math.max(dt, 0)
          while (walkPath.length && budget > 0) {
            const nextPt = walkPath[0]
            const dx = nextPt.x - walkPos.x
            const dz = nextPt.z - walkPos.z
            const dist = Math.hypot(dx, dz)
            if (dist <= budget || dist < 0.001) {
              walkPos.set(nextPt.x, eyeLevel, nextPt.z)
              walkPath.shift()
              budget -= dist
            } else {
              walkPos.x += (dx / dist) * budget
              walkPos.z += (dz / dist) * budget
              budget = 0
            }
          }
          if (walkPath.length) moving = true
        }
        const safe = walkTarget(walkPos.x, walkPos.z, currentStandeeBounds)
        walkPos.set(safe.x, eyeLevel, safe.z)
        camera.position.copy(walkPos)
        view.eye = [walkPos.x, eyeLevel, walkPos.z]
        if (walkEndLook) {
          yaw = easeAngle(yaw, walkEndLook.yaw)
          pitch = ease(pitch, walkEndLook.pitch)
          if (!walkPath.length && Math.abs(Math.atan2(Math.sin(walkEndLook.yaw - yaw), Math.cos(walkEndLook.yaw - yaw))) < 0.001) {
            walkEndLook = undefined
          }
        } else {
          yaw = easeAngle(yaw, view.yaw)
          pitch = ease(pitch, view.pitch)
        }
      } else {
        const safe = walkTarget(walkPos.x, walkPos.z, currentStandeeBounds)
        walkPos.set(safe.x, eyeLevel, safe.z)
        view.eye = [walkPos.x, eyeLevel, walkPos.z]
        if (!fov || camera.position.distanceToSquared(walkPos) < 0.000001 || reduced) camera.position.copy(walkPos)
        else {
          camera.position.lerp(walkPos, t)
          moving = true
        }
        yaw = easeAngle(yaw, view.yaw)
        pitch = ease(pitch, view.pitch)
      }
      fov = fov ? ease(fov, viewFov()) : viewFov()
    } else if (!heldId || !fov) {
      eye.set(...anchorFor(view).eye)
      if (!fov || camera.position.distanceToSquared(eye) < 0.000001 || reduced) camera.position.copy(eye)
      else {
        camera.position.lerp(eye, t)
        moving = true
      }
      yaw = easeAngle(yaw, view.yaw)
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

  function pickAt(clientX: number, clientY: number): PickResult | undefined {
    const rect = canvas.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    cursor.set((2 * (clientX - rect.left)) / rect.width - 1, 1 - (2 * (clientY - rect.top)) / rect.height)
    ray.setFromCamera(cursor, camera)
    const hits = ray.intersectObjects(scene.children, true)
    const hit = hits.find(
      item => !(item.object instanceof THREE.Mesh && item.object.userData.slot && slot(item.object).book.id === heldId),
    )
    const first = hit?.object
    if (!first || !hit) return
    if (first.userData.exploreSort) {
      const sort = first.userData.exploreSort as ExploreSort
      const index = EXPLORE_SORT_OPTIONS.findIndex(opt => opt.value === sort)
      return { kind: 'sort', sort, index }
    }
    if (first.userData.featuredToggle) {
      return { kind: 'featuredToggle' }
    }
    if (typeof first.userData.bayIndex === 'number') {
      return { kind: 'bay', index: first.userData.bayIndex }
    }
    if (first.userData.canopyLeft) {
      return { kind: 'canopyLeft' }
    }
    if (first instanceof THREE.Mesh && Array.isArray(first.userData.companionSlots) && hit.faceIndex != null) {
      const idx = Math.floor(hit.faceIndex / 12)
      const entry = first.userData.companionSlots[idx] as CompanionSpine | undefined
      if (entry?.slot) {
        const sideShelf = (entry.side ?? (hit.point.x < 0 ? -1 : 1)) < 0 ? 'leftShelf' : 'rightShelf'
        return { kind: 'companion', entry, sideShelf }
      }
    }
    if (first instanceof THREE.Mesh && first.userData.slot) {
      return { kind: 'book', mesh: first, book: slot(first).book }
    }
    const rawRegion = findRegion(first)
    if (rawRegion === 'spine') {
      return { kind: 'region', region: hit.point.x < 0 ? 'leftShelf' : 'rightShelf', point: hit.point.clone() }
    }
    if (rawRegion && VALID_REGIONS.has(rawRegion as StoreView['region'])) {
      return { kind: 'region', region: rawRegion as StoreView['region'], point: hit.point.clone() }
    }
    return undefined
  }

  function bookFromPick(res?: PickResult): ShelfBookData | null {
    if (!res) return null
    if (res.kind === 'book') return res.book
    if (res.kind === 'companion') return { ...res.entry.slot.book, selectedVolume: res.entry.volume }
    return null
  }

  function handleClick(res?: PickResult) {
    if (isPreviewing || !res) return
    switch (res.kind) {
      case 'sort':
        changeExploreSort?.(res.sort)
        return
      case 'featuredToggle':
        onToggleFeatured?.()
        return
      case 'bay':
        goCategory(res.index)
        onCategory?.(res.index)
        return
      case 'canopyLeft':
        if (isWalking) {
          const target = smartApproachTarget('leftShelf', undefined, currentStandeeBounds)
          walkTo(target, 'leftShelf', target.yaw, target.pitch)
        } else if (view.region !== 'leftShelf') {
          navigate(pose('leftShelf'))
        }
        return
      case 'book':
        select(res.book, cloneView(view))
        return
      case 'companion': {
        const nearCompanion =
          view.region === res.sideShelf ||
          (isWalking && camera.position.distanceTo(new THREE.Vector3(...res.entry.position)) < 3.0)
        if (nearCompanion) {
          select({ ...res.entry.slot.book, selectedVolume: res.entry.volume }, cloneView(view))
        } else if (isWalking) {
          const target = smartApproachTarget(res.sideShelf, res.entry.slot.book.bayIndex, currentStandeeBounds)
          walkTo(target, res.sideShelf, target.yaw, target.pitch, res.entry.slot.book.bayIndex)
        } else {
          navigate(pose(res.sideShelf))
        }
        return
      }
      case 'region': {
        if (res.region === 'overview') {
          if (isWalking) {
            walkTo(walkTarget(res.point.x, res.point.z, currentStandeeBounds), 'overview')
          } else {
            navigate(pose('overview'))
          }
          return
        }
        if (isWalking) {
          const target = smartApproachTarget(res.region, undefined, currentStandeeBounds)
          walkTo(target, res.region, target.yaw, target.pitch)
        } else if (view.region !== res.region) {
          navigate(pose(res.region))
        }
        return
      }
    }
  }

  function zoom(factor: number) {
    highlight()
    view.zoom = THREE.MathUtils.clamp(view.zoom * factor, 0.78, 6)
    invalidate()
  }

  function wheel(e: WheelEvent) {
    if (heldId || flight?.done) return
    flight = undefined
    walkPath = []
    walkEndLook = undefined
    e.preventDefault()
    zoom(Math.exp(-e.deltaY * (e.deltaMode ? 0.04 : 0.0015)))
  }

  function down(e: PointerEvent) {
    if (heldId || flight?.done || e.button !== 0 || pointers.size >= 2) return
    flight = undefined
    walkPath = []
    walkEndLook = undefined
    longPressed = false
    clearLongPress()
    canvas.setPointerCapture?.(e.pointerId)
    pointers.set(e.pointerId, new THREE.Vector2(e.clientX, e.clientY))
    dragged = pointers.size > 1
    origin.set(e.clientX, e.clientY)
    if (e.pointerType === 'touch' && pointers.size === 1 && !isPreviewing) {
      const book = bookFromPick(pickAt(e.clientX, e.clientY))
      if (book) {
        const px = e.clientX
        const py = e.clientY
        longPressPointer = e.pointerId
        longPressTimer = window.setTimeout(() => {
          longPressTimer = undefined
          if (longPressPointer !== e.pointerId || dragged || isPreviewing || heldId) return
          longPressed = true
          quick?.(book, { x: px, y: py })
        }, 500)
      }
    }
  }

  function move(e: PointerEvent) {
    if (heldId || flight) return
    const point = pointers.get(e.pointerId)
    if (!point) {
      if (!pointers.size && e.pointerType === 'mouse') highlight(pickAt(e.clientX, e.clientY))
      return
    }
    const other = [...pointers.values()].find(p => p !== point)
    if (other) {
      clearLongPress()
      const before = point.distanceTo(other)
      point.set(e.clientX, e.clientY)
      if (before > 1) zoom(point.distanceTo(other) / before)
      return
    }
    const tol = tapTolerance(e.pointerType)
    if (Math.hypot(origin.x - e.clientX, origin.y - e.clientY) > tol) {
      clearLongPress()
    }
    if (!dragged && Math.hypot(origin.x - e.clientX, origin.y - e.clientY) < tol) return
    dragged = true
    highlight()
    const scale = ((camera.fov * Math.PI) / 180 / Math.max(1, canvas.clientHeight)) * orbitSensitivity
    if (isWalking) {
      view.yaw = view.yaw + (e.clientX - point.x) * scale
      view.pitch = THREE.MathUtils.clamp(view.pitch + (e.clientY - point.y) * scale, -1.1, 0.72)
    } else {
      const center = pose(view.region).yaw
      view.yaw = THREE.MathUtils.clamp(view.yaw + (e.clientX - point.x) * scale, center - 1.43, center + 1.43)
      view.pitch = THREE.MathUtils.clamp(view.pitch + (e.clientY - point.y) * scale, -1.55, 0.74)
    }
    point.set(e.clientX, e.clientY)
    invalidate()
  }

  function end(e: PointerEvent) {
    if (!pointers.delete(e.pointerId)) return
    if (longPressPointer === e.pointerId) clearLongPress()
    if (canvas.hasPointerCapture?.(e.pointerId)) canvas.releasePointerCapture?.(e.pointerId)
    highlight()
    const suppress = longPressed
    if (pointers.size === 0) longPressed = false
    if (
      heldId ||
      flight ||
      suppress ||
      e.type !== 'pointerup' ||
      dragged ||
      Math.hypot(origin.x - e.clientX, origin.y - e.clientY) >= tapTolerance(e.pointerType)
    )
      return
    handleClick(pickAt(e.clientX, e.clientY))
  }

  function onContextMenu(e: MouseEvent) {
    if (isPreviewing || heldId) return
    const book = bookFromPick(pickAt(e.clientX, e.clientY))
    if (!book) return
    e.preventDefault()
    quick?.(book, { x: e.clientX, y: e.clientY })
  }

  function isEditableTarget(target: EventTarget | null) {
    if (!(target instanceof HTMLElement)) return false
    if (target.isContentEditable) return true
    if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT') return true
    return Boolean(target.closest('dialog[open]'))
  }

  function onKeydown(e: KeyboardEvent) {
    if (!isWalking || isPreviewing || heldId || isEditableTarget(e.target)) return
    if (e.code === 'KeyW' || e.code === 'KeyA' || e.code === 'KeyS' || e.code === 'KeyD' || e.code.startsWith('Arrow')) {
      keysDown.add(e.code)
      walkPath = []
      walkEndLook = undefined
      e.preventDefault()
      invalidate()
    }
  }

  function onKeyup(e: KeyboardEvent) {
    keysDown.delete(e.code)
  }

  function onBlur() {
    keysDown.clear()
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
  canvas.addEventListener('contextmenu', onContextMenu, { signal })
  window.addEventListener('keydown', onKeydown, { signal })
  window.addEventListener('keyup', onKeyup, { signal })
  window.addEventListener('blur', onBlur, { signal })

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
    goCategory,
    back,
    restore: (saved: StoreView) => navigate(saved, true),
    snapshot: () => cloneView(view),
    setWalking,
    setPreviewing(active: boolean) {
      if (isPreviewing === active) return
      isPreviewing = active
      if (active) {
        clearLongPress()
        keysDown.clear()
        highlight()
      }
    },
    setStill(nextStill: boolean) {
      isStill = nextStill
    },
    setInstant(nextInstant: boolean) {
      isInstant = nextInstant
    },
    setSensitivity(sens: number) {
      orbitSensitivity = THREE.MathUtils.clamp(sens, 0.5, 2)
    },
    setStandeeBounds(bounds: ObstacleBounds | null) {
      currentStandeeBounds = bounds
      if (isWalking) {
        const clamped = walkTarget(walkPos.x, walkPos.z, currentStandeeBounds)
        if (clamped.x !== walkPos.x || clamped.z !== walkPos.z) {
          walkPos.set(clamped.x, eyeLevel, clamped.z)
          view.eye = [clamped.x, eyeLevel, clamped.z]
          invalidate()
        }
      }
    },
    setBayLabels(labels: readonly string[]) {
      bayLabels = labels.length ? labels : LEFT_BAY_LABELS
    },
    dispose() {
      flight = undefined
      clearLongPress()
      keysDown.clear()
      listeners.abort()
      pointers.clear()
      highlight()
    },
  }
}
