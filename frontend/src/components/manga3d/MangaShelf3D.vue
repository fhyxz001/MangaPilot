<script setup lang="ts">
import * as THREE from 'three'
import {
  drawRealImageOnFrontCover,
  generateBackCoverCanvas,
  generateFrontCoverCanvas,
  generateSpineCanvas,
} from './coverArt'
import {
  createBackWallTextures,
  createContactAoTexture,
  createCoverSurfaceTextures,
  createEdgeFadeShader,
  createHeadbandTexture,
  createPageBlockTextures,
  createWoodShelfTextures,
  type WoodTextureSet,
} from './shelfTextures'
import type { ShelfBookData, ShelfLayoutMode, StageMood, WavePreset } from './types'

const props = withDefaults(
  defineProps<{
    books: ShelfBookData[]
    layoutMode?: ShelfLayoutMode
    stageMood?: StageMood
    wavePreset?: WavePreset
    paused?: boolean
  }>(),
  {
    layoutMode: 'gallery',
    stageMood: 'alabaster',
    wavePreset: 'dramatic',
    paused: false,
  },
)

const emit = defineEmits<{
  (e: 'hover-change', book: ShelfBookData | null, index: number | null): void
  (e: 'select', book: ShelfBookData, index: number): void
  (e: 'accent-change', accent: string): void
}>()

// 物理尺寸常量（以书架上表面 Y = 0 为基准）
const SHELF_TOP_Y = 0
const SHELF_THICK = 0.28
const SHELF_DEPTH = 3.2
const SHELF_FRONT_Z = 1.62
const SHELF_BACK_Z = -1.58
const UPPER_VALANCE_Y = 3.92
const WALL_Z = SHELF_BACK_Z
const ARC_RADIUS = 17.5
const ARC_CENTER_Z = ARC_RADIUS - 0.15

const COVER_T = 0.024
const OVERHANG = 0.036

const WAVE_MULTIPLIERS: Record<WavePreset, number> = {
  gentle: 0.72,
  dramatic: 1.0,
  surge: 1.28,
}

const containerRef = ref<HTMLElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)
const webglSupported = ref(true)
const fallbackHovered = ref<number | null>(null)
const activeAccent = ref<string>(props.books[0]?.accent || '#f59e0b')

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
  accentColor: THREE.Color
  frontCanvas: HTMLCanvasElement
  frontTex: THREE.CanvasTexture
  spineTex: THREE.CanvasTexture
  backTex: THREE.CanvasTexture
  frontFaceMat: THREE.MeshPhysicalMaterial
  backFaceMat: THREE.MeshStandardMaterial
  spineMat: THREE.MeshPhysicalMaterial
  edgeMat: THREE.MeshStandardMaterial
  // Shared per-template geometries
  frontBoardGeom: THREE.BoxGeometry
  backBoardGeom: THREE.BoxGeometry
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
  s: number
  vs: number
}

interface BookInstance {
  slotIndex: number
  template: BookTemplate
  trackBase: number
  group: THREE.Group
  aoMesh: THREE.Mesh
  aoMat: THREE.MeshBasicMaterial
  hitMesh: THREE.Mesh
  lastWrapped: number | null
  spring: SpringState
}

// Non-reactive Three.js state
let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let envRT: THREE.WebGLRenderTarget | null = null
let shelfGroup: THREE.Group | null = null
let hitGroup: THREE.Group | null = null
let architectureGroup: THREE.Group | null = null

let straightArchGroup: THREE.Group | null = null
let curvedArchGroup: THREE.Group | null = null
let woodTexSet: WoodTextureSet | null = null
let wallTexSet: WoodTextureSet | null = null
let curvedWoodTextures: THREE.Texture[] = []
let coverSurfaceTex: ReturnType<typeof createCoverSurfaceTextures> | null = null
let pageTopTexSet: ReturnType<typeof createPageBlockTextures> | null = null
let pageSideTexSet: ReturnType<typeof createPageBlockTextures> | null = null
let headbandTex: THREE.CanvasTexture | null = null
let contactAoTex: THREE.CanvasTexture | null = null
let edgeFadeMat: THREE.ShaderMaterial | null = null

let shelfWoodMat: THREE.MeshStandardMaterial | null = null
let shelfTrimMat: THREE.MeshStandardMaterial | null = null
let backWallMat: THREE.MeshStandardMaterial | null = null
let underShadowMat: THREE.MeshBasicMaterial | null = null
let shelfPageTopMat: THREE.MeshStandardMaterial | null = null
let shelfPageSideMat: THREE.MeshStandardMaterial | null = null
let headbandMat: THREE.MeshStandardMaterial | null = null
let hitMat: THREE.MeshBasicMaterial | null = null
let edgeFadeMesh: THREE.Mesh | null = null

let ambientHemi: THREE.HemisphereLight | null = null
let keyDirLight: THREE.DirectionalLight | null = null
let rimDirLight: THREE.DirectionalLight | null = null
let hoverSpotLight: THREE.PointLight | null = null

let templates: BookTemplate[] = []
let instances: BookInstance[] = []
let archGeometries: THREE.BufferGeometry[] = []
let archMaterials: THREE.Material[] = []
let sharedBookGeometries: THREE.BufferGeometry[] = []

let ringTotalLen = 32
let shelfPlankWidth = 48
let wallPanelWidth = 56
let woodRepeatX = 8
let wallRepeatX = 9

let resizeObserver: ResizeObserver | null = null
let rafId: number | null = null
let lastFrameTime = 0
let elapsed = 0
let entranceStartedAt = 0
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
let targetHoverLightX = 0
let currentHoverLightX = 0
let currentHoverLightIntensity = 0

const prefersReducedMotion =
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function getRestingRotY(mode: ShelfLayoutMode): number {
  if (mode === 'spine') return Math.PI / 2
  if (mode === 'arc') return 0.44
  return 0.5
}

function getCameraConfig(mode: ShelfLayoutMode) {
  if (mode === 'spine') {
    return { y: 1.48, z: 10.6, lookY: 1.18, fov: 33 }
  }
  if (mode === 'arc') {
    return { y: 1.72, z: 12.2, lookY: 1.16, fov: 36 }
  }
  return { y: 1.66, z: 11.4, lookY: 1.15, fov: 34 }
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

function computeVisibleWorldSpan(): number {
  if (!camera || !containerRef.value) return 18
  const cfg = getCameraConfig(props.layoutMode)
  const w = Math.max(containerRef.value.clientWidth, 1)
  const h = Math.max(containerRef.value.clientHeight, 1)
  const aspect = Math.max(w / h, 0.75)
  const fovRad = (cfg.fov * Math.PI) / 180
  return 2 * cfg.z * Math.tan(fovRad / 2) * aspect
}

function getSlotPlacement(wrappedX: number, tpl: BookTemplate, mode: ShelfLayoutMode) {
  if (mode === 'arc') {
    // Wrap along sweeping concave gallery shelf facing the viewer
    const angle = wrappedX / ARC_RADIUS
    const x = Math.sin(angle) * ARC_RADIUS
    const z = ARC_CENTER_Z - Math.cos(angle) * ARC_RADIUS
    const rotY = getRestingRotY('arc') - angle * 0.92
    return {
      x,
      y: SHELF_TOP_Y,
      z: z + tpl.zJitter * 0.7,
      rotY,
      rotZ: tpl.leanZ,
    }
  }
  return {
    x: wrappedX,
    y: SHELF_TOP_Y,
    z: tpl.zJitter - 0.14,
    rotY: getRestingRotY(mode),
    rotZ: tpl.leanZ,
  }
}

function buildStudioEnvironment(webgl: THREE.WebGLRenderer): THREE.WebGLRenderTarget {
  const pmrem = new THREE.PMREMGenerator(webgl)
  const envScene = new THREE.Scene()
  const isLight = props.stageMood === 'alabaster'
  envScene.background = new THREE.Color(isLight ? '#e8e2d7' : '#181412')

  const makePanel = (
    w: number,
    h: number,
    color: string,
    intensity: number,
    pos: [number, number, number],
    rot: [number, number, number],
  ) => {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(color).multiplyScalar(intensity),
      side: THREE.DoubleSide,
    })
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), mat)
    mesh.position.set(...pos)
    mesh.rotation.set(...rot)
    envScene.add(mesh)
  }

  // Overhead warm museum gallery track softbox
  makePanel(22, 3.2, '#fff6e8', isLight ? 1.8 : 2.3, [0, 7.5, 4.5], [Math.PI / 2.4, 0, 0])
  // Subtle cool skylight side fill
  makePanel(8, 12, '#dce8f8', isLight ? 1.05 : 1.15, [-10, 2.5, 4], [0, Math.PI / 2.6, 0])
  // Warm golden right kicker
  makePanel(8, 12, '#ffe8c2', isLight ? 0.95 : 1.25, [10, 2.5, 4], [0, -Math.PI / 2.6, 0])
  // Gentle front matte card bounce
  makePanel(18, 2.8, isLight ? '#f4efe6' : '#3a322c', isLight ? 0.75 : 0.65, [0, -1, 10], [0, Math.PI, 0])

  const rt = pmrem.fromScene(envScene, 0.04)
  envScene.traverse(obj => {
    if (obj instanceof THREE.Mesh) {
      obj.geometry.dispose()
      if (obj.material instanceof THREE.Material) obj.material.dispose()
    }
  })
  pmrem.dispose()
  return rt
}

function disposeArchitecture() {
  if (straightArchGroup) {
    architectureGroup?.remove(straightArchGroup)
    straightArchGroup = null
  }
  if (curvedArchGroup) {
    architectureGroup?.remove(curvedArchGroup)
    curvedArchGroup = null
  }
  if (edgeFadeMesh) {
    scene?.remove(edgeFadeMesh)
    edgeFadeMesh = null
  }
  for (const g of archGeometries) g.dispose()
  archGeometries = []
  for (const m of archMaterials) m.dispose()
  archMaterials = []
  woodTexSet?.dispose()
  woodTexSet = null
  wallTexSet?.dispose()
  wallTexSet = null
  for (const t of curvedWoodTextures) t.dispose()
  curvedWoodTextures = []
  edgeFadeMat?.dispose()
  edgeFadeMat = null
  shelfWoodMat = null
  shelfTrimMat = null
  backWallMat = null
  underShadowMat = null
}

function buildArchitecture() {
  if (!scene || !architectureGroup || !renderer) return
  disposeArchitecture()

  const isLight = props.stageMood === 'alabaster'
  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)

  woodTexSet = createWoodShelfTextures(props.stageMood, maxAniso)
  wallTexSet = createBackWallTextures(props.stageMood, maxAniso)

  woodRepeatX = 9
  wallRepeatX = 10
  shelfPlankWidth = 54
  wallPanelWidth = 60

  woodTexSet.map.repeat.set(woodRepeatX, 1)
  woodTexSet.bumpMap.repeat.set(woodRepeatX, 1)
  woodTexSet.roughnessMap.repeat.set(woodRepeatX, 1)

  wallTexSet.map.repeat.set(wallRepeatX, 1)
  wallTexSet.bumpMap.repeat.set(wallRepeatX, 1)
  wallTexSet.roughnessMap.repeat.set(wallRepeatX, 1)

  shelfWoodMat = new THREE.MeshStandardMaterial({
    map: woodTexSet.map,
    bumpMap: woodTexSet.bumpMap,
    bumpScale: isLight ? 0.012 : 0.018,
    roughnessMap: woodTexSet.roughnessMap,
    roughness: 1.0,
    metalness: 0.02,
    envMapIntensity: isLight ? 0.65 : 0.95,
  })
  shelfTrimMat = new THREE.MeshStandardMaterial({
    color: isLight ? '#c8a96e' : '#b89152',
    metalness: 0.86,
    roughness: 0.28,
    envMapIntensity: 1.15,
  })
  backWallMat = new THREE.MeshStandardMaterial({
    map: wallTexSet.map,
    bumpMap: wallTexSet.bumpMap,
    bumpScale: isLight ? 0.022 : 0.032,
    roughnessMap: wallTexSet.roughnessMap,
    roughness: 1.0,
    metalness: 0.0,
    envMapIntensity: isLight ? 0.38 : 0.45,
  })
  const underWallWashMat = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(isLight ? '#8a7459' : '#020203') },
      uStrength: { value: isLight ? 0.24 : 0.65 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      uniform float uStrength;
      varying vec2 vUv;
      void main() {
        float fade = pow(vUv.y, 1.85);
        gl_FragColor = vec4(uColor, fade * uStrength);
      }
    `,
    transparent: true,
    depthWrite: false,
  })
  const coveWashMat = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(isLight ? '#fff6e2' : '#ffdca8') },
      uStrength: { value: isLight ? 0.085 : 0.28 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      uniform float uStrength;
      varying vec2 vUv;
      void main() {
        float wash = pow(vUv.y, 2.6);
        gl_FragColor = vec4(uColor, wash * uStrength);
      }
    `,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  })
  const curvedWoodMap = woodTexSet.map.clone()
  curvedWoodMap.repeat.set(1, 1)
  curvedWoodMap.needsUpdate = true
  const curvedWoodBump = woodTexSet.bumpMap.clone()
  curvedWoodBump.repeat.set(1, 1)
  curvedWoodBump.needsUpdate = true
  const curvedWoodRough = woodTexSet.roughnessMap.clone()
  curvedWoodRough.repeat.set(1, 1)
  curvedWoodRough.needsUpdate = true
  curvedWoodTextures.push(curvedWoodMap, curvedWoodBump, curvedWoodRough)
  const curvedShelfWoodMat = new THREE.MeshStandardMaterial({
    map: curvedWoodMap,
    bumpMap: curvedWoodBump,
    bumpScale: isLight ? 0.01 : 0.015,
    roughnessMap: curvedWoodRough,
    roughness: 1.0,
    metalness: 0.02,
    envMapIntensity: isLight ? 0.65 : 0.95,
  })
  archMaterials.push(
    shelfWoodMat,
    shelfTrimMat,
    backWallMat,
    underWallWashMat,
    coveWashMat,
    curvedShelfWoodMat,
  )

  // === STRAIGHT ENDLESS BOOKSHELF BAY (gallery & spine modes) ===
  straightArchGroup = new THREE.Group()

  // Main solid wood shelf plank
  const plankGeom = new THREE.BoxGeometry(shelfPlankWidth, SHELF_THICK, SHELF_DEPTH)
  const plankMesh = new THREE.Mesh(plankGeom, shelfWoodMat)
  plankMesh.position.set(0, SHELF_TOP_Y - SHELF_THICK / 2, (SHELF_FRONT_Z + SHELF_BACK_Z) / 2)
  plankMesh.receiveShadow = true
  plankMesh.castShadow = true
  straightArchGroup.add(plankMesh)

  // Thin chamfered top nose edge strip (catches overhead gallery key highlight)
  const trimGeom = new THREE.BoxGeometry(shelfPlankWidth, 0.036, 0.032)
  const trimMesh = new THREE.Mesh(trimGeom, shelfTrimMat)
  trimMesh.position.set(0, SHELF_TOP_Y - 0.075, SHELF_FRONT_Z + 0.012)
  straightArchGroup.add(trimMesh)

  // Subtle top-lip highlight line right under front brass trim
  const subLipGeom = new THREE.BoxGeometry(shelfPlankWidth, 0.02, 0.018)
  const subLipMesh = new THREE.Mesh(subLipGeom, shelfWoodMat)
  subLipMesh.position.set(0, SHELF_TOP_Y - SHELF_THICK + 0.025, SHELF_FRONT_Z + 0.008)
  straightArchGroup.add(subLipMesh)

  // Fluted architectural gallery back wall extending seamlessly top-to-bottom (no blank cutoff)
  const wallGeom = new THREE.PlaneGeometry(wallPanelWidth, 24)
  const wallMesh = new THREE.Mesh(wallGeom, backWallMat)
  wallMesh.position.set(0, 1.5, WALL_Z)
  wallMesh.receiveShadow = true
  straightArchGroup.add(wallMesh)

  // Soft architectural contact shadow gradient spilling down under the cantilevered shelf
  const shadowStripGeom = new THREE.PlaneGeometry(shelfPlankWidth, 1.6)
  const shadowStrip = new THREE.Mesh(shadowStripGeom, underWallWashMat)
  shadowStrip.position.set(0, SHELF_TOP_Y - SHELF_THICK - 0.8, WALL_Z + 0.015)
  straightArchGroup.add(shadowStrip)

  // Soft warm wall-wash gradient under upper canopy shelf (replaces harsh 1px white line)
  const coveWashGeom = new THREE.PlaneGeometry(shelfPlankWidth, 2.55)
  const coveWashMesh = new THREE.Mesh(coveWashGeom, coveWashMat)
  coveWashMesh.position.set(0, UPPER_VALANCE_Y - 1.42, WALL_Z + 0.018)
  straightArchGroup.add(coveWashMesh)

  // Upper gallery canopy/valance shelf
  const canopyGeom = new THREE.BoxGeometry(shelfPlankWidth, 0.28, 2.15)
  const canopyMesh = new THREE.Mesh(canopyGeom, shelfWoodMat)
  canopyMesh.position.set(0, UPPER_VALANCE_Y, WALL_Z + 1.075)
  canopyMesh.castShadow = true
  canopyMesh.receiveShadow = true
  straightArchGroup.add(canopyMesh)

  const canopyTrimGeom = new THREE.BoxGeometry(shelfPlankWidth, 0.028, 0.025)
  const canopyTrim = new THREE.Mesh(canopyTrimGeom, shelfTrimMat)
  canopyTrim.position.set(0, UPPER_VALANCE_Y - 0.11, WALL_Z + 2.155)
  straightArchGroup.add(canopyTrim)

  // Soft lower shelf far below so the bottom feels calm and grounded
  const lowerShelfGeom = new THREE.BoxGeometry(shelfPlankWidth, 0.26, SHELF_DEPTH * 0.96)
  const lowerShelf = new THREE.Mesh(lowerShelfGeom, shelfWoodMat)
  lowerShelf.position.set(0, SHELF_TOP_Y - 2.95, (SHELF_FRONT_Z + SHELF_BACK_Z) / 2 - 0.08)
  lowerShelf.receiveShadow = true
  straightArchGroup.add(lowerShelf)

  archGeometries.push(
    plankGeom,
    trimGeom,
    subLipGeom,
    wallGeom,
    shadowStripGeom,
    coveWashGeom,
    lowerShelfGeom,
    canopyGeom,
    canopyTrimGeom,
  )
  architectureGroup.add(straightArchGroup)

  // === CURVED SWEEPING GALLERY BAY (arc mode) ===
  curvedArchGroup = new THREE.Group()
  const arcThetaLen = 1.95
  const arcThetaStart = Math.PI - arcThetaLen / 2

  // Curved shelf slab (annular cylinder ring)
  const buildArcSlab = (innerR: number, outerR: number, height: number, yCenter: number) => {
    const segs = 64
    const shape = new THREE.Shape()
    const a0 = -arcThetaLen / 2
    const a1 = arcThetaLen / 2
    shape.absarc(0, 0, outerR, a0, a1, false)
    shape.absarc(0, 0, innerR, a1, a0, true)
    shape.closePath()
    const geom = new THREE.ExtrudeGeometry(shape, {
      depth: height,
      bevelEnabled: false,
      curveSegments: segs,
    })
    // Map wood grain UVs in polar arc coordinates so grain runs smoothly along the curve
    const pos = geom.attributes.position
    const uv = geom.attributes.uv
    const midR = (innerR + outerR) / 2
    const radialSpan = Math.max(outerR - innerR, 0.1)
    for (let i = 0; i < pos.count; i += 1) {
      const px = pos.getX(i)
      const py = pos.getY(i)
      const pz = pos.getZ(i)
      const theta = Math.atan2(py, px)
      const r = Math.hypot(px, py)
      const u = (theta * midR) / 5.5
      // Side rim uses vertical thickness; flat top/bottom uses radial depth
      const isEdge = Math.abs(r - innerR) < 0.02 || Math.abs(r - outerR) < 0.02
      const v = isEdge ? pz / Math.max(height, 0.05) : (r - innerR) / radialSpan
      uv.setXY(i, u, v)
    }
    uv.needsUpdate = true
    geom.rotateX(Math.PI / 2)
    geom.rotateY(Math.PI / 2)
    geom.translate(0, yCenter + height / 2, ARC_CENTER_Z)
    return geom
  }

  // Curved wood shelf plank UV scaling so wood grain stays crisp instead of stretched
  const curvedShelfGeom = buildArcSlab(ARC_RADIUS - 1.55, ARC_RADIUS + 1.55, SHELF_THICK, SHELF_TOP_Y - SHELF_THICK / 2)
  const curvedShelfMesh = new THREE.Mesh(curvedShelfGeom, curvedShelfWoodMat)
  curvedShelfMesh.receiveShadow = true
  curvedShelfMesh.castShadow = true
  curvedArchGroup.add(curvedShelfMesh)

  // Curved brass front rim arc
  const curvedTrimGeom = buildArcSlab(ARC_RADIUS - 1.58, ARC_RADIUS - 1.53, 0.036, SHELF_TOP_Y - 0.075)
  const curvedTrimMesh = new THREE.Mesh(curvedTrimGeom, shelfTrimMat)
  curvedArchGroup.add(curvedTrimMesh)

  // Curved fluted back wall behind books
  const curvedWallGeom = new THREE.CylinderGeometry(
    ARC_RADIUS + 1.55,
    ARC_RADIUS + 1.55,
    18,
    72,
    1,
    true,
    arcThetaStart,
    arcThetaLen,
  )
  curvedWallGeom.scale(-1, 1, 1) // face inward toward camera
  curvedWallGeom.translate(0, 2.2, ARC_CENTER_Z)
  const curvedWallMesh = new THREE.Mesh(curvedWallGeom, backWallMat)
  curvedWallMesh.receiveShadow = true
  curvedArchGroup.add(curvedWallMesh)

  // Curved upper gallery canopy
  const curvedCanopyGeom = buildArcSlab(ARC_RADIUS - 0.65, ARC_RADIUS + 1.55, 0.28, UPPER_VALANCE_Y)
  const curvedCanopyMesh = new THREE.Mesh(curvedCanopyGeom, curvedShelfWoodMat)
  curvedCanopyMesh.castShadow = true
  curvedArchGroup.add(curvedCanopyMesh)

  archGeometries.push(curvedShelfGeom, curvedTrimGeom, curvedWallGeom, curvedCanopyGeom)
  architectureGroup.add(curvedArchGroup)

  const isArc = props.layoutMode === 'arc'
  straightArchGroup.visible = !isArc
  curvedArchGroup.visible = isArc

  // Atmospheric edge fade overlay in screen-relative world plane for truly endless feel
  edgeFadeMat = createEdgeFadeShader(props.stageMood)
  const fadeGeom = new THREE.PlaneGeometry(34, 18)
  edgeFadeMesh = new THREE.Mesh(fadeGeom, edgeFadeMat)
  edgeFadeMesh.position.set(0, 1.5, 4.6)
  edgeFadeMesh.renderOrder = 25
  scene.add(edgeFadeMesh)
  archGeometries.push(fadeGeom)
}

function applyLightingMood() {
  if (!scene) return
  const isLight = props.stageMood === 'alabaster'
  const bgHex = isLight ? '#eae4d9' : '#0c0b0e'
  scene.background = new THREE.Color(bgHex)
  scene.fog = new THREE.Fog(bgHex, 15.5, 30.5)

  if (renderer) {
    renderer.toneMappingExposure = isLight ? 1.04 : 1.16
  }
  if (ambientHemi) {
    ambientHemi.color.set(isLight ? '#fffcf5' : '#cbd5e1')
    ambientHemi.groundColor.set(isLight ? '#c2a684' : '#4a3020')
    ambientHemi.intensity = isLight ? 0.92 : 0.62
  }
  if (keyDirLight) {
    keyDirLight.color.set(isLight ? '#fff5e6' : '#ffe8c8')
    keyDirLight.intensity = isLight ? 2.15 : 2.85
  }
  if (rimDirLight) {
    rimDirLight.color.set(isLight ? '#f1f5f9' : '#fde6c4')
    rimDirLight.intensity = isLight ? 0.65 : 1.25
  }
}

function disposeTemplatesAndInstances() {
  for (const inst of instances) {
    shelfGroup?.remove(inst.group)
    shelfGroup?.remove(inst.aoMesh)
    hitGroup?.remove(inst.hitMesh)
    inst.aoMat.dispose()
  }
  instances = []

  for (const tpl of templates) {
    tpl.frontTex.dispose()
    tpl.spineTex.dispose()
    tpl.backTex.dispose()
    tpl.frontFaceMat.dispose()
    tpl.backFaceMat.dispose()
    tpl.spineMat.dispose()
    tpl.edgeMat.dispose()
    tpl.frontBoardGeom.dispose()
    tpl.backBoardGeom.dispose()
    tpl.spineGeom.dispose()
    tpl.pageGeom.dispose()
    tpl.headbandGeom.dispose()
    tpl.hitGeom.dispose()
    tpl.aoGeom.dispose()
  }
  templates = []
  for (const g of sharedBookGeometries) g.dispose()
  sharedBookGeometries = []
}

function buildTemplates() {
  if (!renderer) return
  disposeTemplatesAndInstances()

  const books = props.books
  if (!books.length) return

  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)

  if (!coverSurfaceTex) {
    coverSurfaceTex = createCoverSurfaceTextures()
  }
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

  templates = books.map((book, bookIndex) => {
    const seed = hashString(book.id)
    // Natural physical variation across manga volumes on a real shelf
    const w = 1.56 + unitRand(seed + 11) * 0.08
    const h = 2.26 + unitRand(seed + 23) * 0.16
    const d = 0.24 + unitRand(seed + 37) * 0.095
    const zJitter = (unitRand(seed + 53) - 0.5) * 0.06
    const leanZ = (unitRand(seed + 71) - 0.5) * 0.016

    const frontCanvas = generateFrontCoverCanvas(book)
    const spineCanvas = generateSpineCanvas(book)
    const backCanvas = generateBackCoverCanvas(book)

    const frontTex = new THREE.CanvasTexture(frontCanvas)
    frontTex.colorSpace = THREE.SRGBColorSpace
    frontTex.anisotropy = maxAniso

    const spineTex = new THREE.CanvasTexture(spineCanvas)
    spineTex.colorSpace = THREE.SRGBColorSpace
    spineTex.anisotropy = maxAniso

    const backTex = new THREE.CanvasTexture(backCanvas)
    backTex.colorSpace = THREE.SRGBColorSpace
    backTex.anisotropy = maxAniso

    const accentColor = new THREE.Color(book.accent)
    const edgeColor = new THREE.Color(book.bgPrimary).lerp(new THREE.Color('#27272a'), 0.22)
    const edgeMat = new THREE.MeshStandardMaterial({
      color: edgeColor,
      roughness: 0.54,
      metalness: 0.06,
    })

    const frontFaceMat = new THREE.MeshPhysicalMaterial({
      map: frontTex,
      bumpMap: coverSurfaceTex!.bumpMap,
      bumpScale: 0.0085,
      roughnessMap: coverSurfaceTex!.roughnessMap,
      roughness: 1.0,
      metalness: 0.03,
      clearcoat: 0.42,
      clearcoatRoughness: 0.26,
      envMapIntensity: 0.85,
    })

    const backFaceMat = new THREE.MeshStandardMaterial({
      map: backTex,
      bumpMap: coverSurfaceTex!.bumpMap,
      bumpScale: 0.007,
      roughness: 0.62,
      metalness: 0.02,
      envMapIntensity: 0.55,
    })

    const spineMat = new THREE.MeshPhysicalMaterial({
      map: spineTex,
      bumpMap: coverSurfaceTex!.bumpMap,
      bumpScale: 0.0075,
      roughness: 0.36,
      metalness: 0.05,
      clearcoat: 0.65,
      clearcoatRoughness: 0.22,
      envMapIntensity: 0.92,
    })

    // Solid hardcover boards with rounded wrapped spine geometry
    const frontBoardGeom = new THREE.BoxGeometry(w, h, COVER_T)
    const backBoardGeom = new THREE.BoxGeometry(w, h, COVER_T)
    const spineRadius = d / 2
    // thetaStart=PI, thetaLength=PI wraps around -X from back (-Z) to front (+Z)
    const spineGeom = new THREE.CylinderGeometry(
      spineRadius,
      spineRadius,
      h,
      14,
      1,
      false,
      Math.PI,
      Math.PI,
    )
    const pageGeom = new THREE.BoxGeometry(w - OVERHANG, h - OVERHANG * 2, d - COVER_T * 2)
    const headbandGeom = new THREE.BoxGeometry(0.052, 0.026, d - COVER_T * 2 - 0.012)
    // Resting oriented hitbox for flicker-free raycasting
    const hitGeom = new THREE.BoxGeometry(w + spineRadius * 0.65, h + 0.24, d + 0.04)
    const aoGeom = new THREE.PlaneGeometry(w * 1.24, d * 2.25)

    const tpl: BookTemplate = {
      book,
      bookIndex,
      w,
      h,
      d,
      zJitter,
      leanZ,
      accentColor,
      frontCanvas,
      frontTex,
      spineTex,
      backTex,
      frontFaceMat,
      backFaceMat,
      spineMat,
      edgeMat,
      frontBoardGeom,
      backBoardGeom,
      spineGeom,
      pageGeom,
      headbandGeom,
      hitGeom,
      aoGeom,
    }

    // Async real cover art updates the shared texture across EVERY wrapped copy at once
    if (book.coverUrl) {
      const img = new Image()
      img.crossOrigin = 'anonymous'
      img.onload = () => {
        if (disposed) return
        const extracted = drawRealImageOnFrontCover(frontCanvas, img, book)
        frontTex.needsUpdate = true
        if (extracted) {
          tpl.accentColor.set(extracted)
          if (hoveredSlot !== null && instances[hoveredSlot]?.template === tpl) {
            activeAccent.value = extracted
            emit('accent-change', extracted)
          }
        }
      }
      img.src = book.coverUrl
    }

    return tpl
  })
}

function buildEndlessRing() {
  if (!shelfGroup || !hitGroup || !templates.length) return

  // Dispose only instance-level meshes (keep shared textures & template geometries)
  for (const inst of instances) {
    shelfGroup.remove(inst.group)
    shelfGroup.remove(inst.aoMesh)
    hitGroup.remove(inst.hitMesh)
    inst.aoMat.dispose()
  }
  instances = []

  const mode = props.layoutMode
  const rotY = getRestingRotY(mode)
  const sinRot = Math.sin(rotY)
  const tplCount = templates.length

  // Exact thickness-aware slot advances so thick & slim volumes pack tightly without interpenetration
  const advances: number[] = []
  let periodLen = 0
  for (let i = 0; i < tplCount; i += 1) {
    const curr = templates[i]
    const next = templates[(i + 1) % tplCount]
    const baseThickSum = (curr.d + next.d) / 2
    let adv: number
    if (mode === 'spine') {
      adv = baseThickSum + 0.016
    } else if (mode === 'arc') {
      adv = (baseThickSum + 0.065) / Math.max(sinRot, 0.35)
    } else {
      // gallery: tightly fanned overlapping covers with whisper-tight hairline gap
      adv = (baseThickSum + 0.022) / Math.max(sinRot, 0.35)
    }
    advances.push(adv)
    periodLen += adv
  }

  // Span generously beyond BOTH viewport edges so the row truly never ends
  const visibleW = computeVisibleWorldSpan()
  const targetSpan = Math.max(mode === 'spine' ? 28 : 34, visibleW * 1.9)
  const maxAllowed = mode === 'spine' ? 104 : 76
  let repeats = Math.max(2, Math.ceil(targetSpan / Math.max(periodLen, 0.1)))
  while (repeats * tplCount > maxAllowed && repeats > 2) {
    repeats -= 1
  }

  const totalSlots = repeats * tplCount
  ringTotalLen = repeats * periodLen

  // Precompute cumulative track position centered on shelf
  const pageMats = [
    shelfPageSideMat!,
    shelfPageSideMat!,
    shelfPageTopMat!,
    shelfPageTopMat!,
    shelfPageSideMat!,
    shelfPageSideMat!,
  ]
  const isLight = props.stageMood === 'alabaster'

  let cursor = 0
  for (let slot = 0; slot < totalSlots; slot += 1) {
    const tplIdx = slot % tplCount
    const tpl = templates[tplIdx]
    const trackBase = cursor
    cursor += advances[tplIdx]

    const group = new THREE.Group()

    // Front cover board
    const frontMesh = new THREE.Mesh(tpl.frontBoardGeom, [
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
    const backMesh = new THREE.Mesh(tpl.backBoardGeom, [
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.edgeMat,
      tpl.backFaceMat,
    ])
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
    pageMesh.position.set(OVERHANG / 2, tpl.h / 2, 0)
    pageMesh.receiveShadow = true
    group.add(pageMesh)

    // Headband & tailband woven cloth strips tucked behind spine top/bottom
    const headMesh = new THREE.Mesh(tpl.headbandGeom, headbandMat!)
    headMesh.position.set(-tpl.w / 2 + 0.022, tpl.h - OVERHANG + 0.008, 0)
    group.add(headMesh)

    const tailMesh = new THREE.Mesh(tpl.headbandGeom, headbandMat!)
    tailMesh.position.set(-tpl.w / 2 + 0.022, OVERHANG - 0.008, 0)
    group.add(tailMesh)

    // Contact AO strip resting on shelf wood surface directly beneath this volume
    const aoMat = new THREE.MeshBasicMaterial({
      map: contactAoTex!,
      transparent: true,
      opacity: isLight ? 0.56 : 0.78,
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

    const wrapped = wrapSigned(trackBase + scrollDist, ringTotalLen)
    const place = getSlotPlacement(wrapped, tpl, mode)
    const entryDrop = prefersReducedMotion ? 0 : -0.45

    group.position.set(place.x, place.y + entryDrop, place.z)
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
        y: place.y + entryDrop,
        vy: 0,
        z: place.z,
        vz: 0,
        rx: 0,
        vrx: 0,
        ry: place.rotY,
        vry: 0,
        rz: place.rotZ,
        vrz: 0,
        s: 1,
        vs: 0,
      },
    })
  }

  activeSlotForKb = Math.floor(totalSlots / 2)
  entranceStartedAt = elapsed

  const centerInst = instances[activeSlotForKb]
  if (centerInst) {
    activeAccent.value = `#${centerInst.template.accentColor.getHexString()}`
    emit('accent-change', activeAccent.value)
  }
}

function updateCameraFraming() {
  const container = containerRef.value
  if (!container || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  const cfg = getCameraConfig(props.layoutMode)
  camera.fov = cfg.fov
  camera.aspect = w / h
  camera.position.set(0, cfg.y, cfg.z)
  camera.lookAt(0, cfg.lookY, 0)
  camera.updateProjectionMatrix()
  if (edgeFadeMesh) {
    const visibleH = 2 * (cfg.z - 4.6) * Math.tan((cfg.fov * Math.PI) / 360)
    const visibleW = visibleH * camera.aspect
    edgeFadeMesh.scale.set(Math.max(1, (visibleW * 1.06) / 34), Math.max(1, (visibleH * 1.25) / 18), 1)
    edgeFadeMesh.position.y = cfg.lookY + 0.1
  }
}

function resizeRenderer() {
  const container = containerRef.value
  if (!container || !renderer || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  renderer.setPixelRatio(dpr)
  renderer.setSize(w, h, false)
  updateCameraFraming()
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
  if (slot !== null && instances[slot]) {
    const inst = instances[slot]
    activeSlotForKb = slot
    const hex = `#${inst.template.accentColor.getHexString()}`
    activeAccent.value = hex
    targetHoverLightX = inst.spring.x
    emit('accent-change', hex)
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
  if (disposed) return
  rafId = requestAnimationFrame(renderLoop)
  if (props.paused || isTabHidden || !renderer || !scene || !camera) {
    lastFrameTime = now
    return
  }

  const rawDt = lastFrameTime ? (now - lastFrameTime) / 1000 : 0.016
  lastFrameTime = now
  const dt = Math.min(Math.max(rawDt, 0.001), 0.05)
  elapsed += dt

  // Inertial glide for endless left-mouse drag & wheel scrolling
  if (!isDragging) {
    scrollDist += scrollVelocity * dt
    scrollVelocity *= Math.exp(-3.8 * dt)
    if (Math.abs(scrollVelocity) < 0.004) scrollVelocity = 0
  }

  // Seamlessly sync wood shelf plank & fluted wall slats with endless track scrolling
  if (woodTexSet && props.layoutMode !== 'arc') {
    const woodTileW = shelfPlankWidth / woodRepeatX
    woodTexSet.map.offset.x = -scrollDist / woodTileW
    woodTexSet.bumpMap.offset.x = -scrollDist / woodTileW
    woodTexSet.roughnessMap.offset.x = -scrollDist / woodTileW
  }
  if (wallTexSet && props.layoutMode !== 'arc') {
    const wallTileW = wallPanelWidth / wallRepeatX
    wallTexSet.map.offset.x = -scrollDist / wallTileW
    wallTexSet.bumpMap.offset.x = -scrollDist / wallTileW
    wallTexSet.roughnessMap.offset.x = -scrollDist / wallTileW
  }

  const mode = props.layoutMode
  const count = instances.length
  const waveAmp = WAVE_MULTIPLIERS[props.wavePreset]
  const isLight = props.stageMood === 'alabaster'
  const activeIdx = hoveredSlot

  // Update exact wrapped hitboxes first so raycast matches live scroll positions
  for (let i = 0; i < count; i += 1) {
    const inst = instances[i]
    const wrapped = wrapSigned(inst.trackBase + scrollDist, ringTotalLen)
    const place = getSlotPlacement(wrapped, inst.template, mode)
    inst.hitMesh.position.set(place.x - inst.template.w * 0.04, place.y + inst.template.h / 2, place.z)
    inst.hitMesh.rotation.set(0, place.rotY, place.rotZ)
  }

  if (pointerInStage && !isDragging && Math.abs(scrollVelocity) < 4.5) {
    updateRaycast()
  }

  const activeWrapped =
    activeIdx !== null && instances[activeIdx]
      ? wrapSigned(instances[activeIdx].trackBase + scrollDist, ringTotalLen)
      : null

  for (let i = 0; i < count; i += 1) {
    const inst = instances[i]
    const tpl = inst.template
    const s = inst.spring
    const wrapped = wrapSigned(inst.trackBase + scrollDist, ringTotalLen)
    const place = getSlotPlacement(wrapped, tpl, mode)

    // Detect off-screen wrap seam -> SNAP immediately so books never fly across the shelf
    const jumped = inst.lastWrapped !== null && Math.abs(wrapped - inst.lastWrapped) > ringTotalLen * 0.35
    inst.lastWrapped = wrapped

    const enterAge = elapsed - entranceStartedAt - Math.abs(wrapped) * 0.025
    const entered = prefersReducedMotion || enterAge > 0

    let tx = place.x
    let ty = entered ? place.y : place.y - 0.55
    let tz = place.z
    let trx = 0
    let tryAngle = place.rotY
    let trz = place.rotZ
    let ts = 1.0
    let stiffness = 135
    let damping = 17.5

    if (entered && activeIdx !== null && activeWrapped !== null) {
      const signedSlot = shortestRingDelta(i, activeIdx, count)
      const d = Math.abs(signedSlot)
      const signed = Math.sign(signedSlot)

      if (d === 0) {
        // Pull the hovered volume smoothly forward off the shelf and turn cover straight toward viewer
        ty += (mode === 'spine' ? 0.22 : 0.24) * waveAmp
        tz += (mode === 'spine' ? 1.56 : mode === 'arc' ? 1.18 : 1.24) * waveAmp
        trx = -0.025
        tryAngle = mode === 'arc' ? -(wrapped / ARC_RADIUS) * 0.25 : 0.03
        trz = 0
        ts = 1.055
        stiffness = 148
        damping = 17.5
        targetHoverLightX = tx
      } else if (d <= 6) {
        // Subtle tactile parting ripple spreading outward through neighboring volumes
        const push =
          mode === 'spine'
            ? d === 1
              ? 0.62
              : d === 2
                ? 0.42
                : d === 3
                  ? 0.26
                  : Math.max(0.04, 0.42 / d)
            : d === 1
              ? 0.42
              : d === 2
                ? 0.24
                : d === 3
                  ? 0.12
                  : 0.04
        const localShift = signed * push * waveAmp
        if (mode === 'arc') {
          const shiftPlace = getSlotPlacement(wrapped + localShift, tpl, mode)
          tx = shiftPlace.x
          tz = shiftPlace.z
          tryAngle = shiftPlace.rotY
        } else {
          tx += localShift
        }
        ty += (d === 1 ? 0.1 : d === 2 ? 0.03 : 0) * waveAmp
        tz += (d === 1 ? 0.24 : d === 2 ? 0.08 : 0) * waveAmp
        tryAngle += -signed * (d === 1 ? 0.11 : d === 2 ? 0.045 : 0.015)
        trz += -signed * (d === 1 ? 0.032 : d === 2 ? 0.016 : 0.005)
        stiffness = Math.max(92, 130 - d * 8)
        damping = 16.5
      }
    }

    if (jumped || prefersReducedMotion || isDragging) {
      // Snap X tightly while dragging so the book stays literally locked under the user's mouse
      s.x = tx
      s.vx = 0
      if (jumped || prefersReducedMotion) {
        s.y = ty
        s.vy = 0
        s.z = tz
        s.vz = 0
        s.rx = trx
        s.vrx = 0
        s.ry = tryAngle
        s.vry = 0
        s.rz = trz
        s.vrz = 0
        s.s = ts
        s.vs = 0
      } else {
        ;[s.y, s.vy] = stepSpring(s.y, s.vy, ty, 150, 19, dt)
        ;[s.z, s.vz] = stepSpring(s.z, s.vz, tz, 150, 19, dt)
        ;[s.rx, s.vrx] = stepSpring(s.rx, s.vrx, trx, 140, 18, dt)
        ;[s.ry, s.vry] = stepSpring(s.ry, s.vry, tryAngle, 140, 18, dt)
        ;[s.rz, s.vrz] = stepSpring(s.rz, s.vrz, trz, 140, 18, dt)
        ;[s.s, s.vs] = stepSpring(s.s, s.vs, ts, 140, 18, dt)
      }
    } else {
      ;[s.x, s.vx] = stepSpring(s.x, s.vx, tx, stiffness, damping, dt)
      ;[s.y, s.vy] = stepSpring(s.y, s.vy, ty, stiffness, damping, dt)
      ;[s.z, s.vz] = stepSpring(s.z, s.vz, tz, stiffness, damping, dt)
      ;[s.rx, s.vrx] = stepSpring(s.rx, s.vrx, trx, stiffness, damping, dt)
      ;[s.ry, s.vry] = stepSpring(s.ry, s.vry, tryAngle, stiffness * 1.04, damping, dt)
      ;[s.rz, s.vrz] = stepSpring(s.rz, s.vrz, trz, stiffness, damping, dt)
      ;[s.s, s.vs] = stepSpring(s.s, s.vs, ts, stiffness, damping, dt)
    }

    inst.group.position.set(s.x, s.y, s.z)
    inst.group.rotation.set(s.rx, s.ry, s.rz)
    inst.group.scale.setScalar(s.s)

    // Keep contact AO glued to the wooden shelf surface directly under this book
    const liftRatio = THREE.MathUtils.clamp((s.y - SHELF_TOP_Y) / 0.6, 0, 1)
    inst.aoMesh.position.set(s.x - 0.04, SHELF_TOP_Y + 0.004, s.z)
    inst.aoMesh.rotation.set(-Math.PI / 2, 0, s.ry)
    inst.aoMesh.scale.set(1 + liftRatio * 0.25, 1 + liftRatio * 0.35, 1)
    inst.aoMat.opacity = (isLight ? 0.56 : 0.78) * (1 - liftRatio * 0.6)
  }

  // Smoothly track warm hover accent light across the pulled-out volume
  const lerpK = Math.min(1, dt * 7)
  currentHoverLightX += (targetHoverLightX - currentHoverLightX) * lerpK
  const targetIntensity = activeIdx !== null ? (isLight ? 1.15 : 2.1) : 0.0
  currentHoverLightIntensity += (targetIntensity - currentHoverLightIntensity) * lerpK
  if (hoverSpotLight) {
    hoverSpotLight.position.set(currentHoverLightX, 1.85, 3.2)
    hoverSpotLight.intensity = currentHoverLightIntensity
  }

  renderer.render(scene, camera)
}

function initScene() {
  const canvas = canvasRef.value
  const container = containerRef.value
  if (!canvas || !container) return

  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    })
  } catch {
    webglSupported.value = false
    return
  }

  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap

  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(34, 1.6, 0.1, 90)

  envRT = buildStudioEnvironment(renderer)
  scene.environment = envRT.texture

  // Physical architectural lighting rig
  ambientHemi = new THREE.HemisphereLight('#fffcf5', '#c2a684', 0.85)
  scene.add(ambientHemi)

  keyDirLight = new THREE.DirectionalLight('#fff5e6', 2.15)
  keyDirLight.position.set(6.5, 9.2, 8.8)
  keyDirLight.castShadow = true
  keyDirLight.shadow.mapSize.set(2048, 2048)
  keyDirLight.shadow.camera.near = 2
  keyDirLight.shadow.camera.far = 36
  keyDirLight.shadow.camera.left = -15
  keyDirLight.shadow.camera.right = 15
  keyDirLight.shadow.camera.top = 7
  keyDirLight.shadow.camera.bottom = -4
  keyDirLight.shadow.bias = -0.0005
  keyDirLight.shadow.normalBias = 0.025
  keyDirLight.shadow.radius = 2.6
  scene.add(keyDirLight)

  rimDirLight = new THREE.DirectionalLight('#fde6c4', 0.65)
  rimDirLight.position.set(-7.5, 6.2, -3.5)
  scene.add(rimDirLight)

  hoverSpotLight = new THREE.PointLight('#fff6e5', 0, 8.5, 1.6)
  scene.add(hoverSpotLight)

  architectureGroup = new THREE.Group()
  shelfGroup = new THREE.Group()
  hitGroup = new THREE.Group()
  scene.add(architectureGroup)
  scene.add(shelfGroup)
  scene.add(hitGroup)

  applyLightingMood()
  buildArchitecture()
  resizeRenderer()
  buildTemplates()
  buildEndlessRing()
  updateCursorStyle()

  canvas.addEventListener('webglcontextlost', handleContextLost, false)
  resizeObserver = new ResizeObserver(() => resizeRenderer())
  resizeObserver.observe(container)

  lastFrameTime = performance.now()
  rafId = requestAnimationFrame(renderLoop)
}

function handleContextLost(event: Event) {
  event.preventDefault()
  webglSupported.value = false
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

function handlePointerDown(e: PointerEvent) {
  if (e.button !== 0 && e.pointerType === 'mouse') return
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
  const wasClick = !dragMoved
  isDragging = false
  try {
    containerRef.value?.releasePointerCapture?.(e.pointerId)
  } catch {
    // ignore if already released
  }
  activePointerId = null

  if (wasClick) {
    // Ensure fresh hit check under click point
    if (webglSupported.value) {
      updateRaycast()
      if (hoveredSlot !== null && instances[hoveredSlot]) {
        const inst = instances[hoveredSlot]
        emit('select', inst.template.book, inst.template.bookIndex)
      }
    }
  } else if (dragSamples.length >= 2) {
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
  const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY
  if (Math.abs(delta) < 1) return
  e.preventDefault()
  scrollVelocity = THREE.MathUtils.clamp(scrollVelocity - delta * 0.042, -22, 22)
}

function focusStep(dir: -1 | 1) {
  if (!webglSupported.value) {
    const count = props.books.length
    if (!count) return
    const next = ((fallbackHovered.value ?? 0) + dir + count) % count
    fallbackHovered.value = next
    emit('hover-change', props.books[next], next)
    emit('accent-change', props.books[next].accent)
    return
  }
  if (!instances.length) return
  const nextSlot = (activeSlotForKb + dir + instances.length) % instances.length
  const targetInst = instances[nextSlot]
  const wrapped = wrapSigned(targetInst.trackBase + scrollDist, ringTotalLen)
  scrollDist -= wrapped
  scrollVelocity = 0
  setHoveredSlot(nextSlot)
}

function clearFocus() {
  setHoveredSlot(null)
  fallbackHovered.value = null
}

function handleKeydown(e: KeyboardEvent) {
  if (props.paused) return
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return
  if (e.key === 'ArrowLeft') {
    e.preventDefault()
    focusStep(-1)
  } else if (e.key === 'ArrowRight') {
    e.preventDefault()
    focusStep(1)
  } else if (e.key === 'Enter' && hoveredSlot !== null && instances[hoveredSlot]) {
    const inst = instances[hoveredSlot]
    emit('select', inst.template.book, inst.template.bookIndex)
  }
}

function handleVisibilityChange() {
  isTabHidden = document.visibilityState === 'hidden'
}

// CSS 3D fallback row when WebGL is unavailable
function getFallbackBookStyle(index: number) {
  const h = fallbackHovered.value
  const book = props.books[index]
  if (h === null) {
    return {
      transform: 'translate3d(0, 0, 0) rotateY(28deg) scale(1)',
      zIndex: index + 1,
      '--book-accent': book.accent,
    }
  }
  const d = Math.abs(index - h)
  const signed = Math.sign(index - h)
  const lift = d === 0 ? -36 : d === 1 ? -14 : 0
  const rotY = d === 0 ? 0 : 28 - signed * (d === 1 ? 8 : 0)
  const shiftX = d === 0 ? 0 : signed * (d === 1 ? 28 : d === 2 ? 12 : 0)
  return {
    transform: `translate3d(${shiftX}px, ${lift}px, ${d === 0 ? 70 : Math.max(0, 30 - d * 10)}px) rotateY(${rotY}deg) scale(${d === 0 ? 1.08 : 1})`,
    zIndex: 50 - d,
    '--book-accent': book.accent,
  }
}

watch(
  () => props.books,
  () => {
    setHoveredSlot(null)
    if (webglSupported.value && scene) {
      buildTemplates()
      buildEndlessRing()
    }
  },
)

watch(
  () => props.layoutMode,
  () => {
    setHoveredSlot(null)
    scrollVelocity = 0
    if (straightArchGroup && curvedArchGroup) {
      const isArc = props.layoutMode === 'arc'
      straightArchGroup.visible = !isArc
      curvedArchGroup.visible = isArc
    }
    updateCameraFraming()
    if (webglSupported.value && scene) {
      buildEndlessRing()
    }
  },
)

watch(
  () => props.stageMood,
  () => {
    if (!webglSupported.value || !scene || !renderer) return
    applyLightingMood()
    if (envRT) envRT.dispose()
    envRT = buildStudioEnvironment(renderer)
    scene.environment = envRT.texture
    buildArchitecture()
    const isLight = props.stageMood === 'alabaster'
    for (const inst of instances) {
      inst.aoMat.opacity = isLight ? 0.56 : 0.78
    }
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
  disposeArchitecture()
  coverSurfaceTex?.dispose()
  pageTopTexSet?.dispose()
  pageSideTexSet?.dispose()
  headbandTex?.dispose()
  contactAoTex?.dispose()
  shelfPageTopMat?.dispose()
  shelfPageSideMat?.dispose()
  headbandMat?.dispose()
  hitMat?.dispose()
  envRT?.dispose()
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
    :class="[`manga-shelf-3d--${stageMood}`]"
    :style="{ '--stage-accent': activeAccent }"
    @pointerdown="handlePointerDown"
    @pointermove="handlePointerMove"
    @pointerup="finishDrag"
    @pointercancel="finishDrag"
    @pointerleave="handlePointerLeave"
    @wheel="handleWheel"
  >
    <canvas v-if="webglSupported" ref="canvasRef" class="manga-shelf-3d__canvas" />

    <!-- WebGL 不可用时的 CSS 3D 降级书架 -->
    <div v-else class="manga-shelf-3d__fallback">
      <div class="fallback-shelf-plank" />
      <div class="fallback-row" @mouseleave="fallbackHovered = null; emit('hover-change', null, null)">
        <button
          v-for="(book, idx) in [...books, ...books]"
          :key="`${book.id}-${idx}`"
          type="button"
          class="fallback-book"
          :class="{ 'is-peak': fallbackHovered === idx % books.length }"
          :style="getFallbackBookStyle(idx % books.length)"
          @mouseenter="fallbackHovered = idx % books.length; emit('hover-change', book, idx % books.length); emit('accent-change', book.accent)"
          @click="emit('select', book, idx % books.length)"
        >
          <img v-if="book.coverUrl" :src="book.coverUrl" :alt="book.title" class="fallback-book__img" />
          <div
            v-else
            class="fallback-book__art"
            :style="{ background: `linear-gradient(145deg, ${book.bgPrimary}, ${book.bgSecondary})` }"
          >
            <span class="fallback-book__vol">{{ book.volumeLabel }}</span>
            <span class="fallback-book__title">{{ book.title }}</span>
            <span class="fallback-book__author">{{ book.author }}</span>
          </div>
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

.manga-shelf-3d--obsidian {
  background: #0c0b0e;
}

.manga-shelf-3d--alabaster {
  background: #eae4d9;
}

.manga-shelf-3d__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

.manga-shelf-3d__fallback {
  position: relative;
  display: flex;
  align-items: center;
  block-size: 100%;
  inline-size: 100%;
  overflow-x: auto;
  padding-inline: 2rem;
  perspective: 1400px;
}

.fallback-shelf-plank {
  position: absolute;
  inset-inline: 0;
  inset-block-end: 26%;
  block-size: 22px;
  background: linear-gradient(180deg, #b89872 0%, #8e6f4b 100%);
  box-shadow: 0 18px 36px rgba(0, 0, 0, 0.28);
}

.fallback-row {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-end;
  padding-block: 6rem 2rem;
  transform-style: preserve-3d;
}

.fallback-book {
  position: relative;
  flex: 0 0 auto;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 3px 6px 6px 3px;
  background: #18161a;
  block-size: 230px;
  box-shadow: -8px 14px 28px rgba(0, 0, 0, 0.42);
  cursor: pointer;
  inline-size: 162px;
  margin-inline: -48px;
  overflow: hidden;
  padding: 0;
  transform-origin: bottom center;
  transition:
    transform 0.36s cubic-bezier(0.22, 1, 0.36, 1),
    box-shadow 0.36s cubic-bezier(0.22, 1, 0.36, 1);
}

.fallback-book.is-peak {
  box-shadow: 0 28px 54px rgba(0, 0, 0, 0.52);
}

.fallback-book__img {
  block-size: 100%;
  inline-size: 100%;
  object-fit: cover;
}

.fallback-book__art {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  block-size: 100%;
  color: #fff;
  padding: 14px;
  text-align: left;
}

.fallback-book__vol {
  color: var(--book-accent);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.fallback-book__title {
  font-size: 17px;
  font-weight: 800;
  line-height: 1.25;
}

.fallback-book__author {
  font-size: 11px;
  opacity: 0.72;
}
</style>