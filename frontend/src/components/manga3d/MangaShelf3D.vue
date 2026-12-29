<script setup lang="ts">
import * as THREE from 'three'
import {
  drawRealImageOnFrontCover,
  generateBackCoverCanvas,
  generateFrontCoverCanvas,
  generatePaperEdgeCanvas,
  generateSpineCanvas,
} from './coverArt'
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
    stageMood: 'obsidian',
    wavePreset: 'dramatic',
    paused: false,
  },
)

const emit = defineEmits<{
  (e: 'hover-change', book: ShelfBookData | null, index: number | null): void
  (e: 'select', book: ShelfBookData, index: number): void
  (e: 'accent-change', accent: string): void
}>()

// 3D 单行本物理尺寸（经典日本漫画 B6 比例 + 饱满厚度）
const BOOK_W = 1.62
const BOOK_H = 2.34
const BOOK_D = 0.25
const COVER_T = 0.02
const PAGE_INSET = 0.032
const FLOOR_Y = -BOOK_H / 2 - 0.16

const WAVE_MULTIPLIERS: Record<WavePreset, number> = {
  gentle: 0.65,
  dramatic: 1.0,
  surge: 1.32,
}

const containerRef = ref<HTMLElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)
const webglSupported = ref(true)
const fallbackHovered = ref<number | null>(null)
const activeAccent = ref<string>(props.books[0]?.accent || '#8d51f9')
const focusedIndex = ref<number | null>(null)
const canScrollRow = ref(false)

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
  glow: number
  vglow: number
}

interface BookRig {
  book: ShelfBookData
  index: number
  group: THREE.Group
  hitMesh: THREE.Mesh
  glowMat: THREE.ShaderMaterial
  shadowMesh: THREE.Mesh
  shadowMat: THREE.MeshBasicMaterial
  reflMesh: THREE.Mesh
  reflMat: THREE.ShaderMaterial
  frontTex: THREE.CanvasTexture
  spineTex: THREE.CanvasTexture
  backTex: THREE.CanvasTexture
  accentColor: THREE.Color
  spring: SpringState
  disposables: Array<{ dispose: () => void }>
}

// Non-reactive Three.js handles
let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let envRT: THREE.WebGLRenderTarget | null = null
let shelfGroup: THREE.Group | null = null
let hitGroup: THREE.Group | null = null
let backdropMat: THREE.ShaderMaterial | null = null
let floorMat: THREE.ShaderMaterial | null = null
let railMat: THREE.MeshBasicMaterial | null = null
let keyLight: THREE.SpotLight | null = null
let accentLight: THREE.PointLight | null = null
let rimLight: THREE.DirectionalLight | null = null
let ambientLight: THREE.AmbientLight | null = null
let particlePoints: THREE.Points | null = null
let particleMat: THREE.ShaderMaterial | null = null
let pageEdgeTopTex: THREE.CanvasTexture | null = null
let pageEdgeSideTex: THREE.CanvasTexture | null = null
let shadowTex: THREE.CanvasTexture | null = null

let bookRigs: BookRig[] = []
let sharedGeometries: THREE.BufferGeometry[] = []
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
let pointerParallaxX = 0
let pointerParallaxY = 0
let localTiltX = 0
let localTiltY = 0

let hoveredIndex: number | null = null
let targetScrollX = 0
let currentScrollX = 0
let scrollVelocity = 0
let isDragging = false
let dragStartX = 0
let dragStartScroll = 0
let dragMoved = false

const curBackdropAccent = new THREE.Color('#8d51f9')
const targetBackdropAccent = new THREE.Color('#8d51f9')
const curSpotX = { value: 0 }
const targetSpotX = { value: 0 }
const curSpotStrength = { value: 0.4 }
const targetSpotStrength = { value: 0.4 }
const curMoodMix = { value: props.stageMood === 'alabaster' ? 1 : 0 }
const targetMoodMix = { value: props.stageMood === 'alabaster' ? 1 : 0 }

const prefersReducedMotion =
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function getLayoutMetrics(count: number, mode: ShelfLayoutMode) {
  if (mode === 'spine') {
    const spacing = 0.36
    const totalW = Math.max(0, (count - 1) * spacing)
    return { spacing, totalW, restingRotY: Math.PI / 2, visibleSpan: Math.min(totalW + 3.4, 8.2) }
  }
  if (mode === 'arc') {
    const spacing = 1.28
    const totalW = Math.max(0, (count - 1) * spacing)
    return { spacing, totalW, restingRotY: 0, visibleSpan: Math.min(totalW + 2.8, 18.2) }
  }
  // gallery: clean diagonal isometric manga stack matching reference aesthetic
  const spacing = count <= 9 ? 0.92 : count <= 13 ? 0.72 : 0.62
  const totalW = Math.max(0, (count - 1) * spacing)
  return { spacing, totalW, restingRotY: 0.36, visibleSpan: Math.min(totalW + 3.8, 13.8) }
}

function getBaseSlot(index: number, count: number, mode: ShelfLayoutMode) {
  const m = getLayoutMetrics(count, mode)
  const half = m.totalW / 2
  const rawX = index * m.spacing - half
  if (mode === 'arc') {
    const radius = Math.max(15.0, count * 1.25)
    const angle = rawX / radius
    return {
      x: Math.sin(angle) * radius,
      y: 0,
      z: (Math.cos(angle) - 1) * radius * 0.42 + 0.65,
      rotY: -angle * 0.56,
      spacing: m.spacing,
    }
  }
  if (mode === 'gallery') {
    // Diagonal isometric staircase: back-left slightly higher -> front-right slightly lower
    const centered = index - (count - 1) / 2
    return {
      x: centered * m.spacing,
      y: -centered * 0.22 - 0.15,
      z: centered * 0.46,
      rotY: m.restingRotY,
      spacing: m.spacing,
    }
  }
  return {
    x: rawX,
    y: 0,
    z: 0,
    rotY: m.restingRotY,
    spacing: m.spacing,
  }
}

function getMaxScrollX() {
  const count = bookRigs.length
  if (count <= 1) return 0
  const m = getLayoutMetrics(count, props.layoutMode)
  if (props.layoutMode === 'gallery' && count <= 13) return 0
  if (props.layoutMode === 'spine' && count <= 22) return 0
  if (props.layoutMode === 'arc' && count <= 13) return 0
  return Math.max(0, m.totalW / 2 - m.visibleSpan / 2 + 1.4)
}

function createShadowTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas')
  c.width = 256
  c.height = 256
  const ctx = c.getContext('2d')!
  const g = ctx.createRadialGradient(128, 128, 8, 128, 128, 124)
  g.addColorStop(0, 'rgba(0,0,0,0.75)')
  g.addColorStop(0.42, 'rgba(0,0,0,0.34)')
  g.addColorStop(0.75, 'rgba(0,0,0,0.08)')
  g.addColorStop(1, 'rgba(0,0,0,0)')
  ctx.fillStyle = g
  ctx.fillRect(0, 0, 256, 256)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

function buildStudioEnvironment(webgl: THREE.WebGLRenderer): THREE.WebGLRenderTarget {
  const pmrem = new THREE.PMREMGenerator(webgl)
  const envScene = new THREE.Scene()
  envScene.background = new THREE.Color('#0c0e14')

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

  // Overhead warm-white softbox strip
  makePanel(18, 4, '#fff8eb', 2.4, [0, 7, 3], [Math.PI / 2.6, 0, 0])
  // Cool cyan left kicker
  makePanel(6, 10, '#a5f3fc', 1.6, [-9, 2, 4], [0, Math.PI / 2.5, 0])
  // Soft violet right kicker
  makePanel(6, 10, '#ddd6fe', 1.5, [9, 2, 4], [0, -Math.PI / 2.5, 0])
  // Low front sheen bar
  makePanel(16, 2, '#f1f5f9', 0.9, [0, -2, 8], [0, Math.PI, 0])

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

function buildCurvedSpineGeometry(width: number, height: number): THREE.BufferGeometry {
  const geom = new THREE.PlaneGeometry(width, height, 10, 1)
  const pos = geom.attributes.position
  for (let i = 0; i < pos.count; i += 1) {
    const x = pos.getX(i)
    const u = (x + width / 2) / width
    const bulge = Math.sin(u * Math.PI) * 0.042
    pos.setZ(i, bulge)
  }
  geom.computeVertexNormals()
  return geom
}

function createBackdropMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uAccent: { value: new THREE.Color('#8d51f9') },
      uSpotX: { value: 0.5 },
      uSpotStrength: { value: 0.42 },
      uMood: { value: props.stageMood === 'alabaster' ? 1 : 0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform vec3 uAccent;
      uniform float uSpotX;
      uniform float uSpotStrength;
      uniform float uMood;
      varying vec2 vUv;

      float hash(vec2 p) {
        return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
      }

      void main() {
        // Ultra-clean flat studio backdrop (warm cream #f6f4ee vs deep matte slate #11131a)
        vec3 darkBase = mix(vec3(0.062, 0.068, 0.095), vec3(0.048, 0.052, 0.075), vUv.y);
        vec3 lightBase = mix(vec3(0.953, 0.945, 0.918), vec3(0.972, 0.965, 0.945), vUv.y);
        vec3 col = mix(darkBase, lightBase, uMood);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
    depthWrite: false,
  })
}

function createFloorMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      uAccent: { value: new THREE.Color('#8d51f9') },
      uSpotX: { value: 0.0 },
      uSpotStrength: { value: 0.4 },
      uMood: { value: props.stageMood === 'alabaster' ? 1 : 0 },
    },
    vertexShader: /* glsl */ `
      varying vec3 vWorldPos;
      varying vec2 vUv;
      void main() {
        vUv = uv;
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uAccent;
      uniform float uSpotX;
      uniform float uSpotStrength;
      uniform float uMood;
      varying vec3 vWorldPos;
      varying vec2 vUv;

      void main() {
        // Minimal clean gallery floor without busy grid or bright colored pools
        float distFade = exp(-dot(vWorldPos.xz * vec2(0.068, 0.12), vWorldPos.xz * vec2(0.068, 0.12)));
        float spotDist = length((vWorldPos.xz - vec2(uSpotX, 0.4)) * vec2(0.24, 0.36));
        float pool = exp(-spotDist * spotDist * 1.45) * (0.04 + uSpotStrength * 0.07);

        vec3 darkCol = vec3(0.042, 0.045, 0.066) + uAccent * pool * 0.08;
        vec3 lightCol = vec3(0.89, 0.90, 0.93) + vec3(pool * 0.04);
        vec3 col = mix(darkCol, lightCol, uMood);

        float alpha = clamp(distFade * mix(0.58, 0.46, uMood), 0.0, 0.65);
        gl_FragColor = vec4(col, alpha);
      }
    `,
    transparent: true,
    depthWrite: false,
  })
}

function createGlowMaterial(accent: THREE.Color): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: accent.clone() },
      uIntensity: { value: 0 },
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
      uniform float uIntensity;
      varying vec2 vUv;
      void main() {
        vec2 c = (vUv - 0.5) * 2.0;
        // Soft rounded rectangle aura hugging the floating book
        vec2 q = abs(c) - vec2(0.42, 0.50);
        float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
        float aura = exp(-max(d, 0.0) * 4.4) * smoothstep(1.0, 0.35, max(abs(c.x), abs(c.y)));
        float alpha = aura * uIntensity * 0.14;
        gl_FragColor = vec4(uColor, alpha);
      }
    `,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  })
}

function createReflectionMaterial(texture: THREE.Texture): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      uMap: { value: texture },
      uOpacity: { value: 0.28 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform sampler2D uMap;
      uniform float uOpacity;
      varying vec2 vUv;
      void main() {
        // Flip Y for mirror reflection directly under the book
        vec2 sampleUv = vec2(vUv.x, 1.0 - vUv.y);
        vec4 tex = texture2D(uMap, sampleUv);
        float fade = pow(smoothstep(0.08, 1.0, vUv.y), 2.3);
        gl_FragColor = vec4(tex.rgb * 0.92, fade * uOpacity);
      }
    `,
    transparent: true,
    depthWrite: false,
  })
}

function buildParticles() {
  const count = 130
  const positions = new Float32Array(count * 3)
  const sizes = new Float32Array(count)
  const phases = new Float32Array(count)

  for (let i = 0; i < count; i += 1) {
    positions[i * 3] = (Math.random() - 0.5) * 20
    positions[i * 3 + 1] = FLOOR_Y + Math.random() * 6.5
    positions[i * 3 + 2] = (Math.random() - 0.5) * 8 + 0.5
    sizes[i] = 12 + Math.random() * 24
    phases[i] = Math.random() * Math.PI * 2
  }

  const geom = new THREE.BufferGeometry()
  geom.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  geom.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1))
  geom.setAttribute('aPhase', new THREE.BufferAttribute(phases, 1))

  particleMat = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uAccent: { value: new THREE.Color('#8d51f9') },
      uSpotX: { value: 0 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
      uMood: { value: props.stageMood === 'alabaster' ? 1 : 0 },
    },
    vertexShader: /* glsl */ `
      attribute float aSize;
      attribute float aPhase;
      uniform float uTime;
      uniform float uSpotX;
      uniform float uPixelRatio;
      varying float vAlpha;
      varying float vNear;
      void main() {
        vec3 p = position;
        p.y += sin(uTime * 0.35 + aPhase) * 0.25 + mod(uTime * 0.08 + aPhase, 6.2) * 0.08 - 0.24;
        p.x += cos(uTime * 0.22 + aPhase * 1.4) * 0.18;
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        gl_Position = projectionMatrix * mv;
        gl_PointSize = aSize * uPixelRatio / max(-mv.z * 0.45, 1.0);
        vNear = exp(-pow((p.x - uSpotX) * 0.32, 2.0));
        vAlpha = 0.18 + 0.28 * sin(uTime * 1.2 + aPhase) * 0.5 + 0.22 + vNear * 0.36;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uAccent;
      uniform float uMood;
      varying float vAlpha;
      varying float vNear;
      void main() {
        vec2 c = gl_PointCoord - 0.5;
        float d = length(c) * 2.0;
        if (d > 1.0) discard;
        float soft = pow(1.0 - d, 2.2);
        vec3 col = mix(vec3(0.95, 0.92, 0.86), uAccent, 0.42 + vNear * 0.45);
        float alpha = soft * vAlpha * mix(0.68, 0.28, uMood);
        gl_FragColor = vec4(col, alpha);
      }
    `,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  })

  particlePoints = new THREE.Points(geom, particleMat)
  sharedGeometries.push(geom)
  scene?.add(particlePoints)
}

function disposeBookRigs() {
  for (const rig of bookRigs) {
    shelfGroup?.remove(rig.group)
    shelfGroup?.remove(rig.shadowMesh)
    shelfGroup?.remove(rig.reflMesh)
    hitGroup?.remove(rig.hitMesh)
    rig.frontTex.dispose()
    rig.spineTex.dispose()
    rig.backTex.dispose()
    rig.glowMat.dispose()
    rig.shadowMat.dispose()
    rig.reflMat.dispose()
    for (const d of rig.disposables) d.dispose()
  }
  bookRigs = []
}

function buildBooks() {
  if (!scene || !shelfGroup || !hitGroup || !renderer) return
  disposeBookRigs()

  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)
  const books = props.books
  const count = books.length
  if (!count) return

  // Shared reusable geometries
  const pageGeom = new THREE.BoxGeometry(BOOK_W - PAGE_INSET, BOOK_H - PAGE_INSET * 2, BOOK_D - COVER_T * 2)
  const coverGeom = new THREE.BoxGeometry(BOOK_W, BOOK_H, COVER_T)
  const spineGeom = buildCurvedSpineGeometry(BOOK_D, BOOK_H)
  const glowGeom = new THREE.PlaneGeometry(BOOK_W * 1.65, BOOK_H * 1.48)
  const shadowGeom = new THREE.PlaneGeometry(BOOK_W * 1.4, BOOK_D * 5.2)
  const reflGeom = new THREE.PlaneGeometry(BOOK_W, BOOK_H * 0.72)
  const hitGeom = new THREE.BoxGeometry(1, BOOK_H + 3.4, 1.45)
  sharedGeometries.push(pageGeom, coverGeom, spineGeom, glowGeom, shadowGeom, reflGeom, hitGeom)

  if (!pageEdgeTopTex) {
    pageEdgeTopTex = new THREE.CanvasTexture(generatePaperEdgeCanvas(true))
    pageEdgeTopTex.colorSpace = THREE.SRGBColorSpace
  }
  if (!pageEdgeSideTex) {
    pageEdgeSideTex = new THREE.CanvasTexture(generatePaperEdgeCanvas(false))
    pageEdgeSideTex.colorSpace = THREE.SRGBColorSpace
  }
  if (!shadowTex) {
    shadowTex = createShadowTexture()
  }

  const pageTopMat = new THREE.MeshStandardMaterial({ map: pageEdgeTopTex, roughness: 0.92, metalness: 0.0 })
  const pageSideMat = new THREE.MeshStandardMaterial({ map: pageEdgeSideTex, roughness: 0.92, metalness: 0.0 })
  const pageMats = [pageSideMat, pageSideMat, pageTopMat, pageTopMat, pageSideMat, pageSideMat]
  const hitMat = new THREE.MeshBasicMaterial({ visible: false })

  books.forEach((book, index) => {
    const group = new THREE.Group()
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

    // Cover edge neutral dark material
    const edgeColor = new THREE.Color(book.bgPrimary).lerp(new THREE.Color('#27272a'), 0.25)
    const edgeMat = new THREE.MeshStandardMaterial({ color: edgeColor, roughness: 0.45, metalness: 0.12 })

    // Front cover with glossy laminated clearcoat
    const frontFaceMat = new THREE.MeshPhysicalMaterial({
      map: frontTex,
      roughness: 0.28,
      metalness: 0.05,
      clearcoat: 0.88,
      clearcoatRoughness: 0.15,
      envMapIntensity: 1.05,
    })
    const frontMesh = new THREE.Mesh(coverGeom, [
      edgeMat,
      edgeMat,
      edgeMat,
      edgeMat,
      frontFaceMat,
      edgeMat,
    ])
    frontMesh.position.z = BOOK_D / 2 - COVER_T / 2
    group.add(frontMesh)

    // Back cover
    const backFaceMat = new THREE.MeshStandardMaterial({
      map: backTex,
      roughness: 0.42,
      metalness: 0.04,
      envMapIntensity: 0.65,
    })
    const backMesh = new THREE.Mesh(coverGeom, [
      edgeMat,
      edgeMat,
      edgeMat,
      edgeMat,
      edgeMat,
      backFaceMat,
    ])
    backMesh.position.z = -(BOOK_D / 2 - COVER_T / 2)
    group.add(backMesh)

    // Recessed cream paper block
    const pageMesh = new THREE.Mesh(pageGeom, pageMats)
    pageMesh.position.x = PAGE_INSET / 2
    group.add(pageMesh)

    // Curved spine facing -X
    const spineMat = new THREE.MeshPhysicalMaterial({
      map: spineTex,
      roughness: 0.34,
      metalness: 0.06,
      clearcoat: 0.7,
      clearcoatRoughness: 0.22,
      envMapIntensity: 0.9,
    })
    const spineMesh = new THREE.Mesh(spineGeom, spineMat)
    spineMesh.position.x = -BOOK_W / 2
    spineMesh.rotation.y = -Math.PI / 2
    group.add(spineMesh)

    // Dynamic soft additive rim halo behind the book
    const glowMat = createGlowMaterial(accentColor)
    const glowMesh = new THREE.Mesh(glowGeom, glowMat)
    glowMesh.position.z = -BOOK_D / 2 - 0.12
    group.add(glowMesh)

    const base = getBaseSlot(index, count, props.layoutMode)
    // Start slightly below baseline for grand entrance wave
    const entryOffset = prefersReducedMotion ? 0 : -1.85
    group.position.set(base.x, base.y + entryOffset, base.z)
    group.rotation.y = base.rotY
    shelfGroup!.add(group)

    // Contact shadow on gallery floor
    const shadowMat = new THREE.MeshBasicMaterial({
      map: shadowTex!,
      transparent: true,
      opacity: props.stageMood === 'alabaster' ? 0.28 : 0.65,
      depthWrite: false,
    })
    const shadowMesh = new THREE.Mesh(shadowGeom, shadowMat)
    shadowMesh.rotation.x = -Math.PI / 2
    shadowMesh.position.set(base.x, FLOOR_Y + 0.01, base.z)
    shadowMesh.renderOrder = 2
    shelfGroup!.add(shadowMesh)

    // Hidden mirror reflection for clean minimalist stack aesthetic
    const reflMat = createReflectionMaterial(frontTex)
    const reflMesh = new THREE.Mesh(reflGeom, reflMat)
    reflMesh.visible = false
    shelfGroup!.add(reflMesh)

    // Stable resting-slot hitbox for zero-flicker raycasting
    const hitMesh = new THREE.Mesh(hitGeom, hitMat)
    hitMesh.userData.bookIndex = index
    hitMesh.position.set(base.x, 1.05, base.z + 0.3)
    hitMesh.scale.x = Math.max(0.28, base.spacing * 0.98)
    hitGroup!.add(hitMesh)

    const rig: BookRig = {
      book,
      index,
      group,
      hitMesh,
      glowMat,
      shadowMesh,
      shadowMat,
      reflMesh,
      reflMat,
      frontTex,
      spineTex,
      backTex,
      accentColor,
      spring: {
        x: base.x,
        vx: 0,
        y: base.y + entryOffset,
        vy: 0,
        z: base.z,
        vz: 0,
        rx: 0,
        vrx: 0,
        ry: base.rotY,
        vry: 0,
        rz: 0,
        vrz: 0,
        s: 1,
        vs: 0,
        glow: 0,
        vglow: 0,
      },
      disposables: [edgeMat, frontFaceMat, backFaceMat, spineMat],
    }
    bookRigs.push(rig)

    // Load real manga cover asynchronously if available
    if (book.coverUrl) {
      const img = new Image()
      img.crossOrigin = 'anonymous'
      img.onload = () => {
        if (disposed) return
        const extracted = drawRealImageOnFrontCover(frontCanvas, img, book)
        frontTex.needsUpdate = true
        if (extracted) {
          rig.accentColor.set(extracted)
          rig.glowMat.uniforms.uColor.value.copy(rig.accentColor)
          if (hoveredIndex === rig.index) {
            targetBackdropAccent.copy(rig.accentColor)
            activeAccent.value = extracted
            emit('accent-change', extracted)
          }
        }
      }
      img.src = book.coverUrl
    }
  })

  // Shared book-only materials tracked via one dummy disposable on first rig
  if (bookRigs.length > 0) {
    bookRigs[0].disposables.push(pageTopMat, pageSideMat, hitMat)
  }

  targetScrollX = 0
  currentScrollX = 0
  scrollVelocity = 0
  entranceStartedAt = elapsed
  canScrollRow.value = getMaxScrollX() > 0.05

  // Sync accent to middle book initially
  const midBook = books[Math.floor(count / 2)]
  if (midBook) {
    targetBackdropAccent.set(midBook.accent)
    curBackdropAccent.set(midBook.accent)
    activeAccent.value = midBook.accent
    emit('accent-change', midBook.accent)
  }
}

function updateCameraFraming() {
  const container = containerRef.value
  if (!container || !camera) return
  const width = Math.max(container.clientWidth, 1)
  const height = Math.max(container.clientHeight, 1)
  const aspect = width / height
  camera.aspect = aspect
  const fovRad = (camera.fov * Math.PI) / 180
  const tanHalfFov = Math.tan(fovRad / 2)

  const m = getLayoutMetrics(Math.max(bookRigs.length, 1), props.layoutMode)
  const halfSpan = m.visibleSpan * 0.52
  const distForWidth = halfSpan / (tanHalfFov * Math.max(aspect, 0.55))
  const minDist = props.layoutMode === 'spine' ? 8.8 : 11.2
  const maxDist = props.layoutMode === 'spine' ? 15.5 : 24.0
  camera.position.z = THREE.MathUtils.clamp(distForWidth, minDist, maxDist)
  camera.position.y = props.layoutMode === 'spine' ? 1.05 : props.layoutMode === 'gallery' ? 2.15 : 1.25
  camera.updateProjectionMatrix()
}

function resizeRenderer() {
  const container = containerRef.value
  if (!container || !renderer || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  renderer.setPixelRatio(dpr)
  renderer.setSize(w, h, false)
  if (particleMat) particleMat.uniforms.uPixelRatio.value = dpr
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

function setHovered(index: number | null) {
  if (hoveredIndex === index) return
  hoveredIndex = index
  focusedIndex.value = index
  if (index !== null && bookRigs[index]) {
    const rig = bookRigs[index]
    targetBackdropAccent.copy(rig.accentColor)
    targetSpotX.value = rig.spring.x + currentScrollX
    targetSpotStrength.value = 1.0
    const hex = `#${rig.accentColor.getHexString()}`
    activeAccent.value = hex
    emit('accent-change', hex)
    emit('hover-change', rig.book, index)
    if (containerRef.value) containerRef.value.style.cursor = 'pointer'
  } else {
    targetSpotStrength.value = 0.28
    targetSpotX.value = 0
    emit('hover-change', null, null)
    if (containerRef.value) containerRef.value.style.cursor = isDragging ? 'grabbing' : 'default'
  }
}

function updateRaycast() {
  if (!camera || !hitGroup || !pointerInStage || isDragging) return
  raycaster.setFromCamera(pointerNdc, camera)
  const hits = raycaster.intersectObjects(hitGroup.children, false)
  if (hits.length > 0) {
    // Pick closest book horizontally to cursor in NDC if overlapping
    const hit = hits[0]
    const idx = Number(hit.object.userData.bookIndex)
    if (Number.isInteger(idx) && idx >= 0 && idx < bookRigs.length) {
      setHovered(idx)
      return
    }
  }
  setHovered(null)
}

function applyMoodVisuals() {
  targetMoodMix.value = props.stageMood === 'alabaster' ? 1 : 0
  if (ambientLight) {
    ambientLight.intensity = props.stageMood === 'alabaster' ? 1.15 : 0.62
  }
  if (keyLight) {
    keyLight.intensity = props.stageMood === 'alabaster' ? 2.2 : 3.2
  }
  if (rimLight) {
    rimLight.intensity = props.stageMood === 'alabaster' ? 0.75 : 1.35
  }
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

  // Smooth horizontal scrolling inertia
  const maxScroll = getMaxScrollX()
  targetScrollX = THREE.MathUtils.clamp(targetScrollX, -maxScroll, maxScroll)
  const scStep = stepSpring(currentScrollX, scrollVelocity, targetScrollX, 95, 16, dt)
  currentScrollX = scStep[0]
  scrollVelocity = scStep[1]
  if (shelfGroup) shelfGroup.position.x = currentScrollX
  if (hitGroup) hitGroup.position.x = currentScrollX

  // Update raycast dynamically as shelf moves
  if (pointerInStage && !isDragging) updateRaycast()

  // Keep camera steady (no distracting mouse parallax wobble)
  const baseCamY = props.layoutMode === 'spine' ? 1.05 : props.layoutMode === 'gallery' ? 2.15 : 1.25
  camera.position.x += (0 - camera.position.x) * Math.min(1, dt * 6.0)
  camera.position.y += (baseCamY - camera.position.y) * Math.min(1, dt * 6.0)
  camera.lookAt(0, 0.28, 0)

  const count = bookRigs.length
  const waveAmp = WAVE_MULTIPLIERS[props.wavePreset]
  const mode = props.layoutMode
  const activeIdx = hoveredIndex
  const isAlabaster = props.stageMood === 'alabaster'

  for (let i = 0; i < count; i += 1) {
    const rig = bookRigs[i]
    const s = rig.spring
    const base = getBaseSlot(i, count, mode)

    // Staggered entrance wave gate
    const enterAge = elapsed - entranceStartedAt - i * 0.045
    const entered = prefersReducedMotion || enterAge > 0

    let tx = base.x
    let ty = entered ? base.y : base.y - 1.8
    let tz = base.z
    let trx = 0
    let tryAngle = base.rotY
    let trz = 0
    let ts = 1.0
    let tglow = 0.0

    // Books stay completely still and grounded at rest (no idle breathing or wobbling)

    let stiffness = 110
    let damping = 14.5

    if (entered && activeIdx !== null) {
      const d = Math.abs(i - activeIdx)
      const signed = Math.sign(i - activeIdx)

      // Smooth Gaussian-bell wave with crisp center crown peak so the hovered book is unmistakably highest
      const sigma = mode === 'spine' ? 2.4 : 1.95
      const bell = Math.exp(-(d * d) / (2 * sigma * sigma))

      if (d === 0) {
        // CENTER BOOK — rises crisply HIGH above the stack, no wobbling tilt
        ty += (mode === 'gallery' ? 2.18 : 1.72) * waveAmp
        tz += mode === 'spine' ? 1.65 : mode === 'gallery' ? 0.35 : 1.28
        ts = mode === 'gallery' ? 1.06 : 1.12
        trx = 0
        tryAngle = mode === 'gallery' ? base.rotY * 0.68 : 0
        trz = 0
        tglow = 0.0
        stiffness = 138
        damping = 17.5
      } else {
        // SYMMETRIC LEFT & RIGHT NEIGHBORS — subtle wave lift around the peak!
        const liftCurve =
          mode === 'gallery'
            ? d === 1
              ? 0.56
              : d === 2
                ? 0.28
                : d === 3
                  ? 0.12
                  : 0
            : d === 1
              ? 1.04
              : d === 2
                ? 0.58
                : d === 3
                  ? 0.24
                  : d === 4
                    ? 0.065
                    : bell * 0.15
        ty += liftCurve * waveAmp
        tz += mode === 'gallery' ? 0 : (d === 1 ? 0.62 : d === 2 ? 0.28 : d === 3 ? 0.08 : 0.01) * (mode === 'spine' ? 1.25 : 1)

        // Gentle parting
        if (mode === 'spine') {
          const spinePush = d === 1 ? 1.16 : d === 2 ? 0.72 : d === 3 ? 0.42 : Math.max(0.18, 0.78 / d)
          tx += signed * spinePush
          tryAngle = base.rotY - signed * Math.max(0, 0.2 - d * 0.04)
        } else if (mode === 'arc') {
          tx += signed * (d === 1 ? 0.52 : d === 2 ? 0.34 : d === 3 ? 0.16 : 0.05)
          tryAngle = base.rotY - signed * (d === 1 ? 0.08 : d === 2 ? 0.035 : 0)
        }

        trz += mode === 'gallery' ? 0 : -signed * (d === 1 ? 0.058 : d === 2 ? 0.032 : d === 3 ? 0.014 : 0)
        ts = d === 1 ? 1.02 : 1.0
        tglow = 0
        stiffness = Math.max(82, 122 - d * 9)
        damping = 14.5
      }
    }

    if (prefersReducedMotion) {
      s.x = tx
      s.y = ty
      s.z = tz
      s.rx = trx
      s.ry = tryAngle
      s.rz = trz
      s.s = ts
      s.glow = tglow
    } else {
      ;[s.x, s.vx] = stepSpring(s.x, s.vx, tx, stiffness, damping, dt)
      ;[s.y, s.vy] = stepSpring(s.y, s.vy, ty, stiffness, damping, dt)
      ;[s.z, s.vz] = stepSpring(s.z, s.vz, tz, stiffness, damping, dt)
      ;[s.rx, s.vrx] = stepSpring(s.rx, s.vrx, trx, stiffness, damping, dt)
      ;[s.ry, s.vry] = stepSpring(s.ry, s.vry, tryAngle, stiffness * 1.05, damping, dt)
      ;[s.rz, s.vrz] = stepSpring(s.rz, s.vrz, trz, stiffness, damping, dt)
      ;[s.s, s.vs] = stepSpring(s.s, s.vs, ts, stiffness, damping, dt)
      ;[s.glow, s.vglow] = stepSpring(s.glow, s.vglow, tglow, 85, 13, dt)
    }

    rig.group.position.set(s.x, s.y, s.z)
    rig.group.rotation.set(s.rx, s.ry, s.rz)
    rig.group.scale.setScalar(s.s)

    rig.glowMat.uniforms.uIntensity.value = Math.max(0, s.glow) * (isAlabaster ? 0.45 : 1.0)

    // Update contact shadow size & opacity inversely with lift height
    const liftFactor = THREE.MathUtils.clamp((s.y - base.y) / 2.0, 0, 1)
    rig.shadowMesh.position.set(s.x, FLOOR_Y + 0.01, s.z)
    rig.shadowMesh.scale.set(1 + liftFactor * 0.42, 1 + liftFactor * 0.35, 1)
    rig.shadowMat.opacity = (isAlabaster ? 0.28 : 0.68) * (1 - liftFactor * 0.56)

    // Mirror reflection right under floor level (silky architectural mirror pass)
    const reflDrop = Math.max(0, s.y - base.y) * 0.42
    rig.reflMesh.position.set(s.x, FLOOR_Y - (BOOK_H * 0.72) / 2 - 0.01 - reflDrop, s.z)
    rig.reflMesh.rotation.set(0, s.ry, -s.rz * 0.4)
    rig.reflMesh.scale.setScalar(s.s * 0.98)
    rig.reflMat.uniforms.uOpacity.value = (isAlabaster ? 0.13 : 0.32) * (1 - liftFactor * 0.52)
  }

  // Smooth spotlight & backdrop accent transition
  const lerpK = Math.min(1, dt * 4.5)
  curBackdropAccent.lerp(targetBackdropAccent, lerpK)
  curSpotX.value += (targetSpotX.value - curSpotX.value) * lerpK
  curSpotStrength.value += (targetSpotStrength.value - curSpotStrength.value) * lerpK
  curMoodMix.value += (targetMoodMix.value - curMoodMix.value) * lerpK

  if (backdropMat) {
    backdropMat.uniforms.uTime.value = elapsed
    backdropMat.uniforms.uAccent.value.copy(curBackdropAccent)
    backdropMat.uniforms.uSpotX.value = THREE.MathUtils.clamp(0.5 + curSpotX.value / 17.0, 0.08, 0.92)
    backdropMat.uniforms.uSpotStrength.value = curSpotStrength.value
    backdropMat.uniforms.uMood.value = curMoodMix.value
  }
  if (floorMat) {
    floorMat.uniforms.uAccent.value.copy(curBackdropAccent)
    floorMat.uniforms.uSpotX.value = curSpotX.value
    floorMat.uniforms.uSpotStrength.value = curSpotStrength.value
    floorMat.uniforms.uMood.value = curMoodMix.value
  }
  if (railMat) {
    railMat.color.copy(isAlabaster ? new THREE.Color('#94a3b8') : new THREE.Color('#475569'))
    railMat.opacity = isAlabaster ? 0.16 : 0.18
  }
  if (accentLight) {
    accentLight.color.set('#f8fafc')
    accentLight.position.x = curSpotX.value
    accentLight.intensity = isAlabaster ? 1.2 : 2.2
  }
  if (keyLight) {
    keyLight.target.position.set(curSpotX.value * 0.6, 0.6, 0)
    keyLight.target.updateMatrixWorld()
  }
  if (particleMat) {
    particleMat.uniforms.uTime.value = elapsed
    particleMat.uniforms.uAccent.value.copy(curBackdropAccent)
    particleMat.uniforms.uSpotX.value = curSpotX.value
    particleMat.uniforms.uMood.value = curMoodMix.value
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
  renderer.toneMappingExposure = 1.12

  scene = new THREE.Scene()
  scene.background = new THREE.Color('#07080e')

  camera = new THREE.PerspectiveCamera(34, 1.5, 0.1, 80)
  camera.position.set(0, 1.15, 16.5)

  envRT = buildStudioEnvironment(renderer)
  scene.environment = envRT.texture

  // Backdrop cyclorama plane
  backdropMat = createBackdropMaterial()
  const backdropGeom = new THREE.PlaneGeometry(54, 28)
  const backdropMesh = new THREE.Mesh(backdropGeom, backdropMat)
  backdropMesh.position.set(0, 1.5, -13.5)
  backdropMesh.renderOrder = -2
  scene.add(backdropMesh)
  sharedGeometries.push(backdropGeom)

  // Clean studio floor (hidden in minimalist stack mode)
  floorMat = createFloorMaterial()
  const floorGeom = new THREE.PlaneGeometry(46, 22)
  const floorMesh = new THREE.Mesh(floorGeom, floorMat)
  floorMesh.rotation.x = -Math.PI / 2
  floorMesh.position.set(0, FLOOR_Y, -1.0)
  floorMesh.visible = false
  scene.add(floorMesh)
  sharedGeometries.push(floorGeom)

  const railGeom = new THREE.BoxGeometry(16.5, 0.014, 0.03)
  railMat = new THREE.MeshBasicMaterial({ color: 0xa78bfa, transparent: true, opacity: 0.34 })
  const railMesh = new THREE.Mesh(railGeom, railMat)
  railMesh.visible = false
  scene.add(railMesh)
  sharedGeometries.push(railGeom)

  // Subtle ambient + clean studio lights (no complex particles or neon beams)
  ambientLight = new THREE.AmbientLight('#f1f5f9', 0.82)
  scene.add(ambientLight)

  keyLight = new THREE.SpotLight('#ffffff', 2.4, 42, Math.PI / 2.8, 0.65, 1.0)
  keyLight.position.set(0, 8.5, 11)
  scene.add(keyLight)
  scene.add(keyLight.target)

  rimLight = new THREE.DirectionalLight('#e2e8f0', 0.65)
  rimLight.position.set(-6, 5, -5)
  scene.add(rimLight)

  accentLight = new THREE.PointLight('#f8fafc', 2.2, 16, 1.4)
  accentLight.position.set(0, 2.2, 4.2)
  scene.add(accentLight)

  shelfGroup = new THREE.Group()
  hitGroup = new THREE.Group()
  scene.add(shelfGroup)
  scene.add(hitGroup)

  buildBooks()
  applyMoodVisuals()
  resizeRenderer()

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

function handlePointerMove(e: PointerEvent) {
  const container = containerRef.value
  if (!container) return
  const rect = container.getBoundingClientRect()
  const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1
  const ny = -(((e.clientY - rect.top) / rect.height) * 2 - 1)
  pointerNdc.set(nx, ny)
  pointerInStage = true
  pointerParallaxX = nx
  pointerParallaxY = ny
  localTiltX = THREE.MathUtils.clamp(nx * 0.85, -1, 1)
  localTiltY = THREE.MathUtils.clamp(ny * 0.85, -1, 1)

  if (isDragging) {
    const dx = e.clientX - dragStartX
    if (Math.abs(dx) > 6) dragMoved = true
    const maxScroll = getMaxScrollX()
    if (maxScroll > 0) {
      targetScrollX = THREE.MathUtils.clamp(dragStartScroll + dx * 0.022, -maxScroll, maxScroll)
    }
    return
  }

  if (webglSupported.value) updateRaycast()
}

function handlePointerDown(e: PointerEvent) {
  if (e.button !== 0) return
  isDragging = true
  dragMoved = false
  dragStartX = e.clientX
  dragStartScroll = targetScrollX
  if (containerRef.value && getMaxScrollX() > 0) {
    containerRef.value.style.cursor = 'grabbing'
  }
}

function handlePointerUp() {
  const wasClick = !dragMoved
  isDragging = false
  if (containerRef.value) {
    containerRef.value.style.cursor = hoveredIndex !== null ? 'pointer' : 'default'
  }
  if (wasClick && hoveredIndex !== null && bookRigs[hoveredIndex]) {
    emit('select', bookRigs[hoveredIndex].book, hoveredIndex)
  }
}

function handlePointerLeave() {
  pointerInStage = false
  isDragging = false
  pointerParallaxX = 0
  pointerParallaxY = 0
  localTiltX = 0
  localTiltY = 0
  setHovered(null)
}

function handleWheel(e: WheelEvent) {
  const maxScroll = getMaxScrollX()
  if (maxScroll <= 0) return
  const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY
  if (Math.abs(delta) < 1) return
  e.preventDefault()
  targetScrollX = THREE.MathUtils.clamp(targetScrollX - delta * 0.012, -maxScroll, maxScroll)
}

function focusStep(dir: -1 | 1) {
  const count = props.books.length
  if (!count) return
  const baseIdx = hoveredIndex ?? focusedIndex.value ?? Math.floor(count / 2)
  const nextIdx = (baseIdx + dir + count) % count
  if (webglSupported.value) {
    setHovered(nextIdx)
    const maxScroll = getMaxScrollX()
    if (maxScroll > 0 && bookRigs[nextIdx]) {
      const base = getBaseSlot(nextIdx, count, props.layoutMode)
      targetScrollX = THREE.MathUtils.clamp(-base.x, -maxScroll, maxScroll)
    }
  } else {
    fallbackHovered.value = nextIdx
    emit('hover-change', props.books[nextIdx], nextIdx)
    emit('accent-change', props.books[nextIdx].accent)
  }
}

function clearFocus() {
  setHovered(null)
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
  } else if (e.key === 'Enter' && hoveredIndex !== null && props.books[hoveredIndex]) {
    emit('select', props.books[hoveredIndex].book, hoveredIndex)
  }
}

function handleVisibilityChange() {
  isTabHidden = document.visibilityState === 'hidden'
}

// Fallback CSS 3D wave calculation when WebGL is unavailable
function getFallbackBookStyle(index: number) {
  const h = fallbackHovered.value
  const book = props.books[index]
  if (h === null) {
    return {
      transform: 'translate3d(0, 0, 0) rotateY(16deg) scale(1)',
      zIndex: index + 1,
      '--book-accent': book.accent,
    }
  }
  const d = Math.abs(index - h)
  const signed = Math.sign(index - h)
  const amp = WAVE_MULTIPLIERS[props.wavePreset]
  const lift = d === 0 ? -96 * amp : d === 1 ? -58 * amp : d === 2 ? -32 * amp : d === 3 ? -12 * amp : 0
  const scale = d === 0 ? 1.14 : d === 1 ? 1.05 : d === 2 ? 1.01 : 0.98
  const rotY = d === 0 ? 0 : 16 - signed * (d === 1 ? 8 : 3)
  const rotZ = d === 0 ? 0 : -signed * (d === 1 ? 3 : d === 2 ? 1.5 : 0)
  const shiftX = d === 0 ? 0 : signed * (d === 1 ? 18 : d === 2 ? 10 : 0)
  return {
    transform: `translate3d(${shiftX}px, ${lift}px, ${d === 0 ? 90 : Math.max(0, 50 - d * 18)}px) rotateY(${rotY}deg) rotateZ(${rotZ}deg) scale(${scale})`,
    zIndex: 50 - d,
    '--book-accent': book.accent,
  }
}

watch(
  () => props.books,
  () => {
    setHovered(null)
    if (webglSupported.value && scene) {
      buildBooks()
      updateCameraFraming()
    }
  },
)

watch(
  () => props.layoutMode,
  () => {
    canScrollRow.value = getMaxScrollX() > 0.05
    targetScrollX = 0
    updateCameraFraming()
  },
)

watch(
  () => props.stageMood,
  () => {
    applyMoodVisuals()
  },
)

defineExpose({ focusStep, clearFocus, canScrollRow })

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

  disposeBookRigs()
  for (const g of sharedGeometries) g.dispose()
  sharedGeometries = []
  backdropMat?.dispose()
  floorMat?.dispose()
  railMat?.dispose()
  particleMat?.dispose()
  pageEdgeTopTex?.dispose()
  pageEdgeSideTex?.dispose()
  shadowTex?.dispose()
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
    @pointermove="handlePointerMove"
    @pointerdown="handlePointerDown"
    @pointerup="handlePointerUp"
    @pointerleave="handlePointerLeave"
    @wheel="handleWheel"
  >
    <canvas v-if="webglSupported" ref="canvasRef" class="manga-shelf-3d__canvas" />

    <!-- WebGL 不可用时的 CSS 3D 优雅降级波浪书架 -->
    <div v-else class="manga-shelf-3d__fallback">
      <div class="fallback-row" @mouseleave="fallbackHovered = null; emit('hover-change', null, null)">
        <button
          v-for="(book, idx) in books"
          :key="book.id"
          type="button"
          class="fallback-book"
          :class="{ 'is-peak': fallbackHovered === idx }"
          :style="getFallbackBookStyle(idx)"
          @mouseenter="fallbackHovered = idx; emit('hover-change', book, idx); emit('accent-change', book.accent)"
          @click="emit('select', book, idx)"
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
  inline-size: 100%;
  touch-action: pan-y;
  user-select: none;
}

.manga-shelf-3d--obsidian {
  background: radial-gradient(circle at 50% 48%, #101322 0%, #06070c 100%);
}

.manga-shelf-3d--alabaster {
  background: #f6f4ee;
}

.manga-shelf-3d__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

.manga-shelf-3d__fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  block-size: 100%;
  inline-size: 100%;
  overflow-x: auto;
  padding-inline: 2rem;
  perspective: 1400px;
}

.fallback-row {
  display: flex;
  align-items: flex-end;
  padding-block: 8rem 3rem;
  transform-style: preserve-3d;
}

.fallback-book {
  position: relative;
  flex: 0 0 auto;
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 6px;
  background: #11131d;
  block-size: 210px;
  box-shadow: 0 22px 42px rgba(0, 0, 0, 0.48);
  cursor: pointer;
  inline-size: 146px;
  margin-inline: -16px;
  overflow: hidden;
  padding: 0;
  transform-origin: bottom center;
  transition:
    transform 0.42s cubic-bezier(0.22, 1, 0.36, 1),
    box-shadow 0.42s cubic-bezier(0.22, 1, 0.36, 1);
}

.fallback-book.is-peak {
  box-shadow:
    0 34px 70px rgba(0, 0, 0, 0.6),
    0 0 36px color-mix(in srgb, var(--book-accent) 60%, transparent);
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
