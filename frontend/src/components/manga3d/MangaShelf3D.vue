<script setup lang="ts">
import * as THREE from 'three'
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

// 参考真实日本漫画单行本：平装无线胶订 + 外包护封（カバー），零飘口、无精装堵头布。
const JACKET_T = 0.0055
const SPINE_WRAP_T = 0.012
const SPINE_LIP = 0.002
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
const canvasRef = ref<HTMLCanvasElement | null>(null)
const webglSupported = ref(true)
const hoverIndex = ref<number | null>(null)
const hoverNearCard = ref(false)
const spineBook = computed(() =>
  props.layoutMode === 'spine' && !props.paused && hoverIndex.value !== null ? props.books[hoverIndex.value] : null,
)

/** 书目缺少简介时不重复标题，也不把云盘文件路径当作正文。 */
const spineSummary = computed(() => {
  const book = spineBook.value
  const summary = book?.summary?.trim()
  return book && book.source !== '115' && summary !== book.title ? summary : ''
})

function updateHover(index: number | null, fromRight = false) {
  hoverIndex.value = index
  hoverNearCard.value = fromRight
  emit('hover-change', index === null ? null : props.books[index], index)
}

function onFallbackEnter(index: number, event: MouseEvent) {
  const rect = containerRef.value?.getBoundingClientRect()
  updateHover(index, !!rect && rect.right - event.clientX < rect.width * 0.36)
}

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
  spineGeom: THREE.BoxGeometry
  pageGeom: THREE.BoxGeometry
  hitGeom: THREE.BoxGeometry
  aoGeom: THREE.PlaneGeometry
  obiGeom?: THREE.BoxGeometry
  obiFrontTex?: THREE.CanvasTexture
  obiSpineTex?: THREE.CanvasTexture
  obiBackTex?: THREE.CanvasTexture
  obiEdgeMat?: THREE.MeshStandardMaterial
  obiFrontMat?: THREE.MeshStandardMaterial
  obiSpineMat?: THREE.MeshStandardMaterial
  obiBackMat?: THREE.MeshStandardMaterial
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
let envMapHandle: ReturnType<typeof createRoomEnvMap> | null = null
let bookends: ReturnType<typeof createBookendPair> | null = null
let shelfGroup: THREE.Group | null = null
let hitGroup: THREE.Group | null = null
let coverBump: THREE.CanvasTexture | null = null
let coverRoughness: THREE.CanvasTexture | null = null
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

// 只给可见书和相邻预读书分配正面贴图；书脊模式的真实封面缩略图单独按需拉取并原位刷新。
const frontCache = new Map<BookTemplate, THREE.CanvasTexture>()
const pendingImages = new Map<BookTemplate, HTMLImageElement>()
const pendingSpineImages = new Map<BookTemplate, HTMLImageElement>()
const spineLoadedSet = new Set<BookTemplate>()
let coverQueue: BookTemplate[] = []
let spineQueue: BookTemplate[] = []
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
function applySpineCoverImage(tpl: BookTemplate, image: HTMLImageElement) {
  if (!image.naturalWidth || spineLoadedSet.has(tpl)) return
  spineLoadedSet.add(tpl)
  drawRealImageOnSpine(tpl.spineTex.image, image)
  tpl.spineTex.needsUpdate = true
  invalidate()
}
function loadSpineImages() {
  while (pendingSpineImages.size < 4 && spineQueue.length && !props.paused && !isTabHidden) {
    const tpl = spineQueue.shift()!
    if (spineLoadedSet.has(tpl) || pendingSpineImages.has(tpl) || !tpl.book.coverUrl) continue
    const image = new Image()
    pendingSpineImages.set(tpl, image)
    image.crossOrigin = 'anonymous'
    image.decoding = 'async'
    const finish = () => {
      if (pendingSpineImages.get(tpl) !== image) return
      pendingSpineImages.delete(tpl)
      if (image.naturalWidth) applySpineCoverImage(tpl, image)
      loadSpineImages()
    }
    image.onload = image.onerror = finish
    image.src = tpl.book.coverUrl
  }
}
function ensureSpineCover(tpl: BookTemplate) {
  if (!tpl.book.coverUrl || spineLoadedSet.has(tpl) || pendingSpineImages.has(tpl)) return
  if (spineQueue.includes(tpl)) return
  spineQueue.push(tpl)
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
        // 复用同一张已下载的封面图，同步刷新书脊中部的封面缩略图窗口。
        applySpineCoverImage(tpl, image)
        invalidate()
      }
      loadImages()
    }
    image.onload = image.onerror = finish
    image.src = tpl.book.coverUrl
  }
  loadSpineImages()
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
  // 展廊略加大偏转角，让白底日漫方脊与完整封面同时呈现。
  const rotY = mode === 'spine' ? Math.PI / 2 : (mode === 'arc' ? 0.24 : 0.44) - angle + tpl.zJitter * 0.55
  const rotZ = mode === 'spine' ? 0 : tpl.leanZ
  return {
    x: mode === 'arc' ? Math.sin(angle) * radius : track,
    y: (Math.abs(Math.sin(rotZ)) * tpl.w) / 2,
    z: mode === 'arc' ? ARC_RADIUS - Math.cos(angle) * radius : depth,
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
  cabinet = createCabinet(props.stageMood, props.layoutMode === 'arc', maxAniso)
  scene.add(cabinet.group)
  if (shelfGroup) {
    bookends = createBookendPair(props.stageMood, maxAniso)
    bookends.left.visible = false
    bookends.right.visible = false
    shelfGroup.add(bookends.left, bookends.right)
  }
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
  spineQueue = []
  for (const image of pendingSpineImages.values()) {
    image.onload = image.onerror = null
    image.removeAttribute('src')
  }
  pendingSpineImages.clear()
  spineLoadedSet.clear()
  for (const tpl of frontCache.keys()) releaseCover(tpl)
  for (const tpl of templates) {
    tpl.spineTex.dispose()
    tpl.frontFaceMat.dispose()
    tpl.spineMat.dispose()
    tpl.edgeMat.dispose()
    tpl.boardGeom.dispose()
    tpl.spineGeom.dispose()
    tpl.pageGeom.dispose()
    tpl.hitGeom.dispose()
    tpl.aoGeom.dispose()
    tpl.obiGeom?.dispose()
    tpl.obiFrontTex?.dispose()
    tpl.obiSpineTex?.dispose()
    tpl.obiBackTex?.dispose()
    tpl.obiEdgeMat?.dispose()
    tpl.obiFrontMat?.dispose()
    tpl.obiSpineMat?.dispose()
    tpl.obiBackMat?.dispose()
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
  coverRoughness ??= createCoverRoughnessTexture()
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
    color: 0xb53c36,
    roughness: 0.88,
    metalness: 0.0,
    side: THREE.DoubleSide,
    envMapIntensity: 0.08,
  })
  bookmarkGeom?.dispose()
  bookmarkGeom = buildRibbonGeometry(props.quality !== 'low')
  templates = books.map((book, bookIndex) => {
    const seed = hashString(book.id)
    // 以固定种子映射三种真实日本漫画判型（新書判为主、B6 青年漫次之、少量 A5 完全版）。
    const formatRoll = unitRand(seed + 17)
    let h: number
    let w: number
    let d: number
    if (formatRoll < 0.62) {
      // 新書判（112 × 176 mm，少年/少女单行本主力开本）
      h = 2.22 + unitRand(seed + 23) * 0.06
      w = h * (0.636 + (unitRand(seed + 11) - 0.5) * 0.012)
      d = 0.175 + unitRand(seed + 37) * 0.068
    } else if (formatRoll < 0.9) {
      // B6 判（128 × 182 mm，青年单行本）
      h = 2.33 + unitRand(seed + 23) * 0.06
      w = h * (0.703 + (unitRand(seed + 11) - 0.5) * 0.014)
      d = 0.215 + unitRand(seed + 37) * 0.072
    } else {
      // A5 判 / 完全版（148 × 210 mm，微收高度以协调书架层高）
      h = 2.52 + unitRand(seed + 23) * 0.06
      w = h * (0.705 + (unitRand(seed + 11) - 0.5) * 0.012)
      d = 0.248 + unitRand(seed + 37) * 0.076
    }
    const zJitter = (unitRand(seed + 53) - 0.5) * 0.12
    const leanZ = (unitRand(seed + 71) - 0.5) * 0.018

    const spineCanvas = generateSpineCanvas(book)

    const spineTex = new THREE.CanvasTexture(spineCanvas)
    spineTex.colorSpace = THREE.SRGBColorSpace
    spineTex.anisotropy = maxAniso

    // 外包护封（カバー）采用轻光泽半哑光 PP 加工纸感，还原真实书店单行本的反光与折痕。
    const edgeMat = new THREE.MeshStandardMaterial({
      color: book.bgPrimary,
      roughness: 0.56,
      envMapIntensity: 0.22,
    })
    const frontFaceMat = new THREE.MeshStandardMaterial({
      color: book.bgPrimary,
      bumpMap: coverBump,
      bumpScale: 0.008,
      roughnessMap: coverRoughness,
      roughness: 1.0,
      envMapIntensity: 0.26,
    })
    const spineMat = new THREE.MeshStandardMaterial({
      map: spineTex,
      roughnessMap: coverRoughness,
      roughness: 1.0,
      envMapIntensity: 0.28,
    })

    // 平装极薄护封前后片 + 胶装方脊微圆角（角背）+ 三边齐平无飘口再生纸芯。
    const boardGeom = new RoundedBoxGeometry(w, h, JACKET_T, 2, JACKET_T * 0.45)
    const spineGeom = new RoundedBoxGeometry(SPINE_WRAP_T, h, d + 0.001, 2, Math.min(0.006, d * 0.03))
    const pageGeom = new THREE.BoxGeometry(w - JACKET_T * 2, h - 0.006, d - JACKET_T * 2)
    const hitGeom = new THREE.BoxGeometry(w + 0.016, h + 0.03, d + 0.014)
    const aoGeom = new THREE.PlaneGeometry(w * 1.24, d * 2.8)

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
      hitGeom,
      aoGeom,
    }

    // 仅为未读新书构建环绕底部的哑光上质纸腰封（帯），与半光泽 PP 护封形成真实材质反差。
    if (isUnreadBook(book)) {
      const obiPal = getObiPalette(book)
      const obiH = h * OBI_RATIO
      const obiFrontTex = new THREE.CanvasTexture(generateObiFrontCanvas(book))
      obiFrontTex.colorSpace = THREE.SRGBColorSpace
      obiFrontTex.anisotropy = maxAniso
      const obiSpineTex = new THREE.CanvasTexture(generateObiSpineCanvas(book))
      obiSpineTex.colorSpace = THREE.SRGBColorSpace
      obiSpineTex.anisotropy = maxAniso
      const obiBackTex = new THREE.CanvasTexture(generateObiBackCanvas(book))
      obiBackTex.colorSpace = THREE.SRGBColorSpace
      obiBackTex.anisotropy = maxAniso

      tpl.obiGeom = new RoundedBoxGeometry(w + OBI_OFFSET * 2, obiH, d + OBI_OFFSET * 2, 1, 0.005)
      tpl.obiFrontTex = obiFrontTex
      tpl.obiSpineTex = obiSpineTex
      tpl.obiBackTex = obiBackTex
      tpl.obiEdgeMat = new THREE.MeshStandardMaterial({
        color: obiPal.bg,
        roughness: 0.86,
        envMapIntensity: 0.1,
      })
      tpl.obiFrontMat = new THREE.MeshStandardMaterial({
        map: obiFrontTex,
        roughness: 0.86,
        envMapIntensity: 0.12,
      })
      tpl.obiSpineMat = new THREE.MeshStandardMaterial({
        map: obiSpineTex,
        roughness: 0.86,
        envMapIntensity: 0.12,
      })
      tpl.obiBackMat = new THREE.MeshStandardMaterial({
        map: obiBackTex,
        roughness: 0.86,
        envMapIntensity: 0.12,
      })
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
    if (prefersReducedMotion || dt <= 0) {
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
    if (mode === 'spine') return (curr.d + next.d) / 2 + 0.008
    return (curr.w + next.w) / 2 + (mode === 'arc' ? 0.16 : 0.14)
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

    // 前护封（外包薄铜版纸）
    const frontMesh = new THREE.Mesh(tpl.boardGeom, [
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.frontFaceMat,
      tpl.edgeMat,
    ])
    frontMesh.position.set(0, tpl.h / 2, tpl.d / 2 - JACKET_T / 2)
    frontMesh.castShadow = true
    frontMesh.receiveShadow = true
    group.add(frontMesh)

    // 后护封（书架视角看不到封底，使用统一书衣底色）
    const backMesh = new THREE.Mesh(tpl.boardGeom, tpl.edgeMat)
    backMesh.position.set(0, tpl.h / 2, -(tpl.d / 2 - JACKET_T / 2))
    backMesh.castShadow = true
    backMesh.receiveShadow = true
    group.add(backMesh)

    // 平装胶装方脊（角背微圆角）：-X 面贴白底五段式日漫方脊图文，其余棱边统一微暖白纸色。
    const spineMesh = new THREE.Mesh(tpl.spineGeom, [
      spineEdgeMat!,
      tpl.spineMat,
      spineEdgeMat!,
      spineEdgeMat!,
      spineEdgeMat!,
      spineEdgeMat!,
    ])
    spineMesh.position.set(-tpl.w / 2 + SPINE_WRAP_T / 2 - SPINE_LIP, tpl.h / 2, 0)
    spineMesh.castShadow = true
    spineMesh.receiveShadow = true
    group.add(spineMesh)

    // 三边齐平的微黄再生纸芯（顶/底含折口缝隙与背胶线，无精装飘口与堵头布）
    const pageMesh = new THREE.Mesh(tpl.pageGeom, pageMats)
    pageMesh.position.set(0, tpl.h / 2, 0)
    pageMesh.receiveShadow = true
    group.add(pageMesh)

    // 未读新书底部环绕独立腰封（帯），打开阅读后自然摘除露出底部护封与出版社标。
    if (tpl.obiGeom && tpl.obiEdgeMat && tpl.obiFrontMat && tpl.obiSpineMat && tpl.obiBackMat) {
      const obiH = tpl.h * OBI_RATIO
      const obiMesh = new THREE.Mesh(tpl.obiGeom, [
        tpl.obiEdgeMat,
        tpl.obiSpineMat,
        tpl.obiEdgeMat,
        tpl.obiEdgeMat,
        tpl.obiFrontMat,
        tpl.obiBackMat,
      ])
      obiMesh.position.set(0, obiH / 2 + 0.002, 0)
      obiMesh.receiveShadow = true
      group.add(obiMesh)
    }

    const progress = tpl.book.progress ?? 0
    if (progress > 0 && progress < 1) {
      const ribbon = new THREE.Mesh(bookmarkGeom!, bookmarkMat!)
      ribbon.position.set(tpl.w * 0.24, tpl.h + 0.045, (0.5 - progress) * (tpl.d - 2 * JACKET_T))
      ribbon.rotation.set(-0.1, -0.28, -0.06)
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
    // NDC 的水平范围为 [-1, 1]，右侧 36% 预留给介绍卡。
    updateHover(inst.template.bookIndex, pointerInStage && pointerNdc.x > 0.28)
  } else {
    updateHover(null)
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
  clampTrack(dt)
  cabinet?.scroll(scrollDist)
  const mode = props.layoutMode
  const count = instances.length
  const radius = visibleRadius()
  const waveAmp = WAVE_MULTIPLIERS[props.wavePreset]

  // 小书库不循环时在左右最外侧书籍旁布置哑光铜书挡，随轨道与弧度同步。
  if (bookends) {
    const showEnds = !loops && count > 0
    bookends.left.visible = bookends.right.visible = showEnds
    if (showEnds) {
      const placeEnd = (mesh: THREE.Group, inst: BookInstance, side: -1 | 1) => {
        const wrapped = trackAt(inst.trackBase)
        const base = getSlotPlacement(wrapped, inst.template, mode)
        const halfSpan =
          (Math.abs(Math.cos(base.rotY)) * inst.template.w) / 2 + (Math.abs(Math.sin(base.rotY)) * inst.template.d) / 2
        const endTrack = wrapped + side * (halfSpan + 0.09)
        const angle = mode === 'arc' ? endTrack / ARC_RADIUS : 0
        const r = ARC_RADIUS - (mode === 'spine' ? 0 : -0.08)
        mesh.position.set(
          mode === 'arc' ? Math.sin(angle) * r : endTrack,
          0,
          mode === 'arc' ? ARC_RADIUS - Math.cos(angle) * r : mode === 'spine' ? 0 : -0.08,
        )
        mesh.rotation.set(0, -angle, 0)
      }
      placeEnd(bookends.left, instances[0], -1)
      placeEnd(bookends.right, instances[count - 1], 1)
    }
  }

  // Update exact wrapped hitboxes first so raycast matches live scroll positions
  for (let i = 0; i < count; i += 1) {
    const inst = instances[i]
    const wrapped = trackAt(inst.trackBase)
    const place = getSlotPlacement(wrapped, inst.template, mode)
    // 大书库的首尾册不能从弧背绕回视野或被误选。
    inst.group.visible = inst.aoMesh.visible = Math.abs(wrapped) < radius
    inst.hitMesh.layers.mask = inst.group.visible ? 1 : 0
    const offset = SPINE_LIP / 2
    // 抬升后保留原书位的命中范围，同时允许点击伸出的一截书脊。
    const raised = mode === 'spine' && hoveredSlot === i ? Math.max(0, inst.spring.y) : 0
    inst.hitMesh.scale.y = 1 + raised / inst.template.h
    inst.hitMesh.position.set(
      place.x - Math.cos(place.rotY) * offset,
      place.y + (inst.template.h + raised) / 2,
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
    if (mode !== 'spine') {
      useCover(tpl)
      visibleCovers++
    } else {
      ensureSpineCover(tpl)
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

    if (mode === 'spine') {
      // 紧排书脊只沿竖直方向抬升，不抽出、翻面或挤动邻册。
      if (activeIdx === i) ty += SPINE_LIFT
    } else if (activeIdx !== null) {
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

    const x = mode === 'spine' ? place.x : s.x
    const ry = s.ry
    inst.group.position.set(x, s.y, s.z)
    inst.group.rotation.set(s.rx, ry, s.rz)

    const lift = THREE.MathUtils.clamp(s.y / 0.2, 0, 1)
    const angle = mode === 'arc' ? wrapped / ARC_RADIUS : 0
    const edge = ARC_RADIUS - (ARC_RADIUS - SHELF_FRONT) * Math.cos(angle)
    inst.aoMesh.position.set(x, 0.003, Math.min(s.z, edge - tpl.d * 1.45))
    inst.aoMesh.rotation.set(-Math.PI / 2, 0, ry)
    const aoScaleX = mode === 'spine' ? Math.max(0.18, (tpl.d / tpl.w) * 1.05) : 1
    inst.aoMesh.scale.set(aoScaleX, 1 + lift * 0.3, 1)
    const frontExtent = (Math.abs(Math.sin(ry)) * tpl.w) / 2 + tpl.d / 2
    const contact = 1 - THREE.MathUtils.smoothstep(s.z + frontExtent, edge - 0.22, edge)
    inst.aoMat.opacity = (mode === 'spine' ? 0.34 : 0.5) * (1 - lift * 0.85) * contact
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
  // NeutralToneMapping 在高光区柔和压缩同时避免偏色，忠实还原真实封面原色。
  renderer.toneMapping = THREE.NeutralToneMapping
  renderer.toneMappingExposure = props.stageMood === 'alabaster' ? 1.0 : 0.96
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
      // 1:1 tactile drag locking books right beneath the cursor, with gentle elastic edge damping
      scrollDist = applyElasticTrack(dragStartScroll + dx * lastWorldPerPx * 1.06)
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
  setHoveredSlot(nextSlot)
}

function clearFocus() {
  setHoveredSlot(null)
  if (!webglSupported.value) updateHover(null)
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
  } else if (e.key === 'Enter' && !webglSupported.value && hoverIndex.value !== null) {
    emit('select', props.books[hoverIndex.value], hoverIndex.value)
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
    const isSpine = props.layoutMode === 'spine'
    const print = isSpine ? generateSpineCanvas(book) : generateFrontCoverCanvas(book)
    canvas.width = print.width
    canvas.height = print.height
    canvas.getContext('2d')?.drawImage(print, 0, 0)
    if (isSpine && book.coverUrl) {
      const img = new Image()
      img.crossOrigin = 'anonymous'
      img.onload = () => {
        if (canvas.isConnected && img.naturalWidth) drawRealImageOnSpine(canvas, img)
      }
      img.src = book.coverUrl
    }
  },
}

watch([() => props.books, () => props.quality], () => {
  const target = props.focusId ?? centerInstance()?.template.book.id ?? lastCenterId
  clearFocus()
  if (webglSupported.value && scene && renderer) {
    renderer.shadowMap.enabled = props.quality !== 'low'
    buildCabinet()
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
      pointerInStage = false
      clearFocus()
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
  bookends?.dispose()
  envMapHandle?.dispose()
  daylight?.dispose()
  coverBump?.dispose()
  coverRoughness?.dispose()
  pageTopTexSet?.dispose()
  pageSideTexSet?.dispose()
  contactAoTex?.dispose()
  shelfPageTopMat?.dispose()
  shelfPageSideMat?.dispose()
  spineEdgeMat?.dispose()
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
      <div ref="fallbackRow" class="fallback-row" @scroll="onFallbackScroll" @mouseleave="updateHover(null)">
        <button
          v-for="(book, idx) in books"
          :key="`${book.id}-${layoutMode}`"
          type="button"
          class="fallback-book"
          :aria-label="book.title"
          :class="{
            'is-peak': hoverIndex === idx,
            reading: book.progress && book.progress < 1,
            'is-unread': isUnreadBook(book),
          }"
          @mouseenter="onFallbackEnter(idx, $event)"
          @mouseleave="updateHover(null)"
          @focus="updateHover(idx)"
          @blur="updateHover(null)"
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
      <aside
        v-if="spineBook"
        class="spine-card"
        :class="{ 'near-book': hoverNearCard }"
        aria-live="polite"
        aria-atomic="true"
        aria-label="书籍介绍"
      >
        <div class="spine-meta">
          <span>{{ spineBook.volumeLabel }}</span>
          <span v-if="spineBook.rating != null">★ {{ spineBook.rating.toFixed(1) }}</span>
        </div>
        <h3>{{ spineBook.title }}</h3>
        <div v-if="spineBook.author" class="spine-author">{{ spineBook.author }}</div>
        <p v-if="spineSummary">{{ spineSummary }}</p>
        <div v-else-if="spineBook.publisher" class="spine-publisher">{{ spineBook.publisher }}</div>
        <div v-if="spineBook.progress != null" class="spine-progress">
          <progress :value="spineBook.progress" max="1" aria-label="阅读进度" />
          <span>已读 {{ Math.round(spineBook.progress * 100) }}%</span>
        </div>
      </aside>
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

.manga-shelf-3d__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

// 信息卡不接管鼠标，书脊始终可以直接点击和拖动。
.spine-card {
  --card-accent: var(--brass, var(--stage-brass));
  position: absolute;
  z-index: 2;
  inset-inline-end: clamp(1rem, 2.2cqw, 2rem);
  inset-block-start: 50%;
  transform: translateY(-50%);
  pointer-events: none;
  inline-size: min(20rem, 31cqw);
  padding: clamp(1rem, 2cqw, 1.5rem);
  border: 1px solid var(--line, var(--stage-line));
  border-radius: 1rem;
  background: var(--glass-strong, var(--stage-glass));
  box-shadow: 0 12px 32px rgb(21 15 9 / 18%);
  backdrop-filter: blur(20px);
  color: var(--ink, var(--stage-ink));
  overflow-wrap: anywhere;
  font-size: 0.875rem;
  line-height: 1.65;

  h3,
  p,
  .spine-author,
  .spine-publisher {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 1;
    margin: 0;
  }

  h3 {
    margin-block: 0.45rem 0.25rem;
    font-size: clamp(1.05rem, 1.6cqw, 1.35rem);
    line-height: 1.35;
    -webkit-line-clamp: 2;
  }

  p,
  .spine-publisher {
    padding-block-start: 0.75rem;
    margin-block-start: 0.75rem;
    border-block-start: 1px solid var(--line, var(--stage-line));
    -webkit-line-clamp: 5;
  }
}

.spine-author,
.spine-publisher {
  color: var(--ink-muted, var(--stage-muted));
  font-size: 0.8125rem;
}

.spine-meta,
.spine-progress {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.625rem;
  color: var(--card-accent);
  font-size: 0.75rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.spine-progress {
  margin-block-start: 1rem;

  progress {
    min-inline-size: 0;
    flex: 1;
    block-size: 0.25rem;
    accent-color: var(--card-accent);
  }
}

// 鼠标靠近右侧时，把卡片移到层板下方，避开正在浏览的书脊。
@mixin compact-card {
  padding: 0.65rem 0.9rem;
  font-size: 0.8125rem;
  line-height: 1.45;

  h3 {
    font-size: 1rem;
    margin-block: 0.15rem;
    -webkit-line-clamp: 1;
  }

  p {
    -webkit-line-clamp: 2;
    padding-block-start: 0;
    margin-block-start: 0.25rem;
    border: 0;
  }

  .spine-progress,
  .spine-publisher {
    display: none;
  }
}

.spine-card.near-book {
  @include compact-card;
  inset-block: auto max(4.75rem, calc(env(safe-area-inset-bottom) + 4rem));
  transform: none;
  inline-size: min(28rem, 46cqw);
}

@container (width < 760px) or (height < 540px) {
  .spine-card,
  .spine-card.near-book {
    @include compact-card;
    inset-block: calc(max(0.75rem, env(safe-area-inset-top)) + 3.25rem) auto;
    inset-inline-end: 0.75rem;
    inline-size: min(23rem, 100cqw - 1.5rem);
    transform: none;
  }
}

.spine-info-enter-active,
.spine-info-leave-active {
  transition:
    opacity 0.16s ease,
    translate 0.16s ease;
}

.spine-info-enter-from,
.spine-info-leave-to {
  opacity: 0;
  translate: 0.75rem 0;
}

.is-fallback {
  touch-action: auto;
  background: var(--mp-muted);
}

.manga-shelf-3d__fallback {
  --board: #c6b298;
  --brass: #b89b72;
  --wall: #dad3c9;

  position: relative;
  block-size: 100%;
  container-type: size;
  background:
    radial-gradient(ellipse at 32% 10%, rgba(255, 250, 240, 0.34), transparent 58%),
    linear-gradient(
      180deg,
      rgba(26, 20, 14, 0.16),
      transparent 22%,
      transparent 52%,
      rgba(26, 20, 14, 0.2) 76%,
      transparent
    ),
    var(--wall);
}

.manga-shelf-3d--obsidian .manga-shelf-3d__fallback {
  --board: #5c4638;
  --brass: #856b4d;
  --wall: #332f2b;
  background:
    radial-gradient(ellipse at 50% 8%, rgba(255, 224, 178, 0.16), transparent 62%),
    linear-gradient(
      180deg,
      rgba(10, 8, 6, 0.42),
      transparent 24%,
      transparent 52%,
      rgba(10, 8, 6, 0.38) 76%,
      transparent
    ),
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
      rgba(255, 250, 240, 0.24) 0%,
      transparent 10%,
      rgba(20, 15, 12, 0.16) 44%,
      var(--brass) 45%,
      var(--brass) 49%,
      rgba(20, 14, 9, 0.28) 51%,
      rgba(24, 16, 9, 0.14) 100%
    ),
    var(--board);
  box-shadow: 0 18px 36px rgba(18, 13, 8, 0.3);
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
    -2px 0 0 rgba(28, 20, 14, 0.36),
    5px 9px 14px rgba(18, 13, 9, 0.28);
  transform: perspective(1000px) rotateY(15deg);
  transform-origin: bottom;
  transition:
    transform 0.24s cubic-bezier(0.2, 0.72, 0.24, 1),
    box-shadow 0.24s ease;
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
  box-shadow: 2px 2px 5px rgba(18, 13, 9, 0.2);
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
  box-shadow: 2px 4px 8px rgba(18, 13, 9, 0.28);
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
    -5px 0 0 rgba(28, 20, 14, 0.36),
    10px 18px 28px rgba(16, 11, 7, 0.38);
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
  font-size: 0.6875rem;
  font-weight: 700;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.28);
  pointer-events: none;
}

.fallback--spine .fallback-obi {
  writing-mode: vertical-rl;
  font-size: 0.6875rem;
}

@media (prefers-reduced-motion: reduce) {
  .spine-info-enter-active,
  .spine-info-leave-active,
  .fallback-book {
    transition: none;
  }
}
</style>
