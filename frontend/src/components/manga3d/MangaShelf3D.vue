<script setup lang="ts">
import * as THREE from 'three'
import { drawRealImageOnFrontCover, generateFrontCoverCanvas, generateSpineCanvas } from './coverArt'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { ARC_RADIUS, SHELF_FRONT, createCabinet, createDaylight } from './shelfScene'
import {
  createContactAoTexture,
  createCoverBumpTexture,
  createHeadbandTexture,
  createPageBlockTextures,
} from './shelfTextures'
import type { ShelfBookData, ShelfLayoutMode, StageMood, WavePreset } from './types'

const props = withDefaults(
  defineProps<{
    books: ShelfBookData[]
    layoutMode?: ShelfLayoutMode
    stageMood?: StageMood
    wavePreset?: WavePreset
    paused?: boolean
    focusId?: string
    quality?: 'low' | 'standard' | 'high'
  }>(),
  {
    layoutMode: 'gallery',
    stageMood: 'alabaster',
    wavePreset: 'dramatic',
    paused: false,
    quality: 'standard',
  },
)

const emit = defineEmits<{
  (e: 'hover-change', book: ShelfBookData | null, index: number | null): void
  (e: 'select', book: ShelfBookData, index: number): void
  (e: 'center-change', book: ShelfBookData): void
}>()

// 按当前画质约束像素比、单册正面分辨率和常驻正面贴图数。
const profiles = {
  low: { dpr: 1, width: 320, cache: 8 },
  standard: { dpr: 1.5, width: 480, cache: 12 },
  high: { dpr: 2, width: 720, cache: 16 },
}

const COVER_T = 0.022
const OVERHANG = 0.032
const SPINE_ROUNDNESS = 0.36

const WAVE_MULTIPLIERS: Record<WavePreset, number> = {
  gentle: 0.72,
  dramatic: 1.0,
  surge: 1.28,
}

const containerRef = ref<HTMLElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)
const webglSupported = ref(true)
const fallbackHovered = ref<number | null>(null)
function hashString(str: string): number {
  let h = 2166136261
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}

function unitRand(seed: number): number {
  let a = seed >>> 0
  a = (a + 0x6d2b79f5) | 0
  let t = Math.imul(a ^ (a >>> 15), 1 | a)
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}

function wrapModulo(val: number, period: number): number {
  if (period <= 0) return 0
  return ((val % period) + period) % period
}

function wrapSigned(raw: number, totalLen: number): number {
  const half = totalLen / 2
  return wrapModulo(raw + half, totalLen) - half
}

function shortestRingDelta(a: number, b: number, n: number): number {
  let d = a - b
  const half = n / 2
  if (d > half) d -= n
  else if (d < -half) d += n
  return d
}

interface BookTemplate {
  book: ShelfBookData
  bookIndex: number
  w: number
  h: number
  d: number
  zJitter: number
  leanZ: number
  spineTex: THREE.CanvasTexture
  frontFaceMat: THREE.MeshStandardMaterial
  spineMat: THREE.MeshStandardMaterial
  edgeMat: THREE.MeshStandardMaterial
  // Shared per-template geometries
  boardGeom: THREE.BoxGeometry
  spineGeom: THREE.CylinderGeometry
  pageGeom: THREE.BoxGeometry
  headbandGeom: THREE.BoxGeometry
  hitGeom: THREE.BoxGeometry
  aoGeom: THREE.PlaneGeometry
}

interface SpringState {
  x: number
  vx: number
  y: number
  vy: number
  z: number
  vz: number
  rx: number
  vrx: number
  ry: number
  vry: number
  rz: number
  vrz: number
}

interface BookInstance {
  slotIndex: number
  template: BookTemplate
  trackBase: number
  group: THREE.Group
  aoMesh: THREE.Mesh
  aoMat: THREE.MeshBasicMaterial
  hitMesh: THREE.Mesh
  lastWrapped: number
  spring: SpringState
}

// Non-reactive Three.js state
let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let cabinet: ReturnType<typeof createCabinet> | null = null
let daylight: ReturnType<typeof createDaylight> | null = null
let shelfGroup: THREE.Group | null = null
let hitGroup: THREE.Group | null = null
let coverBump: THREE.CanvasTexture | null = null
let pageTopTexSet: ReturnType<typeof createPageBlockTextures> | null = null
let pageSideTexSet: ReturnType<typeof createPageBlockTextures> | null = null
let headbandTex: THREE.CanvasTexture | null = null
let contactAoTex: THREE.CanvasTexture | null = null
let shelfPageTopMat: THREE.MeshStandardMaterial | null = null
let shelfPageSideMat: THREE.MeshStandardMaterial | null = null
let headbandMat: THREE.MeshStandardMaterial | null = null
let hitMat: THREE.MeshBasicMaterial | null = null
let templates: BookTemplate[] = []
let instances: BookInstance[] = []
let ringTotalLen = 0
let loops = false
let lastCenterId = ''
let bookmarkMat: THREE.MeshStandardMaterial | null = null
let bookmarkGeom: THREE.BoxGeometry | null = null

let resizeObserver: ResizeObserver | null = null
let rafId: number | null = null
let lastFrameTime = 0
// 空闲后停止重复绘制和阴影采样，操作与异步贴图加载会重新唤醒。
let settleTime = 0
function scheduleFrame() {
  if (rafId === null && renderer && webglSupported.value && !disposed && !props.paused && !isTabHidden) {
    rafId = requestAnimationFrame(renderLoop)
  }
}
function invalidate() {
  settleTime = prefersReducedMotion ? 0.06 : 0.85
  scheduleFrame()
}
let disposed = false
let isTabHidden = false

const raycaster = new THREE.Raycaster()
const pointerNdc = new THREE.Vector2(99, 99)
let pointerInStage = false

let hoveredSlot: number | null = null
let activeSlotForKb = 0

// Endless horizontal scrolling state (unbounded world units)
let scrollDist = 0
let scrollVelocity = 0
let isDragging = false
let activePointerId: number | null = null
let dragStartX = 0
let dragStartScroll = 0
let dragMoved = false
let dragSamples: Array<{ x: number; t: number }> = []
let lastWorldPerPx = 0.012
const prefersReducedMotion =
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// 只给可见书和相邻预读书分配正面贴图。书脊排法只在抽出时加载正面。
const frontCache = new Map<BookTemplate, THREE.CanvasTexture>()
const pendingImages = new Map<BookTemplate, HTMLImageElement>()
let coverQueue: BookTemplate[] = []
function releaseCover(tpl: BookTemplate) {
  const queued = coverQueue.indexOf(tpl)
  if (queued !== -1) coverQueue.splice(queued, 1)
  const image = pendingImages.get(tpl)
  if (image) {
    image.onload = image.onerror = null
    image.removeAttribute('src')
    pendingImages.delete(tpl)
  }
  frontCache.get(tpl)?.dispose()
  frontCache.delete(tpl)
  tpl.frontFaceMat.map = null
  tpl.frontFaceMat.color.set(tpl.book.bgPrimary)
  tpl.frontFaceMat.needsUpdate = true
}
function loadImages() {
  while (pendingImages.size < 3 && coverQueue.length && !props.paused && !isTabHidden) {
    const tpl = coverQueue.shift()!
    const texture = frontCache.get(tpl)
    if (!texture || !tpl.book.coverUrl) continue
    const image = new Image()
    pendingImages.set(tpl, image)
    image.crossOrigin = 'anonymous'
    image.decoding = 'async'
    const finish = () => {
      if (pendingImages.get(tpl) !== image) return
      pendingImages.delete(tpl)
      if (image.naturalWidth && frontCache.get(tpl) === texture) {
        drawRealImageOnFrontCover(texture.image, image)
        texture.needsUpdate = true
        invalidate()
      }
      loadImages()
    }
    image.onload = image.onerror = finish
    image.src = tpl.book.coverUrl
  }
}
function useCover(tpl: BookTemplate) {
  let texture = frontCache.get(tpl)
  if (texture) frontCache.delete(tpl)
  else {
    texture = new THREE.CanvasTexture(generateFrontCoverCanvas(tpl.book, profiles[props.quality].width))
    texture.colorSpace = THREE.SRGBColorSpace
    texture.anisotropy = tpl.spineTex.anisotropy
    tpl.frontFaceMat.color.set(0xffffff)
    tpl.frontFaceMat.map = texture
    tpl.frontFaceMat.needsUpdate = true
    if (tpl.book.coverUrl) coverQueue.push(tpl)
  }
  frontCache.set(tpl, texture)
}

function getCameraConfig(mode: ShelfLayoutMode) {
  // 长焦微俯视，给书口和层板留出透视深度，竖屏保留邻册的边缘。
  const aspect = camera?.aspect ?? 1
  const height = mode === 'spine' ? 4.95 : mode === 'arc' ? 5.25 : 4.94
  const visibleH = Math.max(height, Math.min(6.35, 2.62 / aspect))
  const z = mode === 'arc' ? 11.8 : 13.8
  return { y: 3.12, z, lookY: 1.08, fov: THREE.MathUtils.radToDeg(2 * Math.atan(visibleH / (2 * z))) }
}

function getWorldPerPixel(): number {
  if (!camera || !containerRef.value) return lastWorldPerPx
  const rect = containerRef.value.getBoundingClientRect()
  const w = Math.max(rect.width, 1)
  const fovRad = (camera.fov * Math.PI) / 180
  const visibleH = 2 * camera.position.z * Math.tan(fovRad / 2)
  const visibleW = visibleH * camera.aspect
  lastWorldPerPx = visibleW / w
  return lastWorldPerPx
}

function getSlotPlacement(track: number, tpl: BookTemplate, mode: ShelfLayoutMode) {
  const angle = mode === 'arc' ? track / ARC_RADIUS : 0
  const depth = mode === 'spine' ? tpl.zJitter : tpl.zJitter - 0.08
  const radius = ARC_RADIUS - depth
  const rotY = mode === 'spine' ? Math.PI / 2 : (mode === 'arc' ? 0.17 : 0.37) - angle + tpl.zJitter * 0.6
  const rotZ = mode === 'spine' ? 0 : tpl.leanZ
  return {
    x: mode === 'arc' ? Math.sin(angle) * radius : track,
    y: (Math.abs(Math.sin(rotZ)) * tpl.w) / 2,
    z: mode === 'arc' ? ARC_RADIUS - Math.cos(angle) * radius : depth,
    rotY,
    rotZ,
  }
}

function buildCabinet() {
  if (!scene || !renderer || !daylight) return
  cabinet?.dispose()
  daylight.setMood(props.stageMood)
  cabinet = createCabinet(
    props.stageMood,
    props.layoutMode === 'arc',
    Math.min(8, renderer.capabilities.getMaxAnisotropy()),
  )
  scene.add(cabinet.group)
  invalidate()
}

function disposeInstances() {
  setHoveredSlot(null)
  for (const inst of instances) {
    inst.group.removeFromParent()
    inst.aoMesh.removeFromParent()
    inst.hitMesh.removeFromParent()
    inst.aoMat.dispose()
  }
  instances = []
}

function disposeTemplatesAndInstances() {
  disposeInstances()
  coverQueue = []
  for (const tpl of frontCache.keys()) releaseCover(tpl)
  for (const tpl of templates) {
    tpl.spineTex.dispose()
    tpl.frontFaceMat.dispose()
    tpl.spineMat.dispose()
    tpl.edgeMat.dispose()
    tpl.boardGeom.dispose()
    tpl.spineGeom.dispose()
    tpl.pageGeom.dispose()
    tpl.headbandGeom.dispose()
    tpl.hitGeom.dispose()
    tpl.aoGeom.dispose()
  }
  templates = []
}

function buildTemplates() {
  if (!renderer) return
  invalidate()
  disposeTemplatesAndInstances()

  const books = props.books
  if (!books.length) return

  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)

  coverBump ??= createCoverBumpTexture()
  if (!pageTopTexSet) {
    pageTopTexSet = createPageBlockTextures(true)
  }
  if (!pageSideTexSet) {
    pageSideTexSet = createPageBlockTextures(false)
  }
  if (!headbandTex) {
    headbandTex = createHeadbandTexture()
  }
  if (!contactAoTex) {
    contactAoTex = createContactAoTexture()
  }
  if (!shelfPageTopMat) {
    shelfPageTopMat = new THREE.MeshStandardMaterial({
      map: pageTopTexSet.map,
      bumpMap: pageTopTexSet.bumpMap,
      bumpScale: 0.012,
      roughness: 0.94,
      metalness: 0.0,
    })
  }
  if (!shelfPageSideMat) {
    shelfPageSideMat = new THREE.MeshStandardMaterial({
      map: pageSideTexSet.map,
      bumpMap: pageSideTexSet.bumpMap,
      bumpScale: 0.012,
      roughness: 0.94,
      metalness: 0.0,
    })
  }
  if (!headbandMat) {
    headbandMat = new THREE.MeshStandardMaterial({
      map: headbandTex,
      roughness: 0.88,
      metalness: 0.0,
    })
  }
  if (!hitMat) {
    hitMat = new THREE.MeshBasicMaterial({ visible: false })
  }

  bookmarkMat ??= new THREE.MeshStandardMaterial({ color: 0xc42938, roughness: 0.86 })
  bookmarkGeom ??= new THREE.BoxGeometry(0.116, 0.215, 0.014)
  templates = books.map((book, bookIndex) => {
    const seed = hashString(book.id)
    // 以固定种子模拟不同开本，重复实例和切换布局时保持装帧一致。
    const h = 2.19 + unitRand(seed + 23) * 0.32
    const w = h * (0.672 + unitRand(seed + 11) * 0.04)
    const d = 0.225 + unitRand(seed + 37) * 0.126
    const zJitter = (unitRand(seed + 53) - 0.5) * 0.14
    const leanZ = (unitRand(seed + 71) - 0.5) * 0.02

    const spineCanvas = generateSpineCanvas(book)

    const spineTex = new THREE.CanvasTexture(spineCanvas)
    spineTex.colorSpace = THREE.SRGBColorSpace
    spineTex.anisotropy = maxAniso

    const edgeMat = new THREE.MeshStandardMaterial({ color: book.bgPrimary, roughness: 0.85 })
    const frontFaceMat = new THREE.MeshStandardMaterial({
      color: book.bgPrimary,
      bumpMap: coverBump,
      bumpScale: 0.012,
      roughness: 0.72,
    })
    const spineMat = new THREE.MeshStandardMaterial({ map: spineTex, roughness: 0.76 })

    // 封板共用小倒角几何体。压扁半圆书脊，减小正视时两侧文字的变形。
    const boardGeom = new RoundedBoxGeometry(w, h, COVER_T, 2, COVER_T * 0.46)
    const spineRadius = d / 2
    const spineGeom = new THREE.CylinderGeometry(spineRadius, spineRadius, h, 14, 1, false, Math.PI, Math.PI)
    spineGeom.scale(SPINE_ROUNDNESS, 1, 1)
    const pageGeom = new THREE.BoxGeometry(w - OVERHANG, h - OVERHANG * 2, d - COVER_T * 2)
    const headbandGeom = new THREE.BoxGeometry(0.052, 0.026, d - COVER_T * 2 - 0.012)
    // Resting oriented hitbox for flicker-free raycasting
    const hitGeom = new THREE.BoxGeometry(w + spineRadius * SPINE_ROUNDNESS, h + 0.04, d + 0.012)
    const aoGeom = new THREE.PlaneGeometry(w * 1.34, d * 3.1)

    const tpl: BookTemplate = {
      book,
      bookIndex,
      w,
      h,
      d,
      zJitter,
      leanZ,
      spineTex,
      frontFaceMat,
      spineMat,
      edgeMat,
      boardGeom,
      spineGeom,
      pageGeom,
      headbandGeom,
      hitGeom,
      aoGeom,
    }

    return tpl
  })
}

function visibleRadius() {
  if (!camera) return 6
  const half = camera.position.z * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect
  return (props.layoutMode === 'arc' ? Math.min(half, ARC_RADIUS * 1.2) : half) + 1.4
}
function trackAt(base: number) {
  return loops ? wrapSigned(base + scrollDist, ringTotalLen) : base + scrollDist
}
function clampTrack() {
  if (loops || !instances.length) return
  const limited = THREE.MathUtils.clamp(scrollDist, -instances[instances.length - 1].trackBase, 0)
  if (limited !== scrollDist) scrollVelocity = 0
  scrollDist = limited
}
function centerInstance() {
  return instances.reduce<BookInstance | undefined>(
    (best, inst) => (!best || Math.abs(trackAt(inst.trackBase)) < Math.abs(trackAt(best.trackBase)) ? inst : best),
    undefined,
  )
}
function buildEndlessRing(centerId?: string) {
  if (!shelfGroup || !hitGroup || !templates.length) return

  // 切换排法时保持当前视野中央的书，不把旧布局的滚动距离当作新书位。
  const target = centerId ?? centerInstance()?.template.book.id ?? props.focusId
  const centerBook = Math.max(
    0,
    templates.findIndex(tpl => tpl.book.id === target),
  )
  disposeInstances()
  const mode = props.layoutMode
  const tplCount = templates.length
  // 展廊按开本宽度留缝，书脊按厚度紧排。每个周期包含完整书列，避免接缝错序。
  const advances = templates.map((curr, i) => {
    const next = templates[(i + 1) % tplCount]
    if (mode === 'spine') return (curr.d + next.d) / 2 + 0.014
    return (curr.w + next.w) / 2 + (mode === 'arc' ? 0.19 : 0.17)
  })
  const periodLen = advances.reduce((sum, value) => sum + value, 0)
  // 小书库无需循环复制书籍，足够填满视口才允许无缝循环。
  ringTotalLen = periodLen
  loops = periodLen > 2 * visibleRadius()
  scrollDist = -advances.slice(0, centerBook).reduce((sum, value) => sum + value, 0)
  scrollVelocity = 0

  // Precompute cumulative track position centered on shelf
  const pageMats = [
    shelfPageSideMat!,
    shelfPageSideMat!,
    shelfPageTopMat!,
    shelfPageTopMat!,
    shelfPageSideMat!,
    shelfPageSideMat!,
  ]
  let cursor = 0
  for (let slot = 0; slot < tplCount; slot += 1) {
    const tpl = templates[slot]
    const trackBase = cursor
    cursor += advances[slot]

    const group = new THREE.Group()

    // Front cover board
    const frontMesh = new THREE.Mesh(tpl.boardGeom, [
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.frontFaceMat,
      tpl.edgeMat,
    ])
    frontMesh.position.set(0, tpl.h / 2, tpl.d / 2 - COVER_T / 2)
    frontMesh.castShadow = true
    frontMesh.receiveShadow = true
    group.add(frontMesh)

    // Back cover board
    // 书架视角看不到封底，使用统一书衣色，封底细节由预览负责。
    const backMesh = new THREE.Mesh(tpl.boardGeom, tpl.edgeMat)
    backMesh.position.set(0, tpl.h / 2, -(tpl.d / 2 - COVER_T / 2))
    backMesh.castShadow = true
    backMesh.receiveShadow = true
    group.add(backMesh)

    // Continuous wrapped curved spine (capped top & bottom)
    const spineMesh = new THREE.Mesh(tpl.spineGeom, [tpl.spineMat, tpl.edgeMat, tpl.edgeMat])
    spineMesh.position.set(-tpl.w / 2, tpl.h / 2, 0)
    spineMesh.castShadow = true
    spineMesh.receiveShadow = true
    group.add(spineMesh)

    // Recessed cream stacked page block
    const pageMesh = new THREE.Mesh(tpl.pageGeom, pageMats)
    pageMesh.position.set(-OVERHANG / 2, tpl.h / 2, 0)
    pageMesh.receiveShadow = true
    group.add(pageMesh)

    // Headband & tailband woven cloth strips tucked behind spine top/bottom
    const headMesh = new THREE.Mesh(tpl.headbandGeom, headbandMat!)
    headMesh.position.set(-tpl.w / 2 + 0.022, tpl.h - OVERHANG + 0.008, 0)
    group.add(headMesh)

    const tailMesh = new THREE.Mesh(tpl.headbandGeom, headbandMat!)
    tailMesh.position.set(-tpl.w / 2 + 0.022, OVERHANG - 0.008, 0)
    group.add(tailMesh)

    const progress = tpl.book.progress ?? 0
    if (progress > 0 && progress < 1) {
      const ribbon = new THREE.Mesh(bookmarkGeom!, bookmarkMat!)
      ribbon.position.set(tpl.w * 0.28, tpl.h + 0.05, (0.5 - progress) * (tpl.d - 2 * COVER_T))
      ribbon.rotation.set(-0.15, -0.36, -0.12)
      group.add(ribbon)
    }

    // Contact AO strip resting on shelf wood surface directly beneath this volume
    const aoMat = new THREE.MeshBasicMaterial({
      map: contactAoTex!,
      transparent: true,
      opacity: 0.5,
      depthWrite: false,
    })
    const aoMesh = new THREE.Mesh(tpl.aoGeom, aoMat)
    aoMesh.rotation.x = -Math.PI / 2
    aoMesh.renderOrder = 1
    shelfGroup.add(aoMesh)

    // Flicker-free resting hitbox
    const hitMesh = new THREE.Mesh(tpl.hitGeom, hitMat!)
    hitMesh.userData.slotIndex = slot
    hitGroup.add(hitMesh)

    const wrapped = trackAt(trackBase)
    const place = getSlotPlacement(wrapped, tpl, mode)

    group.position.set(place.x, place.y, place.z)
    group.rotation.set(0, place.rotY, place.rotZ)
    shelfGroup.add(group)

    instances.push({
      slotIndex: slot,
      template: tpl,
      trackBase,
      group,
      aoMesh,
      aoMat,
      hitMesh,
      lastWrapped: wrapped,
      spring: {
        x: place.x,
        vx: 0,
        y: place.y,
        vy: 0,
        z: place.z,
        vz: 0,
        rx: 0,
        vrx: 0,
        ry: place.rotY,
        vry: 0,
        rz: place.rotZ,
        vrz: 0,
      },
    })
  }

  activeSlotForKb = centerBook
  invalidate()
}

function updateCameraFraming() {
  const container = containerRef.value
  if (!container || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  camera.aspect = w / h
  const cfg = getCameraConfig(props.layoutMode)
  camera.fov = cfg.fov
  camera.position.set(0, cfg.y, cfg.z)
  camera.lookAt(0, cfg.lookY, 0)
  camera.updateProjectionMatrix()
  camera.updateMatrixWorld()
  invalidate()
}

function resizeRenderer() {
  const container = containerRef.value
  if (!container || !renderer || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  const dpr = Math.min(window.devicePixelRatio || 1, profiles[props.quality].dpr)
  renderer.setPixelRatio(dpr)
  renderer.setSize(w, h, false)
  updateCameraFraming()
  if (instances.length && loops !== ringTotalLen > visibleRadius() * 2) buildEndlessRing()
}

function stepSpring(
  val: number,
  vel: number,
  target: number,
  stiffness: number,
  damping: number,
  dt: number,
): [number, number] {
  const force = (target - val) * stiffness
  const nextVel = (vel + force * dt) * Math.exp(-damping * dt)
  return [val + nextVel * dt, nextVel]
}

function updateCursorStyle() {
  if (!containerRef.value) return
  if (isDragging) {
    containerRef.value.style.cursor = 'grabbing'
  } else if (hoveredSlot !== null) {
    containerRef.value.style.cursor = 'pointer'
  } else {
    containerRef.value.style.cursor = 'grab'
  }
}

function setHoveredSlot(slot: number | null) {
  if (hoveredSlot === slot) return
  hoveredSlot = slot
  invalidate()
  if (slot !== null && instances[slot]) {
    const inst = instances[slot]
    activeSlotForKb = slot
    emit('hover-change', inst.template.book, inst.template.bookIndex)
  } else {
    emit('hover-change', null, null)
  }
  updateCursorStyle()
}

function updateRaycast() {
  if (!camera || !hitGroup || !pointerInStage || isDragging) return
  raycaster.setFromCamera(pointerNdc, camera)
  const hits = raycaster.intersectObjects(hitGroup.children, false)
  if (hits.length > 0) {
    const idx = Number(hits[0].object.userData.slotIndex)
    if (Number.isInteger(idx) && idx >= 0 && idx < instances.length) {
      setHoveredSlot(idx)
      return
    }
  }
  setHoveredSlot(null)
}

function renderLoop(now: number) {
  rafId = null
  if (disposed || props.paused || isTabHidden || !renderer || !scene || !camera) return

  const rawDt = lastFrameTime ? (now - lastFrameTime) / 1000 : 0.016
  lastFrameTime = now
  const dt = Math.min(Math.max(rawDt, 0.001), 0.05)
  settleTime -= dt
  if (scrollVelocity) invalidate()

  // Inertial glide for endless left-mouse drag & wheel scrolling
  if (!isDragging) {
    scrollDist += scrollVelocity * dt
    scrollVelocity *= Math.exp(-3.8 * dt)
    if (Math.abs(scrollVelocity) < 0.004) scrollVelocity = 0
  }
  clampTrack()
  cabinet?.scroll(scrollDist)
  const mode = props.layoutMode
  const count = instances.length
  const radius = visibleRadius()
  const waveAmp = WAVE_MULTIPLIERS[props.wavePreset]

  // Update exact wrapped hitboxes first so raycast matches live scroll positions
  for (let i = 0; i < count; i += 1) {
    const inst = instances[i]
    const wrapped = trackAt(inst.trackBase)
    const place = getSlotPlacement(wrapped, inst.template, mode)
    // 大书库的首尾册不能从弧背绕回视野或被误选。
    inst.group.visible = inst.aoMesh.visible = Math.abs(wrapped) < radius
    inst.hitMesh.layers.mask = inst.group.visible ? 1 : 0
    const offset = (inst.template.d * SPINE_ROUNDNESS) / 4
    inst.hitMesh.position.set(
      place.x - Math.cos(place.rotY) * offset,
      place.y + inst.template.h / 2,
      place.z + Math.sin(place.rotY) * offset,
    )
    inst.hitMesh.rotation.set(0, place.rotY, place.rotZ)
  }

  hitGroup?.updateMatrixWorld()
  if (pointerInStage && !isDragging && Math.abs(scrollVelocity) < 4.5) {
    updateRaycast()
  }

  const activeIdx = hoveredSlot
  let visibleCovers = 0
  for (let i = 0; i < count; i += 1) {
    const inst = instances[i]
    const tpl = inst.template
    const s = inst.spring
    const wrapped = trackAt(inst.trackBase)
    if (!inst.group.visible) {
      inst.lastWrapped = Infinity
      continue
    }
    if (mode !== 'spine' || activeIdx === i) {
      useCover(tpl)
      visibleCovers++
    }
    const place = getSlotPlacement(wrapped, tpl, mode)

    // Detect off-screen wrap seam -> SNAP immediately so books never fly across the shelf
    const jumped = Math.abs(wrapped - inst.lastWrapped) > ringTotalLen * 0.35
    inst.lastWrapped = wrapped

    let tx = place.x
    let ty = place.y
    let tz = place.z
    let trx = 0
    let tryAngle = place.rotY
    let trz = place.rotZ
    const stiffness = 178
    const damping = 21

    if (activeIdx !== null) {
      const delta = loops ? shortestRingDelta(i, activeIdx, count) : i - activeIdx
      const distance = Math.abs(delta)
      if (!distance) {
        // 沿视线抽书，边缘册向内收拢。只移动实体，不额外缩放或打光。
        const pull = mode === 'spine' ? 1.16 + waveAmp * 0.14 : 0.88 * waveAmp
        const depth = camera.position.z - place.z
        const halfView = depth * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect
        const limit = Math.max(0, halfView * (1 - pull / depth) - tpl.w / 2 - 0.16)
        tx = THREE.MathUtils.clamp(place.x * (1 - pull / depth), -limit, limit)
        ty = 0.12 * waveAmp
        tz += pull
        trx = -0.052
        tryAngle = -Math.atan2(tx, depth - pull) + 0.055
        trz = 0
      } else if (distance <= 3 && mode !== 'spine') {
        // 邻册只略微侧让，底边仍落在木板上。
        const shift = Math.sign(delta) * (4 - distance) * 0.028 * waveAmp
        const adjacent = getSlotPlacement(wrapped + shift, tpl, mode)
        tx = adjacent.x
        tz = adjacent.z
        tryAngle = adjacent.rotY - shift * 0.45
      }
    }

    // 越过循环接缝时直接复位；拖动时只锁定水平轴，避免书本落后于指针。
    const snap = jumped || prefersReducedMotion
    if (snap || isDragging) {
      s.x = tx
      s.vx = 0
    } else {
      ;[s.x, s.vx] = stepSpring(s.x, s.vx, tx, stiffness, damping, dt)
    }
    if (snap) {
      s.y = ty
      s.z = tz
      s.rx = trx
      s.ry = tryAngle
      s.rz = trz
      s.vy = s.vz = s.vrx = s.vry = s.vrz = 0
    } else {
      ;[s.y, s.vy] = stepSpring(s.y, s.vy, ty, stiffness, damping, dt)
      ;[s.z, s.vz] = stepSpring(s.z, s.vz, tz, stiffness, damping, dt)
      ;[s.rx, s.vrx] = stepSpring(s.rx, s.vrx, trx, stiffness, damping, dt)
      ;[s.ry, s.vry] = stepSpring(s.ry, s.vry, tryAngle, stiffness, damping, dt)
      ;[s.rz, s.vrz] = stepSpring(s.rz, s.vrz, trz, stiffness, damping, dt)
    }

    // 紧排时先沿书脊方向抽出，再转向读者；归位按相反顺序，避免横穿邻册。
    const turn = mode === 'spine' ? THREE.MathUtils.smoothstep(s.z - place.z, 0.81, 1.24) : 1
    const x = THREE.MathUtils.lerp(place.x, s.x, turn)
    const ry = THREE.MathUtils.lerp(place.rotY, s.ry, turn)
    inst.group.position.set(x, s.y, s.z)
    inst.group.rotation.set(s.rx, ry, s.rz)

    const lift = THREE.MathUtils.clamp(s.y / 0.2, 0, 1)
    const angle = mode === 'arc' ? wrapped / ARC_RADIUS : 0
    const edge = ARC_RADIUS - (ARC_RADIUS - SHELF_FRONT) * Math.cos(angle)
    inst.aoMesh.position.set(x, 0.003, Math.min(s.z, edge - tpl.d * 1.55))
    inst.aoMesh.rotation.set(-Math.PI / 2, 0, ry)
    inst.aoMesh.scale.set(1, 1 + lift * 0.3, 1)
    const frontExtent = (Math.abs(Math.sin(ry)) * tpl.w) / 2 + tpl.d / 2
    const contact = 1 - THREE.MathUtils.smoothstep(s.z + frontExtent, edge - 0.22, edge)
    inst.aoMat.opacity = (mode === 'spine' ? 0.36 : 0.55) * (1 - lift * 0.85) * contact
  }

  for (const tpl of frontCache.keys()) {
    if (frontCache.size <= Math.max(visibleCovers, profiles[props.quality].cache)) break
    releaseCover(tpl)
  }
  loadImages()
  renderer.render(scene, camera)
  if (settleTime > 0 || scrollVelocity) scheduleFrame()
  else {
    lastFrameTime = 0
    if (!isDragging) notifyCenter(centerInstance()?.template.book)
  }
}

function initScene() {
  const canvas = canvasRef.value
  const container = containerRef.value
  if (!canvas || !container) return

  try {
    // 在同一画布上探测 WebGL2，禁用硬件加速时直接进入降级路径。
    const context = canvas.getContext('webgl2', {
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    })
    if (!context) {
      webglSupported.value = false
      return
    }
    renderer = new THREE.WebGLRenderer({ canvas, context })
  } catch {
    webglSupported.value = false
    return
  }

  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.shadowMap.enabled = props.quality !== 'low'
  renderer.shadowMap.type = THREE.PCFShadowMap
  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(22, 1, 0.1, 60)
  daylight = createDaylight(scene)
  shelfGroup = new THREE.Group()
  hitGroup = new THREE.Group()
  scene.add(shelfGroup)
  scene.add(hitGroup)

  buildCabinet()
  resizeRenderer()
  buildTemplates()
  buildEndlessRing()
  updateCursorStyle()

  canvas.addEventListener('webglcontextlost', handleContextLost, false)
  resizeObserver = new ResizeObserver(() => resizeRenderer())
  resizeObserver.observe(container)

  invalidate()
}

function handleContextLost(event: Event) {
  event.preventDefault()
  webglSupported.value = false
  disposeTemplatesAndInstances()
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

function handlePointerDown(e: PointerEvent) {
  if (props.paused || isDragging || !webglSupported.value || (e.button !== 0 && e.pointerType === 'mouse')) return
  handlePointerMove(e)
  isDragging = true
  activePointerId = e.pointerId
  dragMoved = false
  dragStartX = e.clientX
  dragStartScroll = scrollDist
  scrollVelocity = 0
  dragSamples = [{ x: e.clientX, t: performance.now() }]
  lastWorldPerPx = getWorldPerPixel()
  containerRef.value?.setPointerCapture?.(e.pointerId)
  updateCursorStyle()
}

function handlePointerMove(e: PointerEvent) {
  if (props.paused || !webglSupported.value || (isDragging && e.pointerId !== activePointerId)) return
  const container = containerRef.value
  if (!container) return
  const rect = container.getBoundingClientRect()
  const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1
  const ny = -(((e.clientY - rect.top) / rect.height) * 2 - 1)
  pointerNdc.set(nx, ny)
  pointerInStage = true

  if (isDragging && activePointerId === e.pointerId) {
    const dx = e.clientX - dragStartX
    if (Math.abs(dx) > 5) {
      if (!dragMoved) {
        dragMoved = true
        setHoveredSlot(null)
      }
    }
    if (dragMoved) {
      // 1:1 tactile drag locking books right beneath the cursor
      scrollDist = dragStartScroll + dx * lastWorldPerPx * 1.06
      clampTrack()
      invalidate()
      const now = performance.now()
      dragSamples.push({ x: e.clientX, t: now })
      while (dragSamples.length > 2 && now - dragSamples[0].t > 120) {
        dragSamples.shift()
      }
    }
    return
  }

  if (webglSupported.value) updateRaycast()
}

function finishDrag(e: PointerEvent) {
  if (!isDragging || (activePointerId !== null && e.pointerId !== activePointerId)) return
  const wasClick = !dragMoved && e.type !== 'pointercancel'
  isDragging = false
  try {
    containerRef.value?.releasePointerCapture?.(e.pointerId)
  } catch {
    // ignore if already released
  }
  activePointerId = null
  invalidate()

  if (wasClick) {
    // Ensure fresh hit check under click point
    if (webglSupported.value) {
      updateRaycast()
      if (hoveredSlot !== null && instances[hoveredSlot]) {
        const inst = instances[hoveredSlot]
        emit('select', inst.template.book, inst.template.bookIndex)
      }
    }
  } else if (dragSamples.length >= 2 && !prefersReducedMotion && e.type !== 'pointercancel') {
    const first = dragSamples[0]
    const last = dragSamples[dragSamples.length - 1]
    const dtMs = Math.max(16, last.t - first.t)
    const pxPerSec = ((last.x - first.x) / dtMs) * 1000
    scrollVelocity = THREE.MathUtils.clamp(pxPerSec * lastWorldPerPx * 1.06, -24, 24)
  }
  dragSamples = []
  updateCursorStyle()
}

function handlePointerLeave() {
  pointerInStage = false
  if (!isDragging) {
    setHoveredSlot(null)
  }
}

function handleWheel(e: WheelEvent) {
  if (props.paused || e.ctrlKey || isDragging) return
  const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY
  if (Math.abs(delta) < 1) return
  e.preventDefault()
  if (!webglSupported.value) {
    fallbackRow.value?.scrollBy({ left: delta })
    return
  }
  setHoveredSlot(null)
  if (prefersReducedMotion) scrollDist -= delta * lastWorldPerPx
  else scrollVelocity = THREE.MathUtils.clamp(scrollVelocity - delta * 0.042, -22, 22)
  invalidate()
}

function notifyCenter(book?: ShelfBookData) {
  if (!book || lastCenterId === book.id) return
  lastCenterId = book.id
  emit('center-change', book)
}

// 外部恢复仅居中，不触发选书或悬浮；布局变化后也保留焦点。
function centerOn(id?: string) {
  if (!id) return
  const index = props.books.findIndex(book => book.id === id)
  if (index < 0) return
  if (!webglSupported.value) {
    fallbackRow.value?.children[index]?.scrollIntoView({ inline: 'center', block: 'nearest' })
    notifyCenter(props.books[index])
    return
  }
  if (!instances[index]) return
  pointerInStage = false
  clearFocus()
  activeSlotForKb = index
  scrollDist = -instances[index].trackBase
  scrollVelocity = 0
  invalidate()
}

function focusStep(dir: -1 | 1) {
  if (!webglSupported.value) {
    const count = props.books.length
    if (!count) return
    const current =
      fallbackHovered.value ??
      Math.max(
        0,
        props.books.findIndex(book => book.id === lastCenterId),
      )
    const next = (current + dir + count) % count
    setFallbackHover(next)
    centerOn(props.books[next].id)
    return
  }
  if (!instances.length) return
  pointerInStage = false
  const current = hoveredSlot ?? centerInstance()?.slotIndex ?? activeSlotForKb
  const nextSlot = (current + dir + instances.length) % instances.length
  const targetInst = instances[nextSlot]
  const wrapped = trackAt(targetInst.trackBase)
  scrollDist -= wrapped
  scrollVelocity = 0
  setHoveredSlot(nextSlot)
}

function clearFocus() {
  setHoveredSlot(null)
  if (!webglSupported.value) setFallbackHover(null)
}

function handleKeydown(e: KeyboardEvent) {
  if (props.paused || e.defaultPrevented || e.altKey || e.metaKey || e.ctrlKey) return
  if (
    e.target instanceof HTMLElement &&
    (e.target.isContentEditable || e.target.closest('input,textarea,select,[role="slider"]'))
  )
    return
  if (e.key === 'Enter' && e.target instanceof HTMLButtonElement) return
  if (e.key === 'ArrowLeft') {
    e.preventDefault()
    focusStep(-1)
  } else if (e.key === 'ArrowRight') {
    e.preventDefault()
    focusStep(1)
  } else if (e.key === 'Enter' && !webglSupported.value && fallbackHovered.value !== null) {
    emit('select', props.books[fallbackHovered.value], fallbackHovered.value)
  } else if (e.key === 'Enter' && hoveredSlot !== null && instances[hoveredSlot]) {
    const inst = instances[hoveredSlot]
    emit('select', inst.template.book, inst.template.bookIndex)
  }
}

function handleVisibilityChange() {
  isTabHidden = document.visibilityState === 'hidden'
  if (!isTabHidden) invalidate()
}

// 无 WebGL 时沿用同一批书衣贴图，只在首次挂载或切换布局时绘制。
const fallbackRow = ref<HTMLElement | null>(null)
let fallbackTimer: ReturnType<typeof setTimeout> | undefined
function onFallbackScroll() {
  clearTimeout(fallbackTimer)
  fallbackTimer = setTimeout(() => {
    const row = fallbackRow.value
    if (!row || props.paused || !row.children.length) return
    const middle = row.scrollLeft + row.clientWidth / 2
    const offset = (child: HTMLElement) => Math.abs(child.offsetLeft + child.offsetWidth / 2 - middle)
    const children = Array.from(row.children) as HTMLElement[]
    const nearest = children.reduce((a, b) => (offset(a) < offset(b) ? a : b))
    notifyCenter(props.books[children.indexOf(nearest)])
  }, 140)
}
const vPrint = {
  mounted(canvas: HTMLCanvasElement, { value: book }: { value: ShelfBookData }) {
    const print = props.layoutMode === 'spine' ? generateSpineCanvas(book) : generateFrontCoverCanvas(book)
    canvas.width = print.width
    canvas.height = print.height
    canvas.getContext('2d')?.drawImage(print, 0, 0)
  },
}
function setFallbackHover(index: number | null) {
  fallbackHovered.value = index
  emit('hover-change', index === null ? null : props.books[index], index)
}

watch([() => props.books, () => props.quality], () => {
  const target = props.focusId ?? centerInstance()?.template.book.id ?? lastCenterId
  clearFocus()
  if (webglSupported.value && scene && renderer) {
    renderer.shadowMap.enabled = props.quality !== 'low'
    resizeRenderer()
    buildTemplates()
    buildEndlessRing(target)
  } else void nextTick(() => centerOn(target))
})

watch(
  () => props.focusId,
  id => centerOn(id),
  { flush: 'post' },
)
watch(
  () => props.paused,
  paused => {
    if (!paused) invalidate()
    else {
      isDragging = false
      activePointerId = null
      scrollVelocity = 0
    }
  },
)
watch(fallbackRow, row => {
  if (row) centerOn(props.focusId || lastCenterId || props.books[0]?.id)
})

watch(
  () => props.layoutMode,
  () => {
    clearFocus()
    scrollVelocity = 0
    cabinet?.setCurved(props.layoutMode === 'arc')
    updateCameraFraming()
    if (webglSupported.value && scene) {
      buildEndlessRing()
    } else void nextTick(() => centerOn(lastCenterId))
  },
)

watch(
  () => props.stageMood,
  () => {
    if (!webglSupported.value || !scene || !renderer) return
    buildCabinet()
  },
)

defineExpose({ focusStep, clearFocus })

onMounted(() => {
  initScene()
  window.addEventListener('keydown', handleKeydown)
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onBeforeUnmount(() => {
  disposed = true
  clearTimeout(fallbackTimer)
  window.removeEventListener('keydown', handleKeydown)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
  resizeObserver?.disconnect()
  resizeObserver = null
  canvasRef.value?.removeEventListener('webglcontextlost', handleContextLost)

  disposeTemplatesAndInstances()
  cabinet?.dispose()
  daylight?.dispose()
  coverBump?.dispose()
  pageTopTexSet?.dispose()
  pageSideTexSet?.dispose()
  headbandTex?.dispose()
  contactAoTex?.dispose()
  shelfPageTopMat?.dispose()
  shelfPageSideMat?.dispose()
  headbandMat?.dispose()
  bookmarkMat?.dispose()
  bookmarkGeom?.dispose()
  hitMat?.dispose()
  renderer?.dispose()
  renderer = null
  scene = null
  camera = null
})
</script>

<template>
  <div
    ref="containerRef"
    class="manga-shelf-3d"
    :class="[`manga-shelf-3d--${stageMood}`, { 'is-fallback': !webglSupported }]"
    @pointerdown="handlePointerDown"
    @pointermove="handlePointerMove"
    @pointerup="finishDrag"
    @pointercancel="finishDrag"
    @pointerleave="handlePointerLeave"
    @wheel="handleWheel"
  >
    <canvas v-if="webglSupported" ref="canvasRef" class="manga-shelf-3d__canvas" />

    <!-- WebGL 不可用时的 CSS 3D 降级书架 -->
    <div v-else class="manga-shelf-3d__fallback" :class="`fallback--${layoutMode}`">
      <div ref="fallbackRow" class="fallback-row" @scroll="onFallbackScroll" @mouseleave="setFallbackHover(null)">
        <button
          v-for="(book, idx) in books"
          :key="`${book.id}-${layoutMode}`"
          type="button"
          class="fallback-book"
          :aria-label="book.title"
          :class="{ 'is-peak': fallbackHovered === idx, reading: book.progress && book.progress < 1 }"
          @mouseenter="setFallbackHover(idx)"
          @focus="setFallbackHover(idx)"
          @blur="setFallbackHover(null)"
          @click="emit('select', book, idx)"
        >
          <img
            v-if="book.coverUrl && layoutMode !== 'spine'"
            :src="book.coverUrl"
            :alt="book.title"
            loading="lazy"
            draggable="false"
          />
          <canvas v-else v-print="book" />
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.manga-shelf-3d {
  position: relative;
  overflow: hidden;
  block-size: 100%;
  cursor: grab;
  inline-size: 100%;
  touch-action: pan-y;
  user-select: none;
}

.manga-shelf-3d__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

.is-fallback {
  touch-action: auto;
  background: var(--mp-muted);
}

.manga-shelf-3d__fallback {
  --board: #c4a98a;
  --wall: #ded6c8;

  position: relative;
  block-size: 100%;
  container-type: size;
  background:
    linear-gradient(
      180deg,
      rgba(24, 18, 13, 0.25),
      transparent 20%,
      transparent 46%,
      rgba(24, 18, 13, 0.25) 78%,
      transparent
    ),
    var(--wall);
}

.manga-shelf-3d--obsidian .manga-shelf-3d__fallback {
  --board: #644b3b;
  --wall: #504a44;
}

.manga-shelf-3d__fallback::before {
  position: absolute;
  block-size: 9%;
  inset-block-start: 69%;
  inset-inline: 0;
  background:
    linear-gradient(
      180deg,
      rgba(20, 15, 12, 0.24),
      transparent 53%,
      rgba(255, 255, 255, 0.2) 55%,
      transparent 59%,
      rgba(24, 16, 9, 0.1)
    ),
    var(--board);
  box-shadow: 0 15px 32px rgba(25, 19, 12, 0.28);
  content: '';
}

.fallback-row {
  position: absolute;
  display: flex;
  align-items: flex-end;
  gap: 2cqh;
  inset: 0;
  overflow-x: auto;
  padding-block-end: 28cqh;
  padding-inline: max(2cqh, 50cqw - min(16cqh, 32cqw));
  scrollbar-width: thin;
}

.fallback-book {
  position: relative;
  flex: none;
  min-inline-size: 0;
  overflow: hidden;
  padding: 0;
  border-radius: 2px 4px 4px 2px;
  aspect-ratio: 600 / 860;
  block-size: min(47cqh, 92cqw);
  box-shadow: 4px 5px 8px rgba(27, 22, 16, 0.28);
  transform: perspective(1000px) rotateY(16deg);
  transform-origin: bottom;
  transition: transform 0.24s ease;
}

.fallback-book:nth-child(3n) {
  block-size: min(49cqh, 96cqw);
}

.fallback--spine .fallback-row {
  gap: 2px;
  padding-inline: calc(50cqw - 2.8cqh);
}

.fallback-book.reading::after {
  position: absolute;
  content: '';
  top: 0;
  right: 14%;
  width: min(12px, 27%);
  height: 12%;
  background: #c42938;
  clip-path: polygon(0 0, 100% 0, 100% 100%, 50% 80%, 0 100%);
}

.fallback--spine .fallback-book {
  aspect-ratio: 1 / 8;
  transform: none;
}

.fallback--arc .fallback-row {
  perspective: 80cqh;
}

.fallback--arc .fallback-book {
  transform: rotateY(8deg);
}

.fallback-book.is-peak {
  z-index: 1;
  transform: translateY(-2cqh) scale(1.05);
}

.fallback-book :is(canvas, img) {
  display: block;
  block-size: 100%;
  inline-size: 100%;
  object-fit: cover;
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .fallback-book {
    transition: none;
  }
}
</style>
