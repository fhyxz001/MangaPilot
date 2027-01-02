<script setup lang="ts">
import * as THREE from 'three'
import { sampleShelfFrame } from './shelfMetrics'
import { createShelfRuntime } from './shelfRuntime'
import { useShelfRuntime } from './useShelfRuntime'
import { bookModelKey, groupBookFaces } from './bookMeshes'
import { bookAppearance, bookmarkColor, printReadingMark } from './bookAppearance'
import { buildBookBody, createBookProjection, JACKET_T, SPINE_LIP, type NearBookLevel } from './nearBookLod'
import {
  clampArcSpread,
  clampSensitivity,
  isDiscreteWheelTick,
  projectShelfBook,
  spineDockResponse,
  startShelfMotion,
  tapTolerance,
} from './shelfMotion'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateFrontCoverCanvas,
  generateObiBackCanvas,
  generateObiFrontCanvas,
  generateObiSpineCanvas,
  generateSpineCanvas,
  getObiPalette,
  isUnreadBook,
} from './coverArt'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import {
  ARC_RADIUS,
  SHELF_FRONT,
  createBookendPair,
  createCabinet,
  createDaylight,
  createRoomEnvMap,
} from './shelfScene'
import {
  createContactAoTexture,
  createCoverBumpTexture,
  createCoverRoughnessTexture,
  createForeEdgeTexture,
  createHeadbandTexture,
  createPageBlockTextures,
  createSpineCreaseBumpTexture,
  createSpotUvRoughnessTexture,
} from './shelfTextures'
import type { ShelfBookData, ShelfLayoutMode, StageMood, WavePreset } from './types'
import type { StoreFinish } from './shelfState'

const props = withDefaults(
  defineProps<{
    books: ShelfBookData[]
    layoutMode?: ShelfLayoutMode
    stageMood?: StageMood
    finish?: StoreFinish
    wavePreset?: WavePreset
    paused?: boolean
    /** 预览只取走一本书，其他书保持原位；共享封面队列仍可继续为预览加载。 */
    heldId?: string
    focusId?: string
    quality?: 'low' | 'standard' | 'high'
    /** 动效开关与画质解耦：true 跳过弹簧、惯性与布局变形。 */
    still?: boolean
    /** 拖拽与滚轮灵敏度倍率（钳制至 0.4..2.5）。 */
    sensitivity?: number
  }>(),
  {
    layoutMode: 'gallery',
    stageMood: 'obsidian',
    wavePreset: 'dramatic',
    paused: false,
    quality: 'standard',
    still: false,
    sensitivity: 1,
  },
)

const emit = defineEmits<{
  (e: 'hover-change', book: ShelfBookData | null, index: number | null): void
  (e: 'select', book: ShelfBookData, index: number): void
  (e: 'center-change', book: ShelfBookData): void
  (e: 'quick', book: ShelfBookData, coords: { x: number; y: number }): void
}>()

// 可见正面不能被逐出；仅将剩余显存预算给离开视野的最近使用贴图。
const profiles = {
  low: { width: 320, budgetMiB: 6 },
  standard: { width: 480, budgetMiB: 20 },
  high: { width: 720, budgetMiB: 48 },
}

// 参考真实日本漫画单行本：平装无线胶订 + 外包护封（カバー），零飘口、无精装堵头布。
const SPINE_LIFT = 0.34
// 未读新书底部环绕腰封（帯 / おび）纸带浮起间隙与高度占比
const OBI_OFFSET = 0.0085
const OBI_RATIO = 0.19

const WAVE_MULTIPLIERS: Record<WavePreset, number> = {
  gentle: 0.72,
  dramatic: 1.0,
  surge: 1.28,
}

const containerRef = ref<HTMLElement | null>(null)
const runtime = useShelfRuntime(createShelfRuntime)
const host = ref<HTMLElement>()
let layer: ReturnType<typeof runtime.attach>
const webglSupported = ref(true)
const hoverIndex = ref<number | null>(null)
const spineBook = computed(() =>
  props.layoutMode === 'spine' && !props.paused && hoverIndex.value !== null ? props.books[hoverIndex.value] : null,
)
const spineProgressLabel = computed(() => {
  const p = spineBook.value?.progress
  if (typeof p !== 'number' || !Number.isFinite(p)) return ''
  return `${Math.round(THREE.MathUtils.clamp(p, 0, 1) * 100)}%`
})
const thumbFailedId = ref('')
watch(
  () => spineBook.value?.id,
  () => {
    thumbFailedId.value = ''
  },
)

function updateHover(index: number | null) {
  hoverIndex.value = index
  emit('hover-change', index === null ? null : props.books[index], index)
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
  spineTex?: THREE.CanvasTexture
  anisotropy: number
  appearance: ReturnType<typeof bookAppearance>
  frontFaceMat: THREE.MeshStandardMaterial
  spineMat: THREE.MeshStandardMaterial
  edgeMat: THREE.MeshStandardMaterial
  // Shared per-template geometries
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
  scale: number
  vscale: number
}

interface BookInstance {
  slotIndex: number
  template: BookTemplate
  trackBase: number
  group: THREE.Group
  level?: NearBookLevel
  bodies: Partial<Record<NearBookLevel, ReturnType<typeof buildBookBody>>>
  releaseDetails?: () => void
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
let envMapHandle: ReturnType<typeof createRoomEnvMap> | null = null
let bookends: ReturnType<typeof createBookendPair> | null = null
let shelfGroup: THREE.Group | null = null
let hitGroup: THREE.Group | null = null
let coverBump: THREE.CanvasTexture | null = null
let coverRoughness: THREE.CanvasTexture | null = null
let spotUvRoughness: THREE.CanvasTexture | null = null
let spineCreaseBump: THREE.CanvasTexture | null = null
let headbandTex: THREE.CanvasTexture | null = null
let headbandMat: THREE.MeshStandardMaterial | null = null
const foreEdgeMats = new Map<string, { mat: THREE.MeshStandardMaterial; tex: ReturnType<typeof createForeEdgeTexture> }>()
let pageTopTexSet: ReturnType<typeof createPageBlockTextures> | null = null
let pageSideTexSet: ReturnType<typeof createPageBlockTextures> | null = null
let contactAoTex: THREE.CanvasTexture | null = null
let shelfPageTopMat: THREE.MeshStandardMaterial | null = null
let shelfPageSideMat: THREE.MeshStandardMaterial | null = null
let spineEdgeMat: THREE.MeshStandardMaterial | null = null
let hitMat: THREE.MeshBasicMaterial | null = null
let templates: BookTemplate[] = []
let instances: BookInstance[] = []
let ringTotalLen = 0
let loops = false
let lastCenterId = ''
let bookmarkMat: THREE.MeshStandardMaterial | null = null
let bookmarkGeom: THREE.BufferGeometry | null = null

let lastFrameTime = 0
let hasFrame = false
let motion: ReturnType<typeof startShelfMotion> | undefined
let curve = Number(props.layoutMode === 'arc')
let arcSpread = 1
let arcSpreadTarget = 1
let grain = 0
let grainOffset = 0
let reframeHeld = false
const blocked = computed(() => props.paused || !!props.heldId)
const clampedSensitivity = computed(() => clampSensitivity(props.sensitivity))
const motionPreference = window.matchMedia?.('(prefers-reduced-motion: reduce)')
const prefersReducedMotionRef = ref(!!motionPreference?.matches)
const motionReduced = computed(() => Boolean(props.still) || prefersReducedMotionRef.value)
// 空闲后停止重复绘制和阴影采样，操作与异步贴图加载会重新唤醒。
let settleTime = 0
function scheduleFrame() {
  if (!disposed && webglSupported.value && !blocked.value && !document.hidden) layer?.invalidate()
}
function invalidate() {
  settleTime = motionReduced.value ? 0.06 : 0.85
  scheduleFrame()
}
let disposed = false

const raycaster = new THREE.Raycaster()
const projection = createBookProjection()
const hitTargets: THREE.Mesh[] = []
const pointerNdc = new THREE.Vector2(99, 99)
let pointerInStage = false

let hoveredSlot: number | null = null
let activeSlotForKb = 0

// Endless horizontal scrolling state (unbounded world units)
let scrollDist = 0
let scrollVelocity = 0
let snapPending = false
let snapTargetScroll: number | null = null
let snapTargetId = ''
let isDragging = false
let isScrubbing = false
let activePointerId: number | null = null
let dragStartX = 0
let dragStartY = 0
let dragStartScroll = 0
let dragMoved = false
let dragSamples: Array<{ x: number; t: number }> = []
let lastWorldPerPx = 0.012
const activeTouchPointers = new Map<number, { x: number; y: number }>()
let isPinching = false
let wasPinching = false
let pinchStartDist = 0
let pinchStartSpread = 1

const LONG_PRESS_MS = 500
let longPressTimer: ReturnType<typeof setTimeout> | null = null
let longPressTriggered = false
let lastLongPressAt = 0
let longPressStartX = 0
let longPressStartY = 0
let longPressPointerId: number | null = null
let longPressPointerType = ''
let longPressBook: ShelfBookData | null = null

function cancelLongPress() {
  if (longPressTimer !== null) {
    clearTimeout(longPressTimer)
    longPressTimer = null
  }
  longPressPointerId = null
  longPressBook = null
}

function resetTouchState() {
  cancelLongPress()
  activeTouchPointers.clear()
  isPinching = false
  wasPinching = false
  pinchStartDist = 0
  isScrubbing = false
}

function syncMotion() {
  prefersReducedMotionRef.value = !!motionPreference?.matches
}

watch(motionReduced, reduced => {
  if (reduced) {
    scrollVelocity = 0
    snapPending = false
    snapTargetScroll = null
    snapTargetId = ''
    arcSpread = arcSpreadTarget
    finishMotion()
    invalidate()
  }
})

function arcCabinetCurve() {
  return THREE.MathUtils.clamp(1 / arcSpread, 0.65, 1.35)
}

function setArcSpread(next: number) {
  const clamped = clampArcSpread(next)
  if (Math.abs(clamped - arcSpreadTarget) < 0.0005) return
  arcSpreadTarget = clamped
  if (motionReduced.value) {
    arcSpread = clamped
    if (props.layoutMode === 'arc' && !motion) {
      curve = arcCabinetCurve()
      cabinet?.setCurve(curve)
    }
  }
  invalidate()
}

// 书脊与正面订阅同一张原图，跨场景只共享解码结果，各自拥有套印后的贴图。
const frontCache = new Map<BookTemplate, THREE.CanvasTexture>()
const draftCovers = new WeakSet<THREE.CanvasTexture>()
const subscriptions = new Map<BookTemplate, () => void>()
const printed = new WeakSet<THREE.CanvasTexture>()
let frontBytes = 0
function textureSize(texture: THREE.CanvasTexture) {
  return Math.ceil((texture.image.width * texture.image.height * 4 * 4) / 3)
}
function releaseCover(tpl: BookTemplate) {
  const texture = frontCache.get(tpl)
  if (!texture) return
  frontBytes -= textureSize(texture)
  draftCovers.delete(texture)
  texture.dispose()
  frontCache.delete(tpl)
  tpl.frontFaceMat.map = null
  tpl.frontFaceMat.color.set(tpl.book.bgPrimary)
  tpl.frontFaceMat.needsUpdate = true
}
function releaseSpine(tpl: BookTemplate) {
  subscriptions.get(tpl)?.()
  subscriptions.delete(tpl)
}
function requestJacket(tpl: BookTemplate, priority: number) {
  const url = tpl.book.coverUrl
  const spine = tpl.spineTex
  if (!url || !spine || subscriptions.has(tpl)) return
  // 封面和书脊分别淘汰；其中一张仍驻留时也要补印另一张。
  if (printed.has(spine) && printed.has(frontCache.get(tpl) ?? spine)) return
  const stop = runtime.covers.request(url, priority, image => {
    subscriptions.delete(tpl)
    const front = frontCache.get(tpl)
    // 失败保留生成书衣，避免每帧重新排队。
    if (front && !printed.has(front)) {
      if (image) {
        drawRealImageOnFrontCover(front.image, image)
        if (tpl.appearance.finished) printReadingMark(front.image, tpl.book)
      }
      printed.add(front)
      front.needsUpdate = true
    }
    if (image && !printed.has(spine)) {
      drawRealImageOnSpine(spine.image, image)
      spine.needsUpdate = true
    }
    printed.add(spine)
    if (image) scheduleFrame()
  })
  subscriptions.set(tpl, stop)
}
function useCover(tpl: BookTemplate, draft = false) {
  let texture = frontCache.get(tpl)
  if (texture && !draft && draftCovers.has(texture)) {
    releaseCover(tpl)
    texture = undefined
  }
  if (texture) frontCache.delete(tpl)
  else {
    const width = draft ? Math.min(256, profiles[props.quality].width) : profiles[props.quality].width
    texture = new THREE.CanvasTexture(generateFrontCoverCanvas(tpl.book, width))
    texture.colorSpace = THREE.SRGBColorSpace
    texture.anisotropy = draft ? 1 : tpl.anisotropy
    if (tpl.appearance.finished) printReadingMark(texture.image, tpl.book)
    if (draft) draftCovers.add(texture)
    tpl.frontFaceMat.color.set(0xffffff)
    tpl.frontFaceMat.map = texture
    tpl.frontFaceMat.needsUpdate = true
    frontBytes += textureSize(texture)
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
  const arcR = ARC_RADIUS * arcSpread
  const angle = mode === 'arc' ? track / arcR : 0
  const depth = mode === 'spine' ? tpl.zJitter : tpl.zJitter - 0.08
  const radius = arcR - depth
  // 弧列中心册正对观众，两侧沿弧面渐进扇开；展廊略加大偏转角兼顾白底方脊与封面。
  const centerBlend = mode === 'arc' ? THREE.MathUtils.smoothstep(Math.abs(track), 0.15, 2.2) : 1
  const rotY =
    mode === 'spine'
      ? Math.PI / 2
      : mode === 'arc'
        ? -angle * (1 + 0.12 * centerBlend) + tpl.zJitter * 0.45 * centerBlend
        : 0.44 + tpl.zJitter * 0.55
  const rotZ = mode === 'spine' ? 0 : mode === 'arc' ? tpl.leanZ * centerBlend : tpl.leanZ
  return {
    x: mode === 'arc' ? Math.sin(angle) * radius : track,
    y: (Math.abs(Math.sin(rotZ)) * tpl.w) / 2,
    z: mode === 'arc' ? arcR - Math.cos(angle) * radius : depth,
    rotY,
    rotZ,
  }
}

/** 构建夹页薄纸质书签（しおり）：日本单行本常见的探头细长纸签，低画质档使用直条。 */
function buildRibbonGeometry(detailed: boolean): THREE.BufferGeometry {
  if (!detailed) return new THREE.BoxGeometry(0.088, 0.18, 0.004)
  const w = 0.044
  const segs = 5
  const positions: number[] = []
  const indices: number[] = []
  for (let i = 0; i <= segs; i++) {
    const t = i / segs
    const y = 0.095 - t * 0.19
    const z = Math.sin(t * Math.PI * 0.65) * 0.016 + t * t * 0.01
    positions.push(-w, y, z, w, y, z)
    if (i > 0) {
      const a = (i - 1) * 2
      const b = i * 2
      indices.push(a, b, a + 1, a + 1, b, b + 1)
    }
  }
  const geom = new THREE.BufferGeometry()
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geom.setIndex(indices)
  geom.computeVertexNormals()
  return geom
}

function buildCabinet() {
  if (!scene || !renderer || !daylight) return
  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)
  cabinet?.dispose()
  bookends?.dispose()
  bookends = null
  envMapHandle?.dispose()
  envMapHandle = null

  daylight.setMood(props.stageMood, renderer)
  if (props.quality !== 'low') {
    envMapHandle = createRoomEnvMap(renderer, props.stageMood)
    scene.environment = envMapHandle.texture
  } else {
    scene.environment = null
  }
  cabinet = createCabinet(props.stageMood, props.layoutMode === 'arc', maxAniso, props.finish)
  scene.add(cabinet.group)
  if (shelfGroup) {
    bookends = createBookendPair(props.stageMood, maxAniso)
    bookends.left.visible = false
    bookends.right.visible = false
    shelfGroup.add(bookends.left, bookends.right)
  }
  invalidate()
}

// 模板只拥有自己的几何体与材质；纸芯、书签等共享资源随场景释放。
let templateQuality = props.quality
const modelKeys = new WeakMap<BookTemplate, string>()
let agedTopMat: THREE.MeshStandardMaterial | undefined
let agedSideMat: THREE.MeshStandardMaterial | undefined
// 只保留刚离场的一小段，避免滚完大书库后所有书脊、腰封与三档几何仍驻留。
const restingBooks = new Set<BookInstance>()
function releaseBookBody(inst: BookInstance) {
  restingBooks.delete(inst)
  for (const body of Object.values(inst.bodies)) body.dispose()
  inst.bodies = {}
  inst.level = undefined
  inst.releaseDetails?.()
  inst.releaseDetails = undefined
  inst.group.clear()
  const tpl = inst.template
  releaseSpine(tpl)
  tpl.spineTex?.dispose()
  tpl.spineTex = undefined
  tpl.spineMat.map = tpl.spineMat.emissiveMap = null
}

function disposeInstance(inst: BookInstance) {
  releaseBookBody(inst)
  inst.group.removeFromParent()
  inst.aoMesh.removeFromParent()
  inst.hitMesh.removeFromParent()
  inst.aoMat.dispose()
}

function disposeTemplate(tpl: BookTemplate) {
  releaseCover(tpl)
  tpl.frontFaceMat.dispose()
  tpl.spineMat.dispose()
  tpl.edgeMat.dispose()
  tpl.hitGeom.dispose()
  tpl.aoGeom.dispose()
}

function disposeTemplatesAndInstances() {
  hitTargets.length = 0
  setHoveredSlot(null)
  for (const inst of instances) disposeInstance(inst)
  instances = []
  for (const tpl of templates) disposeTemplate(tpl)
  templates = []
  agedTopMat?.dispose()
  agedSideMat?.dispose()
  agedTopMat = agedSideMat = undefined
  for (const entry of foreEdgeMats.values()) {
    entry.mat.dispose()
    entry.tex.dispose()
  }
  foreEdgeMats.clear()
}

function buildTemplates() {
  if (!renderer) return
  invalidate()
  const books = props.books
  if (props.quality !== templateQuality || !books.length) {
    disposeTemplatesAndInstances()
    bookmarkGeom?.dispose()
    bookmarkGeom = null
    templateQuality = props.quality
  }
  if (!books.length) return

  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)

  coverBump ??= createCoverBumpTexture()
  coverRoughness ??= createCoverRoughnessTexture()
  spotUvRoughness ??= createSpotUvRoughnessTexture()
  spineCreaseBump ??= createSpineCreaseBumpTexture()
  headbandTex ??= createHeadbandTexture()
  headbandMat ??= new THREE.MeshStandardMaterial({ map: headbandTex, roughness: 0.9, envMapIntensity: 0.1 })
  if (!pageTopTexSet) {
    pageTopTexSet = createPageBlockTextures(true)
  }
  if (!pageSideTexSet) {
    pageSideTexSet = createPageBlockTextures(false)
  }
  if (!contactAoTex) {
    contactAoTex = createContactAoTexture()
  }
  if (!shelfPageTopMat) {
    shelfPageTopMat = new THREE.MeshStandardMaterial({
      map: pageTopTexSet.map,
      bumpMap: pageTopTexSet.bumpMap,
      bumpScale: 0.008,
      roughness: 0.94,
      metalness: 0.0,
      envMapIntensity: 0.08,
    })
  }
  if (!shelfPageSideMat) {
    shelfPageSideMat = new THREE.MeshStandardMaterial({
      map: pageSideTexSet.map,
      bumpMap: pageSideTexSet.bumpMap,
      bumpScale: 0.008,
      roughness: 0.94,
      metalness: 0.0,
      envMapIntensity: 0.08,
    })
  }
  if (!hitMat) {
    hitMat = new THREE.MeshBasicMaterial({ visible: false })
  }
  // 白底日漫方脊的其余五个细边统一使用微暖白护封纸色，避免边缘割裂发脏。
  spineEdgeMat ??= new THREE.MeshStandardMaterial({
    color: 0xf4f2ec,
    roughness: 0.56,
    envMapIntensity: 0.2,
  })

  bookmarkMat ??= new THREE.MeshStandardMaterial({
    color: bookmarkColor,
    roughness: 0.88,
    metalness: 0.0,
    side: THREE.DoubleSide,
    envMapIntensity: 0.08,
  })
  bookmarkGeom ??= buildRibbonGeometry(props.quality !== 'low')
  // 签名在创建时快照，避免对象原地更新导致新旧视觉参数无法区分。
  const available = new Map<string, BookTemplate[]>()
  for (const tpl of templates) {
    const key = modelKeys.get(tpl)!
    const copies = available.get(key) ?? []
    copies.push(tpl)
    available.set(key, copies)
  }
  templates = books.map((book, bookIndex) => {
    const key = bookModelKey(book)
    const previous = available.get(key)?.pop()
    if (previous) {
      previous.book = book
      previous.bookIndex = bookIndex
      return previous
    }
    const appearance = bookAppearance(book)
    const { w, h, d, zJitter, leanZ, roughness } = appearance

    // 外包护封（カバー）采用轻光泽半哑光 PP 加工纸感，还原真实书店单行本的反光与折痕。
    const edgeMat = new THREE.MeshStandardMaterial({
      color: book.bgPrimary,
      roughness,
      envMapIntensity: 0.22,
    })
    // 折痕纹理本身的基准灰度为 116/255，正面和书脊同倍率校准到书店的书衣粗糙度；局部 UV 与烫金/镭射强化高光。
    const jacketRoughness = roughness / (116 / 255)
    const frontFaceMat = new THREE.MeshStandardMaterial({
      color: book.bgPrimary,
      bumpMap: coverBump,
      bumpScale: 0.008,
      roughnessMap: appearance.spotUv ? spotUvRoughness : coverRoughness,
      roughness: appearance.spotUv ? 1 : jacketRoughness,
      metalness: appearance.holoFoil ? 0.36 : appearance.foilTitle ? 0.22 : 0,
      envMapIntensity: appearance.holoFoil ? 0.62 : appearance.foilTitle ? 0.42 : 0.26,
    })
    const spineMat = new THREE.MeshStandardMaterial({
      // 书脊为窄面，限制镜面反光，保留纸白与黑字的局部反差；阅读过的平装叠加细小书脊折痕。
      emissive: 0xffffff,
      emissiveIntensity: 0.075,
      bumpMap: appearance.spineCrease ? spineCreaseBump : null,
      bumpScale: 0.012,
      roughnessMap: coverRoughness,
      roughness: Math.max(1.15, jacketRoughness),
      metalness: appearance.holoFoil ? 0.28 : appearance.foilTitle ? 0.14 : 0,
      envMapIntensity: 0.16,
    })

    // 紧排时每侧只补半条 0.008 的缝，不侵入相邻书脊。
    const hitGeom = new THREE.BoxGeometry(w + 0.016, h + 0.03, d + 0.008)
    const aoGeom = new THREE.PlaneGeometry(w * 1.24, d * 2.8)

    const tpl: BookTemplate = {
      book,
      bookIndex,
      w,
      h,
      d,
      zJitter,
      leanZ,
      anisotropy: maxAniso,
      appearance,
      frontFaceMat,
      spineMat,
      edgeMat,
      hitGeom,
      aoGeom,
    }

    modelKeys.set(tpl, key)
    return tpl
  })
  for (const copies of available.values()) for (const tpl of copies) disposeTemplate(tpl)
}

// 只为进入视野的册创建书脊和腰封，层级切换时不重复生成印刷画布。
function preparePrint(tpl: BookTemplate) {
  const { book } = tpl
  const canvas = generateSpineCanvas(book)
  if (tpl.appearance.finished) printReadingMark(canvas, book, true)
  const spine = new THREE.CanvasTexture(canvas)
  spine.colorSpace = THREE.SRGBColorSpace
  spine.anisotropy = tpl.anisotropy
  tpl.spineTex = tpl.spineMat.map = tpl.spineMat.emissiveMap = spine
}

function visibleRadius() {
  if (!camera) return 6
  // 循环判定和可见性取目标镜头范围，不随插值跨过阈值来回增删首尾册。
  const { z, fov } = getCameraConfig(props.layoutMode)
  const half = z * Math.tan(THREE.MathUtils.degToRad(fov / 2)) * camera.aspect
  return (props.layoutMode === 'arc' ? Math.min(half, ARC_RADIUS * arcSpread * 1.2) : half) + 1.4
}
function trackAt(base: number) {
  return loops ? wrapSigned(base + scrollDist, ringTotalLen) : base + scrollDist
}
function applyElasticTrack(raw: number) {
  if (loops || !instances.length) return raw
  const min = -instances[instances.length - 1].trackBase
  if (raw < min) return min + (raw - min) * 0.28
  if (raw > 0) return raw * 0.28
  return raw
}
function clampTrack(dt = 0) {
  if (loops || !instances.length) return
  const min = -instances[instances.length - 1].trackBase
  const max = 0
  if (isDragging) return
  if (scrollDist < min || scrollDist > max) {
    const target = THREE.MathUtils.clamp(scrollDist, min, max)
    if (motionReduced.value || dt <= 0) {
      scrollDist = target
      scrollVelocity = 0
    } else {
      scrollVelocity = 0
      scrollDist = THREE.MathUtils.lerp(scrollDist, target, 1 - Math.exp(-14 * dt))
      if (Math.abs(scrollDist - target) < 0.002) scrollDist = target
      else invalidate()
    }
  }
}
function centerInstance() {
  return instances.reduce<BookInstance | undefined>(
    (best, inst) => (!best || Math.abs(trackAt(inst.trackBase)) < Math.abs(trackAt(best.trackBase)) ? inst : best),
    undefined,
  )
}
function buildEndlessRing(centerId?: string) {
  hitTargets.length = 0
  if (!shelfGroup || !hitGroup || !templates.length) return

  // 切换排法时保持当前视野中央的书，不把旧布局的滚动距离当作新书位。
  const target = centerId ?? centerInstance()?.template.book.id ?? props.focusId
  const centerBook = Math.max(
    0,
    templates.findIndex(tpl => tpl.book.id === target),
  )
  setHoveredSlot(null)
  const mode = props.layoutMode
  const tplCount = templates.length
  // 展廊按开本宽度留缝，书脊按厚度紧排。每个周期包含完整书列，避免接缝错序。
  const advances = templates.map((curr, i) => {
    const next = templates[(i + 1) % tplCount]
    if (mode === 'spine') return (curr.d + next.d) / 2 + 0.008
    return (curr.w + next.w) / 2 + (mode === 'arc' ? 0.16 : 0.14)
  })
  const periodLen = advances.reduce((sum, value) => sum + value, 0)
  // 小书库无需循环复制书籍，足够填满视口才允许无缝循环。
  ringTotalLen = periodLen
  loops = periodLen > 2 * visibleRadius()
  scrollDist = -advances.slice(0, centerBook).reduce((sum, value) => sum + value, 0)
  scrollVelocity = 0

  // 近景布局共享同一批对象，只在目录增删或画质变化时分配、回收实例。
  const pool = new Map(instances.map(inst => [inst.template, inst]))
  let cursor = 0
  instances = templates.map((tpl, slot) => {
    const inst = pool.get(tpl) ?? createBookInstance(tpl)
    pool.delete(tpl)
    inst.trackBase = cursor
    inst.slotIndex = inst.hitMesh.userData.slotIndex = slot
    // 复用首帧沿用越过循环接缝的瞬移分支，清空旧弹簧速度和位移。
    inst.lastWrapped = Infinity
    cursor += advances[slot]
    return inst
  })
  for (const inst of pool.values()) disposeInstance(inst)
  activeSlotForKb = centerBook
  invalidate()
}

function showBookLevel(inst: BookInstance, level: NearBookLevel) {
  if (inst.level === level) return
  const { template: tpl, group, bodies } = inst
  if (!tpl.spineTex) {
    preparePrint(tpl)
    inst.releaseDetails = addReadingDetails(tpl, group)
  }
  if (inst.level) bodies[inst.level]?.group.removeFromParent()
  let body = bodies[level]
  if (!body) {
    const { aged, paperColor, foreEdgePrint, foreEdgePalette, overhang, hasHeadband, hasSlipcase, hasDustJacket, bundleCount } =
      tpl.appearance
    const top = aged ? (agedTopMat ??= shelfPageTopMat!.clone()) : shelfPageTopMat!
    const side = aged ? (agedSideMat ??= shelfPageSideMat!.clone()) : shelfPageSideMat!
    if (aged) {
      top.color.setHex(paperColor)
      side.color.setHex(paperColor)
    }
    let foreEdgeMat: THREE.MeshStandardMaterial | undefined
    if (foreEdgePrint !== 'none') {
      const key = `${foreEdgePrint}:${foreEdgePalette.main}:${foreEdgePalette.accent}`
      let entry = foreEdgeMats.get(key)
      if (!entry) {
        const tex = createForeEdgeTexture(foreEdgePrint, foreEdgePalette.main, foreEdgePalette.accent)
        entry = {
          tex,
          mat: new THREE.MeshStandardMaterial({ map: tex.map, roughness: 0.88, envMapIntensity: 0.1 }),
        }
        foreEdgeMats.set(key, entry)
      }
      foreEdgeMat = entry.mat
    }
    body = bodies[level] = buildBookBody(
      level,
      { ...tpl, overhang, hasHeadband, hasSlipcase, hasDustJacket, bundleCount, foreEdgeMat, headbandMat: headbandMat ?? undefined },
      top,
      side,
      spineEdgeMat!,
    )
  }
  group.add(body.group)
  inst.level = level
}

function addReadingDetails(tpl: BookTemplate, group: THREE.Group) {
  const progress = tpl.appearance.bookmark
  if (progress !== null) {
    const ribbon = new THREE.Mesh(bookmarkGeom!, bookmarkMat!)
    ribbon.position.set(tpl.w * 0.24, tpl.h + 0.045, (0.5 - progress) * (tpl.d - 2 * JACKET_T))
    ribbon.rotation.set(-0.1, -0.28, -0.06)
    group.add(ribbon)
  }
  if (!tpl.appearance.hasObi) return
  const { book, w, h, d } = tpl
  const obiH = h * OBI_RATIO
  const geometry = new RoundedBoxGeometry(w + OBI_OFFSET * 2, obiH, d + OBI_OFFSET * 2, 1, 0.005)
  const edge = new THREE.MeshStandardMaterial({ color: getObiPalette(book).bg, roughness: 0.86, envMapIntensity: 0.1 })
  const print = (canvas: HTMLCanvasElement) => {
    const map = new THREE.CanvasTexture(canvas)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = tpl.anisotropy
    return new THREE.MeshStandardMaterial({ map, roughness: 0.86, envMapIntensity: 0.12 })
  }
  const spine = print(generateObiSpineCanvas(book))
  const front = print(generateObiFrontCanvas(book))
  const back = print(generateObiBackCanvas(book))
  const materials = groupBookFaces(geometry, [edge, spine, edge, edge, front, back])
  const obi = new THREE.Mesh(geometry, materials)
  obi.position.set(0, obiH / 2 + 0.002, 0)
  obi.receiveShadow = true
  group.add(obi)
  return () => {
    geometry.dispose()
    for (const material of materials) {
      material.map?.dispose()
      material.dispose()
    }
  }
}

function createBookInstance(tpl: BookTemplate): BookInstance {
  const group = new THREE.Group()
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
  shelfGroup!.add(aoMesh, group)

  // Flicker-free resting hitbox
  const hitMesh = new THREE.Mesh(tpl.hitGeom, hitMat!)
  hitGroup!.add(hitMesh)

  return {
    slotIndex: tpl.bookIndex,
    template: tpl,
    trackBase: 0,
    group,
    bodies: {},
    aoMesh,
    aoMat,
    hitMesh,
    lastWrapped: Infinity,
    spring: {
      x: 0,
      vx: 0,
      y: 0,
      vy: 0,
      z: 0,
      vz: 0,
      rx: 0,
      vrx: 0,
      ry: 0,
      vry: 0,
      rz: 0,
      vrz: 0,
      scale: 1,
      vscale: 0,
    },
  }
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
  layer?.setViewport(w, h, props.quality)
  finishMotion()
  updateCameraFraming()
  if (instances.length && loops !== ringTotalLen > visibleRadius() * 2) buildEndlessRing()
  if (props.heldId) {
    reframeHeld = true
    layer?.invalidate()
  }
}

function finishMotion() {
  if (!motion) return
  motion = undefined
  curve = props.layoutMode === 'arc' ? arcCabinetCurve() : 0
  cabinet?.setCurve(curve)
  for (const inst of instances) inst.lastWrapped = Infinity
  updateCameraFraming()
}

let drawnScroll = 0
/** 冻结时只补画一本书留下的空位。绘制后还原可见性，方便放回动画查询真实投影。 */
function drawScene() {
  if (!renderer || !scene || !camera) return
  layer?.resolution(hasFrame && !props.heldId && (!!motion || Math.abs(scrollDist - drawnScroll) > 0.001))
  drawnScroll = scrollDist
  const held = props.heldId && instances.find(inst => inst.template.book.id === props.heldId)
  const hide = held && held.group.visible
  if (held && hide) held.group.visible = held.aoMesh.visible = false
  renderer.render(scene, camera)
  if (held && hide) held.group.visible = held.aoMesh.visible = true
  hasFrame = true
  if (import.meta.env.DEV) sampleShelfFrame(props.layoutMode, renderer.info, renderer.getPixelRatio())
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
    updateHover(inst.template.bookIndex)
  } else {
    updateHover(null)
  }
  updateCursorStyle()
}

function hitBookAtClient(clientX: number, clientY: number): BookInstance | null {
  const container = containerRef.value
  if (!container || !camera || !hitGroup || !hitTargets.length) return null
  const rect = container.getBoundingClientRect()
  if (!rect.width || !rect.height) return null
  pointerNdc.set(((clientX - rect.left) / rect.width) * 2 - 1, -(((clientY - rect.top) / rect.height) * 2 - 1))
  raycaster.setFromCamera(pointerNdc, camera)
  const hits = raycaster.intersectObjects(hitTargets, false)
  if (hits.length > 0) {
    const idx = Number(hits[0].object.userData.slotIndex)
    if (Number.isInteger(idx) && idx >= 0 && idx < instances.length) return instances[idx]
  }
  return null
}

function updateRaycast() {
  if (blocked.value || !camera || !hitGroup || !pointerInStage || (isDragging && !isScrubbing)) return
  raycaster.setFromCamera(pointerNdc, camera)
  const hits = raycaster.intersectObjects(hitTargets, false)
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
  if (disposed || props.paused || document.hidden || !renderer || !scene || !camera) return
  if (props.heldId && hasFrame && !reframeHeld) return drawScene()
  reframeHeld = false

  const rawDt = lastFrameTime ? (now - lastFrameTime) / 1000 : 0.016
  lastFrameTime = now
  const dt = Math.min(Math.max(rawDt, 0.001), 0.05)
  settleTime -= dt
  if (scrollVelocity) invalidate()

  // Smoothly interpolate arc curvature spread
  if (Math.abs(arcSpread - arcSpreadTarget) > 0.001) {
    arcSpread = motionReduced.value
      ? arcSpreadTarget
      : THREE.MathUtils.lerp(arcSpread, arcSpreadTarget, 1 - Math.exp(-10 * dt))
    if (Math.abs(arcSpread - arcSpreadTarget) <= 0.001) arcSpread = arcSpreadTarget
    if (props.layoutMode === 'arc' && !motion) {
      curve = arcCabinetCurve()
      cabinet?.setCurve(curve)
    }
    invalidate()
  }

  // Inertial glide for endless left-mouse drag & wheel scrolling
  if (!isDragging) {
    if (snapTargetScroll !== null && !motionReduced.value) {
      scrollVelocity = 0
      scrollDist = THREE.MathUtils.lerp(scrollDist, snapTargetScroll, 1 - Math.exp(-12 * dt))
      if (Math.abs(snapTargetScroll - scrollDist) < 0.002) {
        scrollDist = snapTargetScroll
        const book = snapTargetId
          ? instances.find(item => item.template.book.id === snapTargetId)?.template.book
          : centerInstance()?.template.book
        snapTargetScroll = null
        snapTargetId = ''
        notifyCenter(book)
      } else {
        invalidate()
      }
    } else {
      scrollDist += scrollVelocity * dt
      scrollVelocity *= Math.exp(-3.8 * dt)
      if (Math.abs(scrollVelocity) < 0.004) scrollVelocity = 0
      // Cover Flow style auto-snap to nearest book once gallery velocity slows
      if (props.layoutMode === 'gallery' && snapPending && !motionReduced.value && instances.length) {
        if (Math.abs(scrollVelocity) < 1.15) {
          const nearest = centerInstance()
          if (nearest) {
            const targetScroll = scrollDist - trackAt(nearest.trackBase)
            scrollVelocity = 0
            scrollDist = THREE.MathUtils.lerp(scrollDist, targetScroll, 1 - Math.exp(-12 * dt))
            if (Math.abs(targetScroll - scrollDist) < 0.002) {
              scrollDist = targetScroll
              snapPending = false
              notifyCenter(nearest.template.book)
            } else {
              invalidate()
            }
          } else {
            snapPending = false
          }
        }
      }
    }
  }
  clampTrack(dt)
  const mode = props.layoutMode
  const fastScroll = Math.abs(scrollVelocity) > 3.5
  const progress = motion?.update(now, getCameraConfig(mode), scrollDist + grainOffset)
  if (progress) {
    curve = progress.curve
    cabinet?.setCurve(curve)
    if (progress.blend >= 1) motion = undefined
  }
  grain = progress?.grain ?? scrollDist + grainOffset
  cabinet?.scroll(grain)
  const count = instances.length
  const radius = visibleRadius()
  const waveAmp = WAVE_MULTIPLIERS[props.wavePreset]
  const arcR = ARC_RADIUS * arcSpread

  // 小书库不循环时在左右最外侧书籍旁布置哑光铜书挡，随轨道与弧度同步。
  if (bookends) {
    const showEnds = !loops && count > 0 && !motion
    bookends.left.visible = bookends.right.visible = showEnds
    if (showEnds) {
      const placeEnd = (mesh: THREE.Group, inst: BookInstance, side: -1 | 1) => {
        const wrapped = trackAt(inst.trackBase)
        const base = getSlotPlacement(wrapped, inst.template, mode)
        const halfSpan =
          (Math.abs(Math.cos(base.rotY)) * inst.template.w) / 2 + (Math.abs(Math.sin(base.rotY)) * inst.template.d) / 2
        const endTrack = wrapped + side * (halfSpan + 0.09)
        const angle = mode === 'arc' ? endTrack / arcR : 0
        const r = arcR - (mode === 'spine' ? 0 : -0.08)
        mesh.position.set(
          mode === 'arc' ? Math.sin(angle) * r : endTrack,
          0,
          mode === 'arc' ? arcR - Math.cos(angle) * r : mode === 'spine' ? 0 : -0.08,
        )
        mesh.rotation.set(0, -angle, 0)
      }
      placeEnd(bookends.left, instances[0], -1)
      placeEnd(bookends.right, instances[count - 1], 1)
    }
  }

  // 先求实时姿态，再将其同时用于命中和实体，避免切换过程中误选已移开的书。
  const animated = motion ? new Map<BookInstance, ReturnType<typeof getSlotPlacement> & { rotX: number }>() : undefined
  hitTargets.length = 0
  projection.begin(camera, renderer)
  for (let i = 0; i < count; i += 1) {
    const inst = instances[i]
    const wrapped = trackAt(inst.trackBase)
    const target = getSlotPlacement(wrapped, inst.template, mode)
    const inView = Math.abs(wrapped) < radius
    const interpolated = motion?.place(inst.group, { ...target, rotX: 0 }, inView)
    if (interpolated) animated?.set(inst, interpolated)
    const place = interpolated ?? target
    // 大书库的首尾册不能从弧背绕回视野或被误选。
    inst.group.visible = inst.aoMesh.visible = inView || !!interpolated
    if (!inst.group.visible) continue
    hitTargets.push(inst.hitMesh)
    const offset = SPINE_LIP / 2
    // 抬升后保留原书位的命中范围，同时允许点击伸出的一截书脊。
    const raised = !interpolated && mode === 'spine' && hoveredSlot === i ? Math.max(0, inst.spring.y) : 0
    inst.hitMesh.scale.y = 1 + raised / inst.template.h
    inst.hitMesh.position.set(
      place.x - Math.cos(place.rotY) * offset,
      place.y + (inst.template.h + raised) / 2,
      place.z + Math.sin(place.rotY) * offset,
    )
    inst.hitMesh.rotation.set(interpolated?.rotX ?? 0, place.rotY, place.rotZ)
    inst.hitMesh.updateMatrixWorld()
  }

  if (!motion && pointerInStage && (!isDragging || isScrubbing) && Math.abs(scrollVelocity) < 4.5) {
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
      if (subscriptions.has(tpl)) releaseSpine(tpl)
      if (inst.level) restingBooks.add(inst)
      inst.lastWrapped = Infinity
      continue
    }
    restingBooks.delete(inst)
    const inView = Math.abs(wrapped) < radius
    const moving = animated?.get(inst)
    const place = moving ?? getSlotPlacement(wrapped, tpl, mode)

    // Detect off-screen wrap seam -> SNAP immediately so books never fly across the shelf
    const jumped = Math.abs(wrapped - inst.lastWrapped) > ringTotalLen * 0.35
    inst.lastWrapped = wrapped

    let tx = place.x
    let ty = place.y
    let tz = place.z
    let trx = moving?.rotX ?? 0
    let tryAngle = place.rotY
    let trz = place.rotZ
    let tscale = 1
    const stiffness = 178
    const damping = 21

    if (!moving && mode === 'spine' && activeIdx !== null) {
      // 紧排书脊 Dock 风格轻度局部放大，当前册沿竖直抬升，邻册温和让位保持可读与可点。
      const delta = loops ? shortestRingDelta(i, activeIdx, count) : i - activeIdx
      const dock = spineDockResponse(delta)
      tscale = dock.scale
      tx = place.x + dock.push
      if (delta === 0) ty += SPINE_LIFT
    } else if (!moving && mode !== 'spine' && activeIdx !== null) {
      const delta = loops ? shortestRingDelta(i, activeIdx, count) : i - activeIdx
      const distance = Math.abs(delta)
      if (!distance) {
        // 沿视线抽书，边缘册向内收拢。只移动实体，不额外缩放或打光。
        const pull = 0.88 * waveAmp
        const depth = camera.position.z - place.z
        const halfView = depth * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect
        const limit = Math.max(0, halfView * (1 - pull / depth) - tpl.w / 2 - 0.16)
        tx = THREE.MathUtils.clamp(place.x * (1 - pull / depth), -limit, limit)
        ty = 0.12 * waveAmp
        tz += pull
        trx = -0.052
        tryAngle = -Math.atan2(tx, depth - pull) + 0.055
        trz = 0
      } else if (distance <= 3) {
        // 邻册只略微侧让，底边仍落在层板上。
        const shift = Math.sign(delta) * (4 - distance) * 0.028 * waveAmp
        const adjacent = getSlotPlacement(wrapped + shift, tpl, mode)
        tx = adjacent.x
        tz = adjacent.z
        tryAngle = adjacent.rotY - shift * 0.45
      }
    }

    // 越过循环接缝时直接复位；拖动时只锁定水平轴，避免书本落后于指针。
    const snap = jumped || motionReduced.value || !!progress || !!props.heldId
    if (snap || (isDragging && !isScrubbing)) {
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
      s.scale = tscale
      s.vy = s.vz = s.vrx = s.vry = s.vrz = s.vscale = 0
    } else {
      ;[s.y, s.vy] = stepSpring(s.y, s.vy, ty, stiffness, damping, dt)
      ;[s.z, s.vz] = stepSpring(s.z, s.vz, tz, stiffness, damping, dt)
      ;[s.rx, s.vrx] = stepSpring(s.rx, s.vrx, trx, stiffness, damping, dt)
      ;[s.ry, s.vry] = stepSpring(s.ry, s.vry, tryAngle, stiffness, damping, dt)
      ;[s.rz, s.vrz] = stepSpring(s.rz, s.vrz, trz, stiffness, damping, dt)
      ;[s.scale, s.vscale] = stepSpring(s.scale, s.vscale, tscale, stiffness, damping, dt)
    }

    const x = s.x
    const ry = s.ry
    inst.group.position.set(x, s.y, s.z)
    inst.group.rotation.set(s.rx, ry, s.rz)
    inst.group.scale.setScalar(s.scale)
    const spine = mode === 'spine' && !moving
    const level = projection.level(
      inst.group,
      tpl,
      spine,
      activeIdx === i,
      props.quality === 'low',
      inst.level,
      fastScroll && i !== activeIdx,
    )
    showBookLevel(inst, level)
    // 转入紧排时保留尚未侧转完的封面，不因过预算而在中途变回纯色。
    if ((inView && mode !== 'spine') || (moving && frontCache.has(tpl))) {
      useCover(tpl, fastScroll && i !== activeIdx)
      visibleCovers++
    }
    if (inView && (!fastScroll || i === activeIdx)) requestJacket(tpl, i === activeIdx ? -1 : Math.abs(wrapped))

    const lift = THREE.MathUtils.clamp(s.y / 0.2, 0, 1)
    const shelfAngle = wrapped / ARC_RADIUS
    const edge = SHELF_FRONT + curve * (ARC_RADIUS - SHELF_FRONT) * (1 - Math.cos(shelfAngle))
    inst.aoMesh.position.set(x, 0.003, Math.min(s.z, edge - tpl.d * 1.45))
    inst.aoMesh.rotation.set(-Math.PI / 2, 0, ry)
    const aoScaleX = moving
      ? Math.max(0.18, Math.abs(Math.cos(ry)))
      : mode === 'spine'
        ? Math.max(0.18, (tpl.d / tpl.w) * 1.05)
        : 1
    inst.aoMesh.scale.set(aoScaleX * s.scale, (1 + lift * 0.3) * s.scale, 1)
    const frontExtent = (Math.abs(Math.sin(ry)) * tpl.w) / 2 + tpl.d / 2
    const contact = 1 - THREE.MathUtils.smoothstep(s.z + frontExtent, edge - 0.22, edge)
    inst.aoMat.opacity = (mode === 'spine' ? 0.34 : 0.5) * (1 - lift * 0.85) * contact
  }

  const restingLimit = props.quality === 'low' ? 6 : 16
  for (const inst of restingBooks) {
    if (restingBooks.size <= restingLimit) break
    releaseBookBody(inst)
  }
  for (const tpl of frontCache.keys()) {
    if (frontCache.size <= visibleCovers || frontBytes <= profiles[props.quality].budgetMiB * 1024 * 1024) break
    releaseCover(tpl)
  }
  drawScene()
  if (props.heldId) return
  if (
    motion ||
    settleTime > 0 ||
    scrollVelocity ||
    snapPending ||
    snapTargetScroll !== null ||
    Math.abs(arcSpread - arcSpreadTarget) > 0.001
  ) {
    scheduleFrame()
  } else {
    lastFrameTime = 0
    if (!isDragging) notifyCenter(centerInstance()?.template.book)
  }
}

function initScene() {
  if (!host.value) return
  layer = runtime.attach(
    host.value,
    { draw: renderLoop, resize: resizeRenderer, fallback: showFallback },
    props.quality,
    props.paused,
  )
  if (!layer) return showFallback()
  renderer = layer.renderer
  // NeutralToneMapping 在高光区柔和压缩同时避免偏色，忠实还原真实封面原色。
  renderer.toneMapping = THREE.NeutralToneMapping
  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(22, 1, 0.1, 60)
  daylight = createDaylight(scene)
  shelfGroup = new THREE.Group()
  hitGroup = new THREE.Group()
  scene.add(shelfGroup)
  // 代理独立于渲染树，仅更新参与拾取的书位，不随书体 LOD 或阴影通道重复遍历。

  buildCabinet()
  resizeRenderer()
  buildTemplates()
  buildEndlessRing()
  updateCursorStyle()

  invalidate()
}

function showFallback() {
  webglSupported.value = false
  releaseScene()
}

function focusInstanceSmoothly(inst: BookInstance) {
  finishMotion()
  pointerInStage = false
  clearFocus()
  activeSlotForKb = inst.slotIndex
  scrollVelocity = 0
  snapPending = false
  const targetScroll = scrollDist - trackAt(inst.trackBase)
  if (motionReduced.value) {
    scrollDist = targetScroll
    snapTargetScroll = null
    snapTargetId = ''
    notifyCenter(inst.template.book)
  } else {
    snapTargetScroll = targetScroll
    snapTargetId = inst.template.book.id
  }
  invalidate()
}

function stepGalleryBook(dir: -1 | 1) {
  if (!instances.length) return
  const count = instances.length
  const current =
    (snapTargetId ? instances.findIndex(item => item.template.book.id === snapTargetId) : -1) >= 0
      ? instances.findIndex(item => item.template.book.id === snapTargetId)
      : (centerInstance()?.slotIndex ?? activeSlotForKb)
  const nextSlot = loops ? (current + dir + count) % count : THREE.MathUtils.clamp(current + dir, 0, count - 1)
  const nextInst = instances[nextSlot]
  const refScroll = snapTargetScroll ?? scrollDist
  const stepOffset = loops
    ? wrapSigned(nextInst.trackBase + refScroll, ringTotalLen)
    : nextInst.trackBase + refScroll
  const targetScroll = refScroll - stepOffset
  scrollVelocity = 0
  snapPending = false
  activeSlotForKb = nextSlot
  if (motionReduced.value) {
    scrollDist = targetScroll
    snapTargetScroll = null
    snapTargetId = ''
    notifyCenter(nextInst.template.book)
  } else {
    snapTargetScroll = targetScroll
    snapTargetId = nextInst.template.book.id
  }
  invalidate()
}

function handleContextMenu(e: MouseEvent) {
  if (!webglSupported.value || blocked.value) return
  if (Date.now() - lastLongPressAt < 600) {
    e.preventDefault()
    return
  }
  const hit = hitBookAtClient(e.clientX, e.clientY)
  if (!hit) return
  e.preventDefault()
  emit('quick', hit.template.book, { x: e.clientX, y: e.clientY })
}

function handlePointerDown(e: PointerEvent) {
  if (blocked.value || !webglSupported.value) return
  longPressTriggered = false
  if (e.pointerType === 'touch') {
    activeTouchPointers.set(e.pointerId ?? 0, { x: e.clientX, y: e.clientY })
    if (props.layoutMode === 'arc' && activeTouchPointers.size === 2) {
      if (activePointerId !== null) {
        try {
          containerRef.value?.releasePointerCapture?.(activePointerId)
        } catch {
          // ignore if already released
        }
      }
      const [p1, p2] = Array.from(activeTouchPointers.values())
      pinchStartDist = Math.hypot(p2.x - p1.x, p2.y - p1.y)
      pinchStartSpread = arcSpreadTarget
      isPinching = true
      wasPinching = true
      isDragging = false
      isScrubbing = false
      activePointerId = null
      dragMoved = false
      dragSamples = []
      cancelLongPress()
      updateCursorStyle()
      return
    }
  }
  if (isDragging || isPinching || (e.button !== 0 && e.pointerType === 'mouse')) return
  handlePointerMove(e)
  isDragging = true
  isScrubbing = false
  wasPinching = false
  activePointerId = e.pointerId ?? 0
  dragMoved = false
  dragStartX = e.clientX
  dragStartY = e.clientY
  dragStartScroll = scrollDist
  scrollVelocity = 0
  snapPending = false
  snapTargetScroll = null
  snapTargetId = ''
  dragSamples = [{ x: e.clientX, t: performance.now() }]
  lastWorldPerPx = getWorldPerPixel()
  containerRef.value?.setPointerCapture?.(e.pointerId)
  updateCursorStyle()

  if (e.pointerType === 'touch') {
    const hit = hitBookAtClient(e.clientX, e.clientY)
    if (hit) {
      cancelLongPress()
      longPressPointerId = e.pointerId ?? 0
      longPressPointerType = e.pointerType
      longPressStartX = e.clientX
      longPressStartY = e.clientY
      longPressBook = hit.template.book
      longPressTimer = setTimeout(() => {
        longPressTimer = null
        if (disposed || blocked.value || !longPressBook || isPinching || dragMoved) return
        const book = longPressBook
        const coords = { x: longPressStartX, y: longPressStartY }
        longPressTriggered = true
        lastLongPressAt = Date.now()
        isDragging = false
        isScrubbing = false
        activePointerId = null
        cancelLongPress()
        updateCursorStyle()
        emit('quick', book, coords)
      }, LONG_PRESS_MS)
    }
  }
}

function handlePointerMove(e: PointerEvent) {
  if (blocked.value || !webglSupported.value) return
  if (e.pointerType === 'touch' && activeTouchPointers.has(e.pointerId ?? 0)) {
    activeTouchPointers.set(e.pointerId ?? 0, { x: e.clientX, y: e.clientY })
  }
  if (isPinching) {
    if (activeTouchPointers.size >= 2 && pinchStartDist > 10) {
      const [p1, p2] = Array.from(activeTouchPointers.values())
      const dist = Math.hypot(p2.x - p1.x, p2.y - p1.y)
      const ratio = dist / pinchStartDist
      setArcSpread(pinchStartSpread + (ratio - 1) * clampedSensitivity.value)
    }
    return
  }
  if (isDragging && (e.pointerId ?? 0) !== activePointerId) return
  const container = containerRef.value
  if (!container) return
  const rect = container.getBoundingClientRect()
  const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1
  const ny = -(((e.clientY - rect.top) / rect.height) * 2 - 1)
  pointerNdc.set(nx, ny)
  pointerInStage = true

  if (longPressPointerId === (e.pointerId ?? 0)) {
    if (Math.hypot(e.clientX - longPressStartX, e.clientY - longPressStartY) > tapTolerance(longPressPointerType)) {
      cancelLongPress()
    }
  }

  if (isDragging && activePointerId === (e.pointerId ?? 0)) {
    const dx = e.clientX - dragStartX
    const dy = e.clientY - dragStartY
    const dist = Math.hypot(dx, dy)
    if (dist > tapTolerance(e.pointerType)) {
      if (!dragMoved) {
        finishMotion()
        dragMoved = true
        if (props.layoutMode !== 'spine' || e.pointerType !== 'touch') {
          setHoveredSlot(null)
        }
      }
    }
    if (dragMoved) {
      if (props.layoutMode === 'spine' && e.pointerType === 'touch') {
        isScrubbing = true
        updateRaycast()
        if (Math.abs(dy) > Math.abs(dx)) {
          dragSamples = []
          return
        }
      }
      // 1:1 tactile drag locking books right beneath the cursor, with gentle elastic edge damping
      scrollDist = applyElasticTrack(dragStartScroll + dx * lastWorldPerPx * 1.06 * clampedSensitivity.value)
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
  if (!webglSupported.value) return
  const pid = e.pointerId ?? 0
  if (e.pointerType === 'touch') {
    activeTouchPointers.delete(pid)
  }
  if (isPinching) {
    if (activeTouchPointers.size < 2) {
      isPinching = false
      pinchStartDist = 0
    }
    return
  }
  if (longPressPointerId === pid) {
    cancelLongPress()
  }
  if (longPressTriggered) {
    longPressTriggered = false
    try {
      containerRef.value?.releasePointerCapture?.(e.pointerId)
    } catch {
      // ignore if already released
    }
    isDragging = false
    isScrubbing = false
    activePointerId = null
    dragSamples = []
    updateCursorStyle()
    return
  }
  if (!isDragging || (activePointerId !== null && pid !== activePointerId)) return
  const wasClick = !dragMoved && e.type !== 'pointercancel' && !wasPinching
  isDragging = false
  isScrubbing = false
  wasPinching = false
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
        if (props.layoutMode === 'arc') {
          const center = centerInstance()
          const wrapped = trackAt(inst.trackBase)
          if (center !== inst && Math.abs(wrapped) > Math.max(0.28, inst.template.w * 0.35)) {
            focusInstanceSmoothly(inst)
            dragSamples = []
            updateCursorStyle()
            return
          }
        }
        emit('select', inst.template.book, inst.template.bookIndex)
      }
    }
  } else if (dragMoved && !motionReduced.value && e.type !== 'pointercancel') {
    if (dragSamples.length >= 2) {
      const first = dragSamples[0]
      const last = dragSamples[dragSamples.length - 1]
      const dtMs = Math.max(16, last.t - first.t)
      const pxPerSec = ((last.x - first.x) / dtMs) * 1000
      scrollVelocity = THREE.MathUtils.clamp(pxPerSec * lastWorldPerPx * 1.06 * clampedSensitivity.value, -24, 24)
    }
    if (props.layoutMode === 'gallery') snapPending = true
  }
  dragSamples = []
  updateCursorStyle()
}

function handlePointerLeave() {
  pointerInStage = false
  if (!isDragging) {
    cancelLongPress()
    setHoveredSlot(null)
  }
}

function handleWheel(e: WheelEvent) {
  if (blocked.value || e.ctrlKey || isDragging) return
  if (props.layoutMode === 'arc' && e.shiftKey) {
    const raw = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX
    if (Math.abs(raw) < 1) return
    e.preventDefault()
    const step = (e.deltaMode === 1 ? raw * 18 : raw) * 0.0012 * clampedSensitivity.value
    setArcSpread(arcSpreadTarget + step)
    return
  }
  const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY
  if (Math.abs(delta) < 1) return
  e.preventDefault()
  if (!webglSupported.value) {
    fallbackRow.value?.scrollBy({ left: delta * clampedSensitivity.value })
    return
  }
  finishMotion()
  setHoveredSlot(null)
  if (props.layoutMode === 'gallery' && isDiscreteWheelTick(e)) {
    stepGalleryBook(delta > 0 ? 1 : -1)
    return
  }
  snapTargetScroll = null
  snapTargetId = ''
  if (motionReduced.value) {
    scrollDist -= delta * lastWorldPerPx * clampedSensitivity.value
  } else {
    scrollVelocity = THREE.MathUtils.clamp(scrollVelocity - delta * 0.042 * clampedSensitivity.value, -22, 22)
    if (props.layoutMode === 'gallery') snapPending = true
  }
  invalidate()
}

function notifyCenter(book?: ShelfBookData) {
  if (!book || lastCenterId === book.id) return
  lastCenterId = book.id
  emit('center-change', book)
}

/** 返回视口像素下的书身边界；持书期间仍可查询被遮蔽的原书位。 */
function bookOrigin(id: string) {
  if (!webglSupported.value) {
    const index = props.books.findIndex(book => book.id === id)
    const rect = fallbackRow.value?.children[index]?.getBoundingClientRect()
    if (rect && rect.width && rect.height && rect.left < window.innerWidth && rect.right > 0) return rect
    return
  }
  const inst = instances.find(item => item.template.book.id === id)
  if (!inst?.group.visible || !host.value || !camera || !hasFrame) return
  return projectShelfBook(inst.group, inst.template, camera, host.value)
}

/** 切换场景无需等待惯性结束后再上报中心。 */
function currentBook() {
  if (props.heldId) return props.books.find(book => book.id === props.heldId)
  if (webglSupported.value) return centerInstance()?.template.book
  return props.books.find(book => book.id === (lastCenterId || props.focusId))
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
  finishMotion()
  pointerInStage = false
  clearFocus()
  activeSlotForKb = index
  scrollDist = -instances[index].trackBase
  scrollVelocity = 0
  snapPending = false
  snapTargetScroll = null
  snapTargetId = ''
  invalidate()
}

function focus(id: string) {
  centerOn(id)
}

function resetView() {
  arcSpread = 1
  arcSpreadTarget = 1
  scrollVelocity = 0
  snapPending = false
  snapTargetScroll = null
  snapTargetId = ''
  isDragging = false
  activePointerId = null
  dragMoved = false
  resetTouchState()
  clearFocus()
  if (webglSupported.value && scene && camera) {
    finishMotion()
    curve = props.layoutMode === 'arc' ? arcCabinetCurve() : 0
    cabinet?.setCurve(curve)
    updateCameraFraming()
  }
  const targetId = currentBook()?.id || props.books[0]?.id
  if (targetId) centerOn(targetId)
  else invalidate()
}

function focusStep(dir: -1 | 1) {
  if (blocked.value) return
  finishMotion()
  if (!webglSupported.value) {
    const count = props.books.length
    if (!count) return
    const current =
      hoverIndex.value ??
      Math.max(
        0,
        props.books.findIndex(book => book.id === lastCenterId),
      )
    const next = (current + dir + count) % count
    updateHover(next)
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
  snapPending = false
  snapTargetScroll = null
  snapTargetId = ''
  setHoveredSlot(nextSlot)
}

function clearFocus() {
  setHoveredSlot(null)
  if (!webglSupported.value) updateHover(null)
}

function handleKeydown(e: KeyboardEvent) {
  if (blocked.value || e.defaultPrevented || e.altKey || e.metaKey || e.ctrlKey) return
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
  } else if (e.key === 'Enter' && !webglSupported.value && hoverIndex.value !== null) {
    emit('select', props.books[hoverIndex.value], hoverIndex.value)
  } else if (e.key === 'Enter' && hoveredSlot !== null && instances[hoveredSlot]) {
    const inst = instances[hoveredSlot]
    emit('select', inst.template.book, inst.template.bookIndex)
  }
}

// 无 WebGL 时沿用同一批书衣贴图，只在首次挂载或切换布局时绘制。
const fallbackRow = ref<HTMLElement | null>(null)
let fallbackTimer: ReturnType<typeof setTimeout> | undefined
function onFallbackContextMenu(book: ShelfBookData, e: MouseEvent) {
  if (blocked.value) return
  if (Date.now() - lastLongPressAt < 600) return
  emit('quick', book, { x: e.clientX, y: e.clientY })
}
function onFallbackPointerDown(book: ShelfBookData, e: PointerEvent) {
  longPressTriggered = false
  if (blocked.value || e.pointerType !== 'touch') return
  cancelLongPress()
  longPressPointerId = e.pointerId ?? 0
  longPressPointerType = e.pointerType
  longPressStartX = e.clientX
  longPressStartY = e.clientY
  longPressBook = book
  longPressTimer = setTimeout(() => {
    longPressTimer = null
    if (disposed || blocked.value || !longPressBook) return
    const target = longPressBook
    const coords = { x: longPressStartX, y: longPressStartY }
    longPressTriggered = true
    lastLongPressAt = Date.now()
    cancelLongPress()
    emit('quick', target, coords)
  }, LONG_PRESS_MS)
}
function onFallbackPointerMove(e: PointerEvent) {
  if (longPressPointerId !== (e.pointerId ?? 0)) return
  if (Math.hypot(e.clientX - longPressStartX, e.clientY - longPressStartY) > tapTolerance(longPressPointerType)) {
    cancelLongPress()
  }
}
function onFallbackPointerUp(e: PointerEvent) {
  if (longPressPointerId === (e.pointerId ?? 0)) cancelLongPress()
}
function onFallbackClick(book: ShelfBookData, idx: number, e: MouseEvent) {
  if (longPressTriggered) {
    longPressTriggered = false
    e.preventDefault()
    return
  }
  if (props.layoutMode === 'arc') {
    const currentId = lastCenterId || props.focusId || props.books[0]?.id
    if (book.id !== currentId) {
      centerOn(book.id)
      return
    }
  }
  emit('select', book, idx)
}
function onFallbackScroll() {
  clearTimeout(fallbackTimer)
  fallbackTimer = setTimeout(() => {
    const row = fallbackRow.value
    if (!row || blocked.value || !row.children.length) return
    const middle = row.scrollLeft + row.clientWidth / 2
    const offset = (child: HTMLElement) => Math.abs(child.offsetLeft + child.offsetWidth / 2 - middle)
    const children = Array.from(row.children) as HTMLElement[]
    const nearest = children.reduce((a, b) => (offset(a) < offset(b) ? a : b))
    notifyCenter(props.books[children.indexOf(nearest)])
  }, 140)
}
const printRequests = new WeakMap<HTMLCanvasElement, () => void>()
const vPrint = {
  mounted(canvas: HTMLCanvasElement, { value: book }: { value: ShelfBookData }) {
    const isSpine = props.layoutMode === 'spine'
    const print = isSpine ? generateSpineCanvas(book) : generateFrontCoverCanvas(book)
    canvas.width = print.width
    canvas.height = print.height
    canvas.getContext('2d')?.drawImage(print, 0, 0)
    if (bookAppearance(book).finished) printReadingMark(canvas, book, isSpine)
    if (isSpine && book.coverUrl) {
      printRequests.set(
        canvas,
        runtime.covers.request(book.coverUrl, book.id === props.focusId ? 0 : 1, image => {
          if (image && canvas.isConnected) drawRealImageOnSpine(canvas, image)
        }),
      )
    }
  },
  beforeUnmount(canvas: HTMLCanvasElement) {
    printRequests.get(canvas)?.()
    printRequests.delete(canvas)
  },
}

const vThumb = {
  mounted(canvas: HTMLCanvasElement, { value: book }: { value: ShelfBookData }) {
    const src = generateFrontCoverCanvas(book, 96)
    canvas.width = src.width
    canvas.height = src.height
    canvas.getContext('2d')?.drawImage(src, 0, 0)
  },
  updated(canvas: HTMLCanvasElement, { value: book }: { value: ShelfBookData }) {
    const src = generateFrontCoverCanvas(book, 96)
    canvas.width = src.width
    canvas.height = src.height
    canvas.getContext('2d')?.drawImage(src, 0, 0)
  },
}

watch([() => props.books, () => props.quality], ([books, quality], [prevBooks, prevQuality]) => {
  finishMotion()
  snapPending = false
  snapTargetScroll = null
  snapTargetId = ''
  grainOffset = 0
  const target =
    books !== prevBooks
      ? props.focusId || books[0]?.id
      : centerInstance()?.template.book.id || props.focusId || lastCenterId
  if (books !== prevBooks) lastCenterId = ''
  clearFocus()
  if (webglSupported.value && scene && renderer) {
    if (quality !== prevQuality) {
      runtime.covers.setQuality(quality)
      renderer.shadowMap.enabled = quality !== 'low'
      buildCabinet()
      resizeRenderer()
    }
    buildTemplates()
    buildEndlessRing(target)
    if (props.heldId) {
      reframeHeld = true
      layer?.invalidate()
    }
  } else void nextTick(() => centerOn(target))
})

watch(
  () => props.paused,
  paused => {
    layer?.pause(paused || document.hidden)
    if (!paused && !document.hidden) invalidate()
    else {
      finishMotion()
      pointerInStage = false
      clearFocus()
      isDragging = false
      activePointerId = null
      resetTouchState()
      scrollVelocity = 0
      snapPending = false
      snapTargetScroll = null
      snapTargetId = ''
    }
  },
)
watch(
  () => props.heldId,
  id => {
    pointerInStage = false
    scrollVelocity = 0
    snapPending = false
    snapTargetScroll = null
    snapTargetId = ''
    isDragging = false
    activePointerId = null
    resetTouchState()
    clearFocus()
    if (!id) {
      if (motion && camera) {
        // 预览可能打断变形，从冻结的画面继续，而非按预览耗时跨到终点。
        motion = startShelfMotion(
          camera,
          instances.map(inst => inst.group),
          props.layoutMode,
          props.layoutMode,
          curve,
          grain,
          props.layoutMode === 'arc' ? arcCabinetCurve() : 0,
        )
      }
      invalidate()
      return
    }
    // 点击边缘书时不强制居中。只有预览步进到屏幕外时才换到新的书位。
    if (!bookOrigin(id)) {
      centerOn(id)
      reframeHeld = true
    }
    layer?.invalidate()
  },
  { flush: 'post' },
)
watch(fallbackRow, row => {
  if (row) centerOn(props.focusId || lastCenterId || props.books[0]?.id)
})

// 等降级书列完成 DOM 更新后再定位。同一帧切换模式和书目时，只接受一次新锚点。
watch(
  [() => props.layoutMode, () => props.focusId],
  ([mode, id], [previousMode, previousId]) => {
    if (mode === previousMode) {
      if (props.heldId) return
      // 父级回传刚刚上报的中心时，不要收回键盘抽出的书。
      if (id !== lastCenterId || (webglSupported.value && centerInstance()?.template.book.id !== id)) centerOn(id)
      return
    }
    const target = id && id !== previousId ? id : undefined
    pointerInStage = false
    isDragging = false
    activePointerId = null
    resetTouchState()
    clearFocus()
    scrollVelocity = 0
    snapPending = false
    snapTargetScroll = null
    snapTargetId = ''
    if (webglSupported.value && scene && camera) {
      // 动效与画质解耦：low 画质在 still=false 时仍平滑过渡，high 画质在 still=true 时直接到位。
      const animate = hasFrame && !blocked.value && !motionReduced.value
      const targetCurve = mode === 'arc' ? arcCabinetCurve() : 0
      motion = animate
        ? startShelfMotion(
            camera,
            instances.map(inst => inst.group),
            previousMode,
            mode,
            curve,
            grain,
            targetCurve,
          )
        : undefined
      if (!motion) {
        curve = targetCurve
        cabinet?.setCurve(curve)
        updateCameraFraming()
      }
      buildEndlessRing(target)
      // 不将书列宽度变化解释为拖动，防止背板随布局宽度突然滑走。
      grainOffset = grain - scrollDist
      settleTime = 0
    } else centerOn(target || lastCenterId || id)
  },
  { flush: 'post' },
)

watch([() => props.stageMood, () => props.finish], () => {
  if (!webglSupported.value || !scene || !renderer) return
  finishMotion()
  buildCabinet()
})

function handleVisibilityChange() {
  if (document.hidden) {
    layer?.pause(true)
    resetTouchState()
    finishMotion()
    isDragging = false
    activePointerId = null
    scrollVelocity = 0
    snapPending = false
    snapTargetScroll = null
    snapTargetId = ''
    lastFrameTime = 0
  } else if (!props.paused) {
    layer?.pause(false)
    invalidate()
  }
}

defineExpose({ focusStep, focus, clearFocus, resetView, currentBook, bookOrigin })

onMounted(() => {
  motionPreference?.addEventListener?.('change', syncMotion)
  document.addEventListener('visibilitychange', handleVisibilityChange)
  try {
    initScene()
  } catch (error) {
    if (import.meta.env.DEV) console.warn('3D 书架初始化失败', error)
    showFallback()
  }
  window.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  motionPreference?.removeEventListener?.('change', syncMotion)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  disposed = true
  clearTimeout(fallbackTimer)
  resetTouchState()
  window.removeEventListener('keydown', handleKeydown)
  releaseScene()
})

function releaseScene() {
  if (!layer) return
  motion = undefined
  layer.release()
  layer = undefined
  disposeTemplatesAndInstances()
  cabinet?.dispose()
  cabinet = null
  bookends?.dispose()
  envMapHandle?.dispose()
  daylight?.dispose()
  coverBump?.dispose()
  coverRoughness?.dispose()
  spotUvRoughness?.dispose()
  spineCreaseBump?.dispose()
  headbandTex?.dispose()
  headbandMat?.dispose()
  pageTopTexSet?.dispose()
  pageSideTexSet?.dispose()
  contactAoTex?.dispose()
  shelfPageTopMat?.dispose()
  shelfPageSideMat?.dispose()
  spineEdgeMat?.dispose()
  bookmarkMat?.dispose()
  bookmarkGeom?.dispose()
  hitMat?.dispose()
  renderer = null
  scene = null
  camera = null
}
</script>

<template>
  <div
    ref="containerRef"
    class="manga-shelf-3d"
    :class="[
      `manga-shelf-3d--${stageMood}`,
      `manga-shelf-3d--${layoutMode}`,
      { 'is-fallback': !webglSupported, 'is-still': motionReduced },
    ]"
    @pointerdown="handlePointerDown"
    @pointermove="handlePointerMove"
    @pointerup="finishDrag"
    @pointercancel="finishDrag"
    @pointerleave="handlePointerLeave"
    @contextmenu="handleContextMenu"
    @wheel="handleWheel"
  >
    <div v-if="webglSupported" ref="host" class="manga-shelf-3d__canvas" />

    <!-- WebGL 不可用时的 CSS 3D 降级书架 -->
    <div v-else class="manga-shelf-3d__fallback" :class="`fallback--${layoutMode}`">
      <div ref="fallbackRow" class="fallback-row" @scroll="onFallbackScroll" @mouseleave="updateHover(null)">
        <button
          v-for="(book, idx) in books"
          :key="`${book.id}-${layoutMode}-${book.progress}`"
          type="button"
          class="fallback-book"
          :aria-label="book.title"
          :class="{
            'is-peak': hoverIndex === idx,
            'is-held': book.id === heldId,
            reading: book.progress && book.progress < 1,
            'is-unread': isUnreadBook(book),
          }"
          @mouseenter="updateHover(idx)"
          @mouseleave="updateHover(null)"
          @focus="updateHover(idx)"
          @blur="updateHover(null)"
          @pointerdown="onFallbackPointerDown(book, $event)"
          @pointermove="onFallbackPointerMove($event)"
          @pointerup="onFallbackPointerUp($event)"
          @pointercancel="onFallbackPointerUp($event)"
          @contextmenu.prevent="onFallbackContextMenu(book, $event)"
          @click="onFallbackClick(book, idx, $event)"
        >
          <img
            v-if="book.coverUrl && layoutMode !== 'spine'"
            :src="book.coverUrl"
            :alt="book.title"
            loading="lazy"
            draggable="false"
          />
          <canvas v-else v-print="book" />
          <span
            v-if="isUnreadBook(book)"
            class="fallback-obi"
            :style="{
              background: getObiPalette(book).bg,
              color: getObiPalette(book).fg,
              '--obi-accent': getObiPalette(book).accent,
            }"
          >
            {{ layoutMode === 'spine' ? '未读' : `未读 · ${book.volumeLabel}` }}
          </span>
        </button>
      </div>
    </div>
    <Transition name="spine-info">
      <div v-if="spineBook" class="spine-card" role="status" aria-atomic="true">
        <img
          v-if="spineBook.coverUrl && thumbFailedId !== spineBook.id"
          :key="`img-${spineBook.id}`"
          class="spine-card__thumb"
          :src="spineBook.coverUrl"
          :alt="spineBook.title"
          loading="lazy"
          decoding="async"
          draggable="false"
          @error="thumbFailedId = spineBook.id"
        />
        <canvas v-else :key="`cvs-${spineBook.id}`" v-thumb="spineBook" class="spine-card__thumb" aria-hidden="true" />
        <div class="spine-card__meta">
          <span>{{ spineBook.title }}</span>
          <small v-if="spineBook.volumeLabel">{{ spineBook.volumeLabel }}</small>
          <small v-if="spineProgressLabel" class="spine-card__progress">{{ spineProgressLabel }}</small>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped lang="scss">
.manga-shelf-3d {
  position: relative;
  container-type: size;
  overflow: hidden;
  block-size: 100%;
  cursor: grab;
  inline-size: 100%;
  touch-action: pan-y;
  user-select: none;
}

.manga-shelf-3d--arc:not(.is-fallback),
.manga-shelf-3d--spine:not(.is-fallback) {
  touch-action: none;
}

.manga-shelf-3d__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

// 书名固定在层板下方，不随鼠标移位，也不接管抽书和拖动。
.spine-card {
  position: absolute;
  z-index: 2;
  inset-inline: 0;
  inset-block-end: max(14cqh, calc(env(safe-area-inset-bottom) + 4.5rem));
  margin-inline: auto;
  display: flex;
  align-items: center;
  gap: 0.55rem;
  inline-size: fit-content;
  max-inline-size: min(32rem, 90cqw);
  padding: 0.4rem 0.95rem 0.4rem 0.45rem;
  border: 1px solid var(--line, var(--stage-line));
  border-radius: 0.75rem;
  background: var(--glass-strong, var(--stage-glass));
  box-shadow: 0 10px 26px rgba(4, 7, 12, 0.32);
  color: var(--ink, var(--stage-ink));
  font-size: var(--mp-text-body);
  line-height: 1.45;
  pointer-events: none;
  white-space: nowrap;

  .spine-card__thumb {
    flex: none;
    inline-size: 1.7rem;
    block-size: 2.5rem;
    border-radius: 4px;
    object-fit: cover;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.36);
  }

  .spine-card__meta {
    display: flex;
    align-items: baseline;
    gap: 0.55rem;
    min-inline-size: 0;
  }

  span,
  small {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  span {
    font-weight: 600;
  }

  small {
    flex: none;
    max-inline-size: 30cqw;
    color: var(--ink-muted, var(--stage-muted));
    font-variant-numeric: tabular-nums;
  }

  .spine-card__progress {
    color: var(--brass, var(--stage-brass));
    font-weight: 600;
  }
}

@container (height < 460px) {
  .spine-card {
    inset-block-end: max(6cqh, env(safe-area-inset-bottom));
  }
}

.spine-info-enter-active,
.spine-info-leave-active {
  transition:
    opacity 0.16s ease,
    transform 0.2s cubic-bezier(0.2, 0.72, 0.24, 1);
}

.spine-info-enter-from,
.spine-info-leave-to {
  opacity: 0;
  transform: translateY(6px);
}

.is-fallback {
  touch-action: auto;
  background: var(--mp-muted);
}

.manga-shelf-3d__fallback {
  --board: #343b46;
  --brass: #f2bd27;
  --wall: #e3e7ed;
  --hole: rgba(48, 58, 74, 0.2);

  position: relative;
  block-size: 100%;
  container-type: size;
  background:
    radial-gradient(ellipse at 32% 10%, rgba(255, 252, 246, 0.5), transparent 58%),
    linear-gradient(
      180deg,
      rgba(18, 24, 34, 0.14),
      transparent 22%,
      transparent 52%,
      rgba(18, 24, 34, 0.2) 76%,
      transparent
    ),
    radial-gradient(circle, var(--hole) 1.5px, transparent 2.2px) 0 0 / 28px 28px,
    var(--wall);
}

.manga-shelf-3d--obsidian .manga-shelf-3d__fallback {
  --board: #2c3440;
  --brass: #e3ae1e;
  --wall: #3b4351;
  --hole: rgba(10, 14, 21, 0.42);
  background:
    radial-gradient(ellipse at 50% 0%, rgba(255, 223, 174, 0.24), transparent 62%),
    linear-gradient(
      180deg,
      rgba(8, 11, 17, 0.3),
      transparent 24%,
      transparent 52%,
      rgba(8, 11, 17, 0.4) 76%,
      transparent
    ),
    radial-gradient(circle, var(--hole) 1.5px, transparent 2.2px) 0 0 / 28px 28px,
    var(--wall);
}

.manga-shelf-3d__fallback::before {
  position: absolute;
  block-size: 9%;
  inset-block-start: 69%;
  inset-inline: 0;
  background:
    linear-gradient(
      180deg,
      rgba(214, 223, 235, 0.72) 0%,
      rgba(214, 223, 235, 0.16) 5%,
      transparent 14%,
      rgba(8, 11, 17, 0.2) 44%,
      var(--brass) 45%,
      var(--brass) 49%,
      rgba(8, 11, 17, 0.34) 51%,
      rgba(8, 11, 17, 0.16) 100%
    ),
    var(--board);
  box-shadow: 0 18px 36px rgba(8, 11, 17, 0.34);
  content: '';
}

.fallback-row {
  position: absolute;
  display: flex;
  align-items: flex-end;
  gap: 2.2cqh;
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
  overflow: visible;
  padding: 0;
  border-radius: 1px 2px 2px 1px;
  /* 日本新書判比例 112 × 176 mm */
  aspect-ratio: 112 / 176;
  block-size: min(47cqh, 92cqw);
  box-shadow:
    -2px 0 0 rgba(14, 18, 26, 0.36),
    5px 9px 14px rgba(8, 11, 17, 0.3);
  transform: perspective(1000px) rotateY(15deg);
  transform-origin: bottom;
  transition:
    transform 0.24s cubic-bezier(0.2, 0.72, 0.24, 1),
    box-shadow 0.24s ease;
}
.fallback-book.is-held {
  visibility: hidden;
}

/* 降级单行本右侧齐平微黄再生纸切口（无硬壳飘口）。 */
.fallback-book::before {
  position: absolute;
  content: '';
  inset-block: 0;
  inset-inline-end: -5px;
  inline-size: 5px;
  background: repeating-linear-gradient(90deg, #d8cfc0 0 1px, #ece5d5 1px 2px);
  border-radius: 0 1px 1px 0;
  box-shadow: 2px 2px 5px rgba(8, 11, 17, 0.22);
  pointer-events: none;
}

.fallback-book:nth-child(3n) {
  aspect-ratio: 128 / 182;
  block-size: min(49cqh, 95cqw);
}

.fallback--spine .fallback-row {
  gap: 1.5px;
  padding-inline: calc(50cqw - 2.2cqh);
}

.fallback-book.reading::after {
  position: absolute;
  content: '';
  top: -8%;
  right: 18%;
  width: min(10px, 24%);
  height: 11%;
  background: #b53c36;
  border-radius: 1px 1px 0 0;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.22);
}

.fallback--spine .fallback-book {
  aspect-ratio: 1 / 8;
  box-shadow: 2px 4px 8px rgba(8, 11, 17, 0.3);
  transform: none;
}

.fallback--spine .fallback-book::before {
  display: none;
}

.fallback--arc .fallback-row {
  perspective: 80cqh;
}

.fallback--arc .fallback-book {
  transform: rotateY(8deg);
}

.fallback-book.is-peak {
  z-index: 1;
  box-shadow:
    -5px 0 0 rgba(14, 18, 26, 0.36),
    10px 18px 28px rgba(8, 11, 17, 0.4);
  transform: translateY(-2.4cqh) scale(1.05);
}

.fallback--spine .fallback-book.is-peak {
  transform: translateY(-6cqh);

  &::before {
    display: block;
    inset: 100% 0 auto;
    inline-size: 100%;
    block-size: 6cqh;
    background: none;
    box-shadow: none;
    pointer-events: auto;
  }
}

.fallback-book :is(canvas, img) {
  display: block;
  block-size: 100%;
  inline-size: 100%;
  border-radius: inherit;
  object-fit: cover;
  pointer-events: none;
}

.fallback-obi {
  position: absolute;
  inset-inline: -1px;
  inset-block-end: 0;
  block-size: 19%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding-inline: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--mp-text-micro);
  font-weight: 700;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.28);
  pointer-events: none;
}

.fallback--spine .fallback-obi {
  writing-mode: vertical-rl;
  font-size: var(--mp-text-micro);
}

.is-still .spine-info-enter-active,
.is-still .spine-info-leave-active,
.is-still .fallback-book {
  transition: none;
}

@media (prefers-reduced-motion: reduce) {
  .spine-info-enter-active,
  .spine-info-leave-active,
  .fallback-book {
    transition: none;
  }
}
</style>
