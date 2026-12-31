<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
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
import { createRoomEnvMap } from './shelfScene'
import {
  createBrassTexture,
  createCoverBumpTexture,
  createCoverRoughnessTexture,
  createPageBlockTextures,
  createWoodShelfTextures,
} from './shelfTextures'
import type { ShelfBookData, StageMood } from './types'

const props = withDefaults(
  defineProps<{
    books: ShelfBookData[]
    mood?: StageMood
    quality?: 'low' | 'standard' | 'high'
    focusId?: string
  }>(),
  {
    mood: 'alabaster',
    quality: 'standard',
    focusId: '',
  },
)

const emit = defineEmits<{
  (e: 'hover-change', book: ShelfBookData | null): void
  (e: 'select', book: ShelfBookData): void
}>()

// 画质档位控制 DPR、封面贴图宽度与实时阴影开关
const QUALITY_PROFILES = {
  low: { dpr: 1, coverWidth: 280, shadows: false },
  standard: { dpr: 1.5, coverWidth: 420, shadows: true },
  high: { dpr: 2, coverWidth: 580, shadows: true },
} as const

// 书店核心尺寸常量（米制，右手 Y 向上，地面 y = 0）
const WALL_Z = -3.48
const SHELF_BACK_Z = -3.38
const SHELF_DEPTH = 0.78
const SHELF_FRONT_Z = SHELF_BACK_Z + SHELF_DEPTH
const BAY_WIDTH = 3.08
const POST_THICK = 0.12
const BAY_CENTERS = [-(BAY_WIDTH + POST_THICK), 0, BAY_WIDTH + POST_THICK] as const
const TOTAL_SHELF_W = BAY_WIDTH * 3 + POST_THICK * 4
const SHELF_DECK_YS = [0.54, 1.62, 2.7] as const
const SHELF_DECK_H = 0.06

// 前景平積み（平铺陈列）岛台尺寸：高度压低以保证相机不遮挡主墙下层书架
const TABLE_X = 0
const TABLE_Z = 0.42
const TABLE_W = 3.44
const TABLE_D = 1.06
const TABLE_TOP_Y = 0.56

// 漫画单行本在书店空间中的展示尺寸（适度放大以保持远景封面可读性）
const JACKET_T = 0.004
const OBI_OFFSET = 0.006
const OBI_RATIO = 0.19

const containerRef = ref<HTMLElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)
const webglSupported = ref(true)
const fallbackHovered = ref<string | null>(null)
const fallbackFocusedId = ref('')

// ── 工具函数 ────────────────────────────────────────────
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

function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  return [canvas, canvas.getContext('2d')!]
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

// ── 程序化日式书店纹理工厂（零外部图片依赖） ─────────────
function createSignboardTexture(mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(1024, 224)
  const light = mood === 'alabaster'
  const rand = mulberry32(3101)

  const grad = ctx.createLinearGradient(0, 0, 0, 224)
  grad.addColorStop(0, light ? '#4c3222' : '#261a14')
  grad.addColorStop(1, light ? '#382419' : '#1b120e')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, 1024, 224)

  // 木纹丝络
  for (let y = 0; y < 224; y += 2) {
    ctx.fillStyle = rand() > 0.5 ? 'rgba(255,232,196,0.035)' : 'rgba(10,6,4,0.06)'
    ctx.fillRect(0, y, 1024, 1 + (rand() > 0.8 ? 1 : 0))
  }

  // 外框线与内角装饰线
  ctx.strokeStyle = light ? '#d8b47c' : '#e6b873'
  ctx.lineWidth = 4
  ctx.strokeRect(16, 16, 992, 192)
  ctx.lineWidth = 1.5
  ctx.strokeStyle = light ? 'rgba(216,180,124,0.5)' : 'rgba(230,184,115,0.5)'
  ctx.strokeRect(26, 26, 972, 172)

  // 左侧朱红印章
  ctx.fillStyle = '#b6392f'
  ctx.beginPath()
  ctx.roundRect(72, 70, 84, 84, 6)
  ctx.fill()
  ctx.strokeStyle = '#f6e7c8'
  ctx.lineWidth = 3
  ctx.strokeRect(80, 78, 68, 68)
  ctx.fillStyle = '#faf0da'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = '900 44px "Songti SC", "Noto Serif SC", "Hiragino Mincho ProN", serif'
  ctx.fillText('漫', 114, 114)

  // 主招牌标题
  ctx.fillStyle = light ? '#faf0da' : '#ffe9bc'
  ctx.font = '900 104px "Songti SC", "Noto Serif SC", "Hiragino Mincho ProN", serif'
  ctx.fillText('漫画書店', 506, 104)

  // 下方英文与副标
  ctx.fillStyle = light ? '#d8b47c' : '#e0b676'
  ctx.font = '600 22px Georgia, serif'
  ctx.fillText('MANGA  BOOKSTORE  ·  コミック専門店', 506, 172)

  // 右侧竖排标语
  ctx.fillStyle = light ? 'rgba(250,240,218,0.82)' : 'rgba(255,233,188,0.85)'
  ctx.font = '700 26px "Songti SC", "Noto Serif SC", serif'
  ;['新', '刊', '名', '作'].forEach((ch, i) => ctx.fillText(ch, 916, 62 + i * 33))

  return canvas
}

function createChochinTexture(char: string, variant: 'cream' | 'red', mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(512, 256)
  const isRed = variant === 'red'
  const base = isRed ? (mood === 'alabaster' ? '#c84a3d' : '#b7372c') : mood === 'alabaster' ? '#f7eed8' : '#ffe7b8'
  const grad = ctx.createLinearGradient(0, 0, 0, 256)
  grad.addColorStop(0, isRed ? '#8f2920' : '#d6ba88')
  grad.addColorStop(0.22, base)
  grad.addColorStop(0.55, isRed ? '#d45a4a' : '#fff5dc')
  grad.addColorStop(0.84, base)
  grad.addColorStop(1, isRed ? '#86231c' : '#d2b27d')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, 512, 256)

  // 和纸竹骨横纹
  for (let y = 26; y < 236; y += 26) {
    ctx.fillStyle = isRed ? 'rgba(40,10,8,0.22)' : 'rgba(110,82,52,0.2)'
    ctx.fillRect(0, y, 512, 2)
    ctx.fillStyle = 'rgba(255,248,230,0.14)'
    ctx.fillRect(0, y + 2, 512, 1)
  }

  // 上下漆黑灯口环
  ctx.fillStyle = '#221814'
  ctx.fillRect(0, 0, 512, 14)
  ctx.fillRect(0, 242, 512, 14)

  // 双面落款汉字（0° 与 180° 处各绘制一次）
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = isRed ? '#fff4dd' : '#261a14'
  ctx.font =
    char.length > 1 ? '900 54px "Songti SC", "Noto Serif SC", serif' : '900 108px "Songti SC", "Noto Serif SC", serif'
  for (const cx of [128, 384]) {
    if (char.length > 1) {
      ;[...char].forEach((ch, idx) => ctx.fillText(ch, cx, 92 + idx * 72))
    } else {
      ctx.fillText(char, cx, 132)
    }
  }
  return canvas
}

function createNorenTexture(chars: string[], mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(512, 320)
  const bg = mood === 'alabaster' ? '#2c4159' : '#7b2c25'
  const edge = mood === 'alabaster' ? '#1e2e40' : '#581d18'
  const rand = mulberry32(4411)

  ctx.fillStyle = bg
  ctx.fillRect(0, 0, 512, 320)

  // 棉麻织纹
  for (let i = 0; i < 320; i += 3) {
    ctx.fillStyle = rand() > 0.5 ? 'rgba(255,250,238,0.03)' : 'rgba(0,0,0,0.045)'
    ctx.fillRect(0, i, 512, 1)
  }
  ctx.fillStyle = edge
  ctx.fillRect(0, 0, 512, 24)
  ctx.fillRect(0, 304, 512, 16)

  // 顶部穿杆白线
  ctx.fillStyle = 'rgba(246,238,220,0.45)'
  ctx.fillRect(0, 30, 512, 2)

  const panelW = 512 / chars.length
  chars.forEach((ch, i) => {
    const cx = panelW * (i + 0.5)
    // 分片缝隙阴影
    if (i > 0) {
      ctx.fillStyle = '#0e0a08'
      ctx.fillRect(panelW * i - 4, 48, 8, 272)
    }
    // 传统家纹圆环 + 书法字
    ctx.strokeStyle = 'rgba(248,238,218,0.82)'
    ctx.lineWidth = 5
    ctx.beginPath()
    ctx.arc(cx, 152, 54, 0, Math.PI * 2)
    ctx.stroke()
    ctx.fillStyle = '#f8eedc'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.font = '900 66px "Songti SC", "Noto Serif SC", serif'
    ctx.fillText(ch, cx, 156)
    // 下缘米白双横线
    ctx.fillStyle = 'rgba(248,238,218,0.45)'
    ctx.fillRect(panelW * i + 20, 268, panelW - 40, 3)
  })
  return canvas
}

function createPopCardTexture(headline: string, sub: string, accent: string): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(280, 140)
  ctx.fillStyle = '#fff5cf'
  ctx.fillRect(0, 0, 280, 140)

  ctx.strokeStyle = accent
  ctx.lineWidth = 10
  ctx.strokeRect(5, 5, 270, 130)

  // 手写风角落星标三角
  ctx.fillStyle = accent
  ctx.beginPath()
  ctx.moveTo(0, 0)
  ctx.lineTo(54, 0)
  ctx.lineTo(0, 54)
  ctx.closePath()
  ctx.fill()

  ctx.fillStyle = accent
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = '900 50px "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif'
  ctx.fillText(headline, 146, 56, 224)

  ctx.fillStyle = '#2d231c'
  ctx.font = '700 22px "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif'
  ctx.fillText(sub, 146, 106, 224)
  return canvas
}

function createShojiWindowTexture(mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(512, 512)
  const light = mood === 'alabaster'
  const grad = ctx.createLinearGradient(0, 0, 0, 512)
  if (light) {
    grad.addColorStop(0, '#fff7e2')
    grad.addColorStop(0.55, '#f8e6bd')
    grad.addColorStop(1, '#e8cfa0')
  } else {
    grad.addColorStop(0, '#131d30')
    grad.addColorStop(0.6, '#1f2d47')
    grad.addColorStop(1, '#2b3145')
  }
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, 512, 512)

  const rand = mulberry32(light ? 721 : 829)
  if (light) {
    // 日间窗外暖阳竹影
    ctx.fillStyle = 'rgba(130,118,86,0.16)'
    ctx.save()
    ctx.translate(120, 512)
    ctx.rotate(-0.18)
    ctx.fillRect(0, -480, 14, 480)
    for (let i = 0; i < 6; i++) {
      ctx.beginPath()
      ctx.ellipse(26 + i * 18, -120 - i * 52, 48, 10, -0.45 + rand() * 0.4, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.restore()
  } else {
    // 夜间窗外柔焦灯火剪影
    for (let i = 0; i < 24; i++) {
      const cx = rand() * 512
      const cy = 220 + rand() * 260
      const r = 10 + rand() * 26
      const g = ctx.createRadialGradient(cx, cy, 1, cx, cy, r)
      g.addColorStop(0, rand() > 0.3 ? 'rgba(255,204,116,0.42)' : 'rgba(235,120,96,0.34)')
      g.addColorStop(1, 'rgba(255,204,116,0)')
      ctx.fillStyle = g
      ctx.fillRect(cx - r, cy - r, r * 2, r * 2)
    }
  }

  // 和纸细微纤维纹理
  for (let i = 0; i < 1600; i++) {
    ctx.fillStyle = light ? 'rgba(140,112,72,0.03)' : 'rgba(255,244,220,0.025)'
    ctx.fillRect(rand() * 512, rand() * 512, 1 + rand() * 5, 1)
  }
  return canvas
}

function createFloorPlankTexture(mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(512, 512)
  const light = mood === 'alabaster'
  const rand = mulberry32(light ? 5011 : 5023)
  const rows = 8
  const rowH = 512 / rows

  for (let r = 0; r < rows; r++) {
    const offset = (r % 2) * 128 + Math.floor(rand() * 48)
    for (let c = -1; c < 3; c++) {
      const x = c * 256 + offset
      const y = r * rowH
      const delta = (rand() - 0.5) * 18
      const base = light
        ? [174 + delta, 141 + delta * 0.85, 104 + delta * 0.7]
        : [76 + delta * 0.5, 56 + delta * 0.4, 42 + delta * 0.35]
      ctx.fillStyle = `rgb(${Math.round(base[0])},${Math.round(base[1])},${Math.round(base[2])})`
      ctx.fillRect(x, y, 256, rowH)

      // 木板拉丝
      for (let g = 0; g < 14; g++) {
        ctx.fillStyle = rand() > 0.5 ? 'rgba(255,240,215,0.04)' : 'rgba(20,12,6,0.06)'
        ctx.fillRect(x, y + rand() * rowH, 256, 1.5)
      }
      // 拼接缝
      ctx.strokeStyle = light ? 'rgba(66,44,24,0.28)' : 'rgba(12,8,5,0.52)'
      ctx.lineWidth = 2
      ctx.strokeRect(x, y, 256, rowH)
    }
  }
  return canvas
}

function createRunnerTexture(mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(512, 256)
  const light = mood === 'alabaster'
  ctx.fillStyle = light ? '#c7b892' : '#85775c'
  ctx.fillRect(0, 0, 512, 256)

  for (let y = 0; y < 256; y += 4) {
    ctx.fillStyle = y % 8 === 0 ? 'rgba(255,248,225,0.1)' : 'rgba(64,52,32,0.08)'
    ctx.fillRect(0, y, 512, 2)
  }
  for (let x = 0; x < 512; x += 24) {
    ctx.fillStyle = 'rgba(72,56,34,0.08)'
    ctx.fillRect(x, 0, 2, 256)
  }
  // 上下深蓝/朱红榻榻米滚边
  const border = light ? '#2c4159' : '#6c2a24'
  ctx.fillStyle = border
  ctx.fillRect(0, 0, 512, 18)
  ctx.fillRect(0, 238, 512, 18)
  ctx.fillStyle = '#d8bc7d'
  ctx.fillRect(0, 18, 512, 3)
  ctx.fillRect(0, 235, 512, 3)
  return canvas
}

function createPlasterWallTexture(mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(512, 512)
  const light = mood === 'alabaster'
  const rand = mulberry32(light ? 911 : 997)
  ctx.fillStyle = light ? '#e8dcc4' : '#332922'
  ctx.fillRect(0, 0, 512, 512)
  for (let i = 0; i < 36; i++) {
    const cx = rand() * 512
    const cy = rand() * 512
    const r = 40 + rand() * 120
    const g = ctx.createRadialGradient(cx, cy, 4, cx, cy, r)
    g.addColorStop(
      0,
      rand() > 0.5 ? `rgba(255,248,232,${light ? 0.06 : 0.025})` : `rgba(28,18,10,${light ? 0.035 : 0.06})`,
    )
    g.addColorStop(1, 'rgba(0,0,0,0)')
    ctx.fillStyle = g
    ctx.fillRect(cx - r, cy - r, r * 2, r * 2)
  }
  for (let i = 0; i < 3600; i++) {
    ctx.fillStyle = rand() > 0.5 ? 'rgba(255,248,230,0.03)' : 'rgba(28,18,10,0.03)'
    ctx.fillRect(rand() * 512, rand() * 512, 1.5, 1.5)
  }
  return canvas
}

function createWallPosterTexture(mood: StageMood): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(320, 448)
  const light = mood === 'alabaster'
  ctx.fillStyle = light ? '#f4e7cb' : '#2c221d'
  ctx.fillRect(0, 0, 320, 448)
  ctx.strokeStyle = '#b43c30'
  ctx.lineWidth = 8
  ctx.strokeRect(18, 18, 284, 412)

  // 旭日几何图案
  ctx.fillStyle = '#c84b3a'
  ctx.beginPath()
  ctx.arc(160, 184, 88, 0, Math.PI * 2)
  ctx.fill()

  ctx.fillStyle = light ? '#261b15' : '#f4e6ca'
  ctx.beginPath()
  ctx.moveTo(42, 304)
  ctx.lineTo(132, 206)
  ctx.lineTo(208, 272)
  ctx.lineTo(258, 224)
  ctx.lineTo(278, 304)
  ctx.closePath()
  ctx.fill()

  ctx.textAlign = 'center'
  ctx.fillStyle = light ? '#261b15' : '#f6e7c8'
  ctx.font = '900 32px "Songti SC", "Noto Serif SC", serif'
  ctx.fillText('今週の特集', 160, 356)
  ctx.fillStyle = '#b43c30'
  ctx.font = '700 20px Georgia, serif'
  ctx.fillText('CLASSIC COMICS', 160, 392)
  return canvas
}

// ── 书本陈列布局规划 ─────────────────────────────────────
type PlacementKind = 'table' | 'face' | 'spine'

interface BookSlotSpec {
  book: ShelfBookData
  index: number
  kind: PlacementKind
  w: number
  h: number
  d: number
  pos: THREE.Vector3
  rot: THREE.Euler
  stackHeight: number
}

function bookDimensions(book: ShelfBookData, index: number) {
  const seed = hashString(`${book.id}-${index}`)
  const roll = unitRand(seed + 17)
  if (roll < 0.6) {
    const h = 0.8 + unitRand(seed + 23) * 0.03
    return { w: h * 0.66, h, d: 0.088 + unitRand(seed + 37) * 0.024 }
  }
  if (roll < 0.88) {
    const h = 0.84 + unitRand(seed + 23) * 0.03
    return { w: h * 0.7, h, d: 0.098 + unitRand(seed + 37) * 0.026 }
  }
  const h = 0.89 + unitRand(seed + 23) * 0.025
  return { w: h * 0.71, h, d: 0.112 + unitRand(seed + 37) * 0.026 }
}

function planShelfLayout(books: ShelfBookData[]): BookSlotSpec[] {
  const n = books.length
  if (!n) return []
  const specs: BookSlotSpec[] = []

  // 前景平積み平台：书量 >= 5 时取前 2~4 本做堆叠展示
  const tableCount = n <= 4 ? 0 : Math.min(4, Math.max(2, Math.floor((n - 2) / 3)))
  let cursor = 0

  if (tableCount > 0) {
    const gap = Math.min(0.84, (TABLE_W - 0.54) / tableCount)
    const startX = TABLE_X - ((tableCount - 1) * gap) / 2
    for (let i = 0; i < tableCount; i++) {
      const book = books[cursor]
      const dim = bookDimensions(book, cursor)
      const stackHeight = 0.1 + (i % 2) * 0.055
      const tilt = 0.28 // 约 16° 朝向读者，既像平積み又一眼看清封面
      const cx = startX + i * gap
      specs.push({
        book,
        index: cursor,
        kind: 'table',
        ...dim,
        pos: new THREE.Vector3(
          cx,
          TABLE_TOP_Y + stackHeight + (dim.h * Math.sin(tilt)) / 2 + (dim.d * Math.cos(tilt)) / 2 + 0.004,
          TABLE_Z + 0.04 + (i % 2 ? -0.08 : 0.08),
        ),
        rot: new THREE.Euler(-Math.PI / 2 + tilt, (i - (tableCount - 1) / 2) * -0.06, 0),
        stackHeight,
      })
      cursor++
    }
  }

  const remaining = n - cursor
  // 主墙中层（黄金视线层）优先陈列完整正面封面
  const midCount = Math.min(remaining, 9)
  // 上层与下层均分剩余书目
  const afterMid = remaining - midCount
  const topCount = Math.min(afterMid, 9)
  const bottomCount = afterMid - topCount

  const symmetricBayCounts = (count: number): [number, number, number] => {
    if (count <= 3) return [0, count, 0]
    if (count === 4) return [1, 2, 1]
    if (count === 5) return [1, 3, 1]
    if (count === 6) return [2, 2, 2]
    if (count === 7) return [2, 3, 2]
    if (count === 8) return [2, 4, 2]
    return [3, 3, 3]
  }

  const placeFaceRow = (count: number, shelfY: number) => {
    if (count <= 0) return
    const bayCounts = symmetricBayCounts(count)
    for (let bay = 0; bay < 3; bay++) {
      const c = bayCounts[bay]
      if (!c) continue
      const usableW = BAY_WIDTH - 0.34
      const step = c === 1 ? 0 : Math.min(0.86, usableW / c)
      const baseX = BAY_CENTERS[bay] - ((c - 1) * step) / 2
      for (let j = 0; j < c; j++) {
        const book = books[cursor]
        const dim = bookDimensions(book, cursor)
        const tiltBack = -0.14
        const liftY = (dim.h * Math.cos(tiltBack)) / 2
        const posZ = SHELF_BACK_Z + 0.42
        specs.push({
          book,
          index: cursor,
          kind: 'face',
          ...dim,
          pos: new THREE.Vector3(baseX + j * step, shelfY + liftY + 0.008, posZ),
          rot: new THREE.Euler(tiltBack, (unitRand(hashString(book.id)) - 0.5) * 0.05, 0),
          stackHeight: 0,
        })
        cursor++
      }
    }
  }

  // 中层黄金视线行（Shelf 1）
  placeFaceRow(midCount, SHELF_DECK_YS[1])
  // 上层陈列行（Shelf 2）
  placeFaceRow(topCount, SHELF_DECK_YS[2])

  // 下层陈列行（Shelf 0）：少量书做正面面陈，书多时自动切换为日漫白脊并排陈列
  if (bottomCount > 0 && bottomCount <= 9) {
    placeFaceRow(bottomCount, SHELF_DECK_YS[0])
  } else if (bottomCount > 9) {
    const bayCounts = [0, 0, 0]
    for (let i = 0; i < bottomCount; i++) bayCounts[i % 3]++
    for (let bay = 0; bay < 3; bay++) {
      const c = bayCounts[bay]
      if (!c) continue
      const slotBooks = books.slice(cursor, cursor + c)
      const dims = slotBooks.map((b, j) => bookDimensions(b, cursor + j))
      const rawSpan = dims.reduce((acc, dm) => acc + dm.d + 0.012, 0)
      const maxSpan = BAY_WIDTH - 0.36
      const compress = rawSpan > maxSpan ? maxSpan / rawSpan : 1
      let x = BAY_CENTERS[bay] - Math.min(rawSpan, maxSpan) / 2
      slotBooks.forEach((book, j) => {
        const dim = dims[j]
        const step = (dim.d + 0.012) * compress
        specs.push({
          book,
          index: cursor,
          kind: 'spine',
          ...dim,
          pos: new THREE.Vector3(x + step / 2, SHELF_DECK_YS[0] + dim.h / 2 + 0.004, SHELF_BACK_Z + 0.38),
          rot: new THREE.Euler(0, Math.PI / 2, 0),
          stackHeight: 0,
        })
        x += step
        cursor++
      })
    }
  }

  return specs
}

// ── Three.js 实例与资源管理 ─────────────────────────────
interface BookEntry {
  spec: BookSlotSpec
  group: THREE.Group
  hitMesh: THREE.Mesh
  frontTex: THREE.CanvasTexture
  spineTex: THREE.CanvasTexture
  basePos: THREE.Vector3
  baseRot: THREE.Euler
  lift: number
  vLift: number
}

let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let roomGroup: THREE.Group | null = null
let booksGroup: THREE.Group | null = null
let hitGroup: THREE.Group | null = null
let envMapHandle: ReturnType<typeof createRoomEnvMap> | null = null
let resizeObserver: ResizeObserver | null = null
let rafId: number | null = null
let disposed = false
let isTabHidden = false
let lastFrameTime = 0
let settleTime = 0

const roomDisposables: Array<{ dispose: () => void }> = []
const bookDisposables: Array<{ dispose: () => void }> = []
const bookEntries: BookEntry[] = []
const pendingImages = new Set<HTMLImageElement>()
let coverBump: THREE.CanvasTexture | null = null
let coverRough: THREE.CanvasTexture | null = null
let pageTopSet: ReturnType<typeof createPageBlockTextures> | null = null
let pageSideSet: ReturnType<typeof createPageBlockTextures> | null = null
let hitMat: THREE.MeshBasicMaterial | null = null

// 轨道式柔和漫游视角参数（围绕书架与岛台中心轻轻转身与拉近）
const baseLook = new THREE.Vector3(0, 1.72, -1.65)
const currentLook = new THREE.Vector3(0, 1.72, -1.65)
const targetLook = new THREE.Vector3(0, 1.72, -1.65)
let yaw = 0.08
let targetYaw = 0.08
let yawVel = 0
let pitch = 0.14
let targetPitch = 0.14
let dist = 7.6
let targetDist = 7.6
let minDist = 4.2
let maxDist = 10.6

const raycaster = new THREE.Raycaster()
const pointerNdc = new THREE.Vector2(99, 99)
let pointerInside = false
let hoveredEntry: number | null = null
let activeKbIndex = 0

let isDragging = false
let activePointerId: number | null = null
let dragStartX = 0
let dragStartY = 0
let dragStartYaw = 0
let dragStartPitch = 0
let dragMoved = false

const prefersReducedMotion =
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function trackDisposable<T extends { dispose: () => void }>(item: T): T {
  roomDisposables.push(item)
  return item
}

function clearGroup(group: THREE.Group | null) {
  if (!group) return
  while (group.children.length) {
    group.remove(group.children[0])
  }
}

function disposeRoom() {
  clearGroup(roomGroup)
  while (roomDisposables.length) {
    roomDisposables.pop()?.dispose()
  }
  envMapHandle?.dispose()
  envMapHandle = null
}

function cancelPendingImages() {
  pendingImages.forEach(img => {
    img.onload = img.onerror = null
    img.removeAttribute('src')
  })
  pendingImages.clear()
}

function disposeBooks() {
  cancelPendingImages()
  setHoveredEntry(null)
  clearGroup(booksGroup)
  clearGroup(hitGroup)
  while (bookDisposables.length) {
    bookDisposables.pop()?.dispose()
  }
  bookEntries.length = 0
}

let pageSharedTop: THREE.MeshStandardMaterial | null = null
let pageSharedSide: THREE.MeshStandardMaterial | null = null
let spineSharedEdge: THREE.MeshStandardMaterial | null = null

function scheduleFrame() {
  if (rafId === null && renderer && webglSupported.value && !disposed && !isTabHidden) {
    rafId = requestAnimationFrame(renderLoop)
  }
}

function invalidate(duration = 0.85) {
  settleTime = Math.max(settleTime, prefersReducedMotion ? 0.08 : duration)
  scheduleFrame()
}

function makeCanvasTex(canvas: HTMLCanvasElement, anisotropy: number, repeatX = 1, repeatY = 1) {
  const tex = trackDisposable(new THREE.CanvasTexture(canvas))
  tex.colorSpace = THREE.SRGBColorSpace
  tex.anisotropy = anisotropy
  if (repeatX !== 1 || repeatY !== 1) {
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping
    tex.repeat.set(repeatX, repeatY)
  }
  return tex
}

function addBox(
  parent: THREE.Object3D,
  w: number,
  h: number,
  d: number,
  mat: THREE.Material,
  x: number,
  y: number,
  z: number,
  cast = false,
  receive = true,
) {
  const geom = trackDisposable(new THREE.BoxGeometry(w, h, d))
  const mesh = new THREE.Mesh(geom, mat)
  mesh.position.set(x, y, z)
  mesh.castShadow = cast
  mesh.receiveShadow = receive
  parent.add(mesh)
  return mesh
}

function buildBookstoreEnvironment() {
  if (!scene || !renderer || !roomGroup) return
  disposeRoom()
  const light = props.mood === 'alabaster'
  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)

  scene.background = new THREE.Color(light ? 0xe8dcc4 : 0x201813)
  scene.fog = new THREE.Fog(light ? 0xe8dcc4 : 0x201813, 13, 24)
  renderer.toneMappingExposure = light ? 1.02 : 0.96

  if (props.quality !== 'low') {
    envMapHandle = createRoomEnvMap(renderer, props.mood)
    scene.environment = envMapHandle.texture
  } else {
    scene.environment = null
  }

  // 共用材质
  const woodSet = trackDisposable(createWoodShelfTextures(props.mood, maxAniso))
  const woodMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      map: woodSet.map,
      bumpMap: woodSet.bumpMap,
      bumpScale: 0.012,
      roughnessMap: woodSet.roughnessMap,
      roughness: 1,
      envMapIntensity: light ? 0.3 : 0.34,
    }),
  )
  const darkWoodMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      color: light ? 0x6f4d36 : 0x3b281d,
      roughness: 0.72,
      envMapIntensity: 0.22,
    }),
  )
  const cabinetDoorMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      color: light ? 0xb8966e : 0x4b3527,
      roughness: 0.76,
      envMapIntensity: 0.18,
    }),
  )
  const brassTex = trackDisposable(createBrassTexture(props.mood, maxAniso))
  const brassMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      map: brassTex,
      roughness: 0.36,
      metalness: 0.82,
      envMapIntensity: 0.72,
    }),
  )
  const wallTex = makeCanvasTex(createPlasterWallTexture(props.mood), maxAniso, 3, 2)
  const wallMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      map: wallTex,
      roughness: 0.96,
      envMapIntensity: 0.1,
    }),
  )
  const floorTex = makeCanvasTex(createFloorPlankTexture(props.mood), maxAniso, 5, 4)
  const floorMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      map: floorTex,
      roughness: light ? 0.72 : 0.64,
      envMapIntensity: 0.2,
    }),
  )
  const ledMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      color: light ? 0xfff7e6 : 0xffe4b8,
      emissive: new THREE.Color(light ? 0xffefd0 : 0xffd28e),
      emissiveIntensity: light ? 0.45 : 1.05,
      roughness: 0.35,
    }),
  )
  // 避免额外 transmission 渲染通道开销，薄亚克力护栏使用透明低粗糙度材质即可
  const railMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      color: light ? 0xfffaf0 : 0xe8dfd0,
      roughness: 0.16,
      metalness: 0.1,
      transparent: true,
      opacity: light ? 0.28 : 0.22,
    }),
  )

  // ── 照明系统（NeutralToneMapping 忠实还原真实漫画封面） ──
  const hemi = new THREE.HemisphereLight(light ? 0xfffaf0 : 0xffe6c4, light ? 0xd0be9c : 0x3b2a20, light ? 1.15 : 0.62)
  const keyLight = new THREE.DirectionalLight(light ? 0xfff4df : 0xffe4bd, light ? 1.48 : 1.05)
  keyLight.position.set(-5.8, 6.2, 5.4)
  keyLight.castShadow = QUALITY_PROFILES[props.quality].shadows
  keyLight.shadow.mapSize.set(1024, 1024)
  Object.assign(keyLight.shadow.camera, { left: -7, right: 7, top: 6, bottom: -3, near: 1, far: 20 })
  keyLight.shadow.camera.updateProjectionMatrix()
  keyLight.shadow.bias = -0.0004
  keyLight.shadow.normalBias = 0.015
  keyLight.shadow.radius = 3.5
  trackDisposable(keyLight.shadow)

  const frontFill = new THREE.DirectionalLight(light ? 0xf7efe0 : 0xd8c6b4, light ? 0.52 : 0.46)
  frontFill.position.set(4.5, 3.6, 7.2)

  // 温暖局部聚光（让书店氛围浓郁同时不偏色遮盖封面）
  const shelfGlow = new THREE.PointLight(light ? 0xffeacc : 0xffd596, light ? 1.1 : 3.4, 14, 1.35)
  shelfGlow.position.set(0, 3.5, -1.65)
  const tableGlow = new THREE.PointLight(light ? 0xfff0d4 : 0xffdc9c, light ? 0.85 : 2.2, 9, 1.4)
  tableGlow.position.set(0, 2.75, 0.85)
  roomGroup.add(hemi, keyLight, frontFill, shelfGlow, tableGlow)

  // ── 地板、榻榻米走道垫与墙壁 ──
  addBox(roomGroup, 14, 0.08, 10, floorMat, 0, -0.04, 1.2, false, true)
  const runnerTex = makeCanvasTex(createRunnerTexture(props.mood), maxAniso, 3, 1)
  const runnerMat = trackDisposable(new THREE.MeshStandardMaterial({ map: runnerTex, roughness: 0.96 }))
  addBox(roomGroup, 9.8, 0.016, 1.18, runnerMat, 0, 0.008, -1.96, false, true)

  // 后墙、左窗墙、右门墙、踢脚线
  addBox(roomGroup, 13.6, 5.2, 0.14, wallMat, 0, 2.6, WALL_Z, false, true)
  addBox(roomGroup, 0.14, 5.2, 9.2, wallMat, -6.25, 2.6, 1.0, false, true)
  addBox(roomGroup, 0.14, 5.2, 9.2, wallMat, 6.25, 2.6, 1.0, false, true)
  addBox(roomGroup, 13.4, 0.14, 0.06, darkWoodMat, 0, 0.07, WALL_Z + 0.09)

  // 天花板木格栅梁
  addBox(roomGroup, 13.6, 0.12, 9.4, darkWoodMat, 0, 4.78, 1.0, false, false)
  for (let x = -5.6; x <= 5.6; x += 1.4) {
    addBox(roomGroup, 0.14, 0.22, 9.0, darkWoodMat, x, 4.6, 1.0, false, false)
  }

  // 顶部轨道射灯杆
  addBox(roomGroup, 9.4, 0.05, 0.06, darkWoodMat, 0, 4.22, -1.95)
  for (const sx of [-3.28, -1.1, 1.1, 3.28]) {
    addBox(roomGroup, 0.03, 0.42, 0.03, darkWoodMat, sx, 4.44, -1.95)
    const canGeom = trackDisposable(new THREE.CylinderGeometry(0.065, 0.085, 0.2, 12))
    const can = new THREE.Mesh(canGeom, darkWoodMat)
    can.position.set(sx, 4.12, -1.95)
    can.rotation.x = 0.58
    roomGroup.add(can)
    const bulbGeom = trackDisposable(new THREE.CircleGeometry(0.058, 12))
    const bulb = new THREE.Mesh(bulbGeom, ledMat)
    bulb.position.set(sx, 4.04, -2.01)
    bulb.rotation.x = -Math.PI / 2 + 0.58
    roomGroup.add(bulb)
  }

  // ── 主墙三跨木製漫画本棚 ──
  // 背板与底柜
  addBox(roomGroup, TOTAL_SHELF_W, 3.84, 0.06, woodMat, 0, 1.92, SHELF_BACK_Z - 0.03, false, true)
  addBox(
    roomGroup,
    TOTAL_SHELF_W,
    0.08,
    SHELF_DEPTH - 0.08,
    darkWoodMat,
    0,
    0.04,
    SHELF_BACK_Z + SHELF_DEPTH / 2 - 0.04,
    true,
    true,
  )
  addBox(roomGroup, TOTAL_SHELF_W, 0.4, SHELF_DEPTH, woodMat, 0, 0.28, SHELF_BACK_Z + SHELF_DEPTH / 2, true, true)

  // 下方储物柜门板与黄铜拉手
  for (const bx of BAY_CENTERS) {
    for (const side of [-1, 1]) {
      addBox(
        roomGroup,
        BAY_WIDTH / 2 - 0.06,
        0.34,
        0.025,
        cabinetDoorMat,
        bx + side * (BAY_WIDTH / 4),
        0.28,
        SHELF_FRONT_Z + 0.012,
      )
      addBox(roomGroup, 0.14, 0.022, 0.025, brassMat, bx + side * 0.16, 0.34, SHELF_FRONT_Z + 0.03)
    }
  }

  // 4 根竖向立柱
  for (let i = 0; i < 4; i++) {
    const px = -TOTAL_SHELF_W / 2 + POST_THICK / 2 + i * (BAY_WIDTH + POST_THICK)
    addBox(
      roomGroup,
      POST_THICK,
      3.82,
      SHELF_DEPTH + 0.04,
      woodMat,
      px,
      1.91,
      SHELF_BACK_Z + SHELF_DEPTH / 2 + 0.02,
      true,
      true,
    )
    // 立柱前沿细黄铜收口条
    addBox(roomGroup, 0.018, 3.3, 0.012, brassMat, px, 2.15, SHELF_FRONT_Z + 0.044)
  }

  // 三层承书层板 + 顶檐 + 隐藏灯槽 + 护书亚克力挡条
  for (const dy of SHELF_DECK_YS) {
    addBox(
      roomGroup,
      TOTAL_SHELF_W,
      SHELF_DECK_H,
      SHELF_DEPTH,
      woodMat,
      0,
      dy - SHELF_DECK_H / 2,
      SHELF_BACK_Z + SHELF_DEPTH / 2,
      true,
      true,
    )
    addBox(roomGroup, TOTAL_SHELF_W - 0.04, 0.012, 0.01, brassMat, 0, dy - SHELF_DECK_H / 2, SHELF_FRONT_Z + 0.006)
    // 每格前方轻透防滑护栏
    for (const bx of BAY_CENTERS) {
      addBox(roomGroup, BAY_WIDTH - 0.06, 0.07, 0.012, railMat, bx, dy + 0.042, SHELF_FRONT_Z - 0.06, false, false)
    }
  }
  // 顶冠层板与隐形暖白灯带
  addBox(
    roomGroup,
    TOTAL_SHELF_W + 0.16,
    0.14,
    SHELF_DEPTH + 0.14,
    darkWoodMat,
    0,
    3.82,
    SHELF_BACK_Z + SHELF_DEPTH / 2 + 0.05,
    true,
    true,
  )
  for (const ly of [SHELF_DECK_YS[1] - SHELF_DECK_H - 0.004, SHELF_DECK_YS[2] - SHELF_DECK_H - 0.004, 3.74]) {
    for (const bx of BAY_CENTERS) {
      addBox(roomGroup, BAY_WIDTH - 0.16, 0.014, 0.045, ledMat, bx, ly, SHELF_BACK_Z + SHELF_DEPTH - 0.16, false, false)
    }
  }

  // ── 顶部和风招牌「漫画書店」 ──
  const signTex = makeCanvasTex(createSignboardTexture(props.mood), maxAniso)
  const signFaceMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      map: signTex,
      roughness: 0.62,
      emissive: light ? new THREE.Color(0x000000) : new THREE.Color(0xffdfa6),
      emissiveMap: light ? null : signTex,
      emissiveIntensity: light ? 0 : 0.24,
    }),
  )
  const signGroup = new THREE.Group()
  signGroup.position.set(0, 4.18, SHELF_FRONT_Z + 0.06)
  signGroup.rotation.x = 0.07
  addBox(signGroup, 3.44, 0.72, 0.08, darkWoodMat, 0, 0, -0.04, true, false)
  const signFaceGeom = trackDisposable(new THREE.PlaneGeometry(3.34, 0.66))
  const signFace = new THREE.Mesh(signFaceGeom, signFaceMat)
  signFace.position.z = 0.004
  signGroup.add(signFace)
  // 招牌黄铜吊杆
  addBox(signGroup, 0.035, 0.48, 0.035, brassMat, -1.25, 0.56, -0.03)
  addBox(signGroup, 0.035, 0.48, 0.035, brassMat, 1.25, 0.56, -0.03)
  roomGroup.add(signGroup)

  // ── 三盏日式纸提灯（Chochin）分置两侧，不遮挡招牌 ──
  const lanterns: Array<{ x: number; y: number; z: number; char: string; variant: 'cream' | 'red'; scale: number }> = [
    { x: -3.7, y: 3.7, z: -1.65, char: '漫', variant: 'red', scale: 1 },
    { x: 3.7, y: 3.7, z: -1.65, char: '書', variant: 'cream', scale: 1 },
    { x: -2.9, y: 3.92, z: 1.0, char: '新刊', variant: 'cream', scale: 0.78 },
  ]
  for (const cfg of lanterns) {
    const tex = makeCanvasTex(createChochinTexture(cfg.char, cfg.variant, props.mood), maxAniso)
    const bulbMat = trackDisposable(
      new THREE.MeshStandardMaterial({
        map: tex,
        emissive: new THREE.Color(cfg.variant === 'red' ? 0xff7b54 : 0xffd996),
        emissiveMap: tex,
        emissiveIntensity: light ? 0.34 : 0.96,
        roughness: 0.85,
      }),
    )
    const bodyGeom = trackDisposable(new THREE.SphereGeometry(0.24 * cfg.scale, 18, 12))
    bodyGeom.scale(1, 1.22, 1)
    const body = new THREE.Mesh(bodyGeom, bulbMat)
    body.position.set(cfg.x, cfg.y, cfg.z)
    roomGroup.add(body)
    const capGeom = trackDisposable(
      new THREE.CylinderGeometry(0.11 * cfg.scale, 0.13 * cfg.scale, 0.045 * cfg.scale, 12),
    )
    const topCap = new THREE.Mesh(capGeom, darkWoodMat)
    topCap.position.set(cfg.x, cfg.y + 0.29 * cfg.scale, cfg.z)
    const botCap = new THREE.Mesh(capGeom, darkWoodMat)
    botCap.position.set(cfg.x, cfg.y - 0.29 * cfg.scale, cfg.z)
    roomGroup.add(topCap, botCap)
    addBox(
      roomGroup,
      0.015,
      4.78 - (cfg.y + 0.29 * cfg.scale),
      0.015,
      darkWoodMat,
      cfg.x,
      (4.78 + cfg.y + 0.29 * cfg.scale) / 2,
      cfg.z,
    )
  }

  // ── 书架前缘 POP 推荐卡（日系书店经典手写风格） ──
  const pops = [
    { x: BAY_CENTERS[0] + 0.82, y: SHELF_DECK_YS[1] - 0.03, text: '話題作', sub: 'PICK UP', color: '#c43b2f' },
    { x: BAY_CENTERS[1] - 0.84, y: SHELF_DECK_YS[1] - 0.03, text: '店長推', sub: 'イチオシ', color: '#b63b2b' },
    { x: BAY_CENTERS[2] - 0.72, y: SHELF_DECK_YS[2] - 0.03, text: '新刊!', sub: '入荷しました', color: '#264f78' },
  ]
  for (const p of pops) {
    const tex = makeCanvasTex(createPopCardTexture(p.text, p.sub, p.color), maxAniso)
    const mat = trackDisposable(new THREE.MeshStandardMaterial({ map: tex, roughness: 0.78 }))
    const geom = trackDisposable(new THREE.PlaneGeometry(0.4, 0.18))
    const card = new THREE.Mesh(geom, mat)
    card.position.set(p.x, p.y, SHELF_FRONT_Z + 0.018)
    card.rotation.x = -0.08
    roomGroup.add(card)
  }

  // ── 左侧障子格子窗 ──
  const shojiTex = makeCanvasTex(createShojiWindowTexture(props.mood), maxAniso)
  const shojiMat = trackDisposable(
    new THREE.MeshStandardMaterial({
      map: shojiTex,
      emissive: new THREE.Color(light ? 0xfff0c8 : 0x26395c),
      emissiveMap: shojiTex,
      emissiveIntensity: light ? 0.55 : 0.72,
      roughness: 0.9,
    }),
  )
  const winGeom = trackDisposable(new THREE.PlaneGeometry(3.3, 2.35))
  const winMesh = new THREE.Mesh(winGeom, shojiMat)
  winMesh.position.set(-6.16, 2.48, -0.2)
  winMesh.rotation.y = Math.PI / 2
  roomGroup.add(winMesh)
  // 障子窗外框与横竖木格
  addBox(roomGroup, 0.08, 0.09, 3.44, darkWoodMat, -6.14, 3.68, -0.2)
  addBox(roomGroup, 0.08, 0.09, 3.44, darkWoodMat, -6.14, 1.28, -0.2)
  for (const wz of [-1.85, -1.02, -0.2, 0.62, 1.45]) {
    addBox(roomGroup, 0.05, 2.35, 0.055, darkWoodMat, -6.13, 2.48, wz)
  }
  for (const wy of [1.86, 2.48, 3.1]) {
    addBox(roomGroup, 0.04, 0.04, 3.3, darkWoodMat, -6.13, wy, -0.2)
  }

  // ── 右侧暖簾门洞与复古海报 ──
  const alcoveMat = trackDisposable(
    new THREE.MeshStandardMaterial({ color: light ? 0x3b2e26 : 0x120d0a, roughness: 0.98 }),
  )
  const doorGeom = trackDisposable(new THREE.PlaneGeometry(1.75, 2.86))
  const doorMesh = new THREE.Mesh(doorGeom, alcoveMat)
  doorMesh.position.set(6.16, 1.43, 0.25)
  doorMesh.rotation.y = -Math.PI / 2
  roomGroup.add(doorMesh)
  addBox(roomGroup, 0.09, 2.94, 0.1, darkWoodMat, 6.13, 1.47, -0.66)
  addBox(roomGroup, 0.09, 2.94, 0.1, darkWoodMat, 6.13, 1.47, 1.16)
  addBox(roomGroup, 0.1, 0.1, 1.92, darkWoodMat, 6.13, 2.94, 0.25)
  // 暖簾竹竿与垂布
  const rodGeom = trackDisposable(new THREE.CylinderGeometry(0.025, 0.025, 2.02, 10))
  const rod = new THREE.Mesh(rodGeom, darkWoodMat)
  rod.position.set(6.05, 2.8, 0.25)
  rod.rotation.x = Math.PI / 2
  roomGroup.add(rod)
  const norenTex = makeCanvasTex(createNorenTexture(['書', '漫', '店'], props.mood), maxAniso)
  const norenMat = trackDisposable(
    new THREE.MeshStandardMaterial({ map: norenTex, roughness: 0.92, side: THREE.DoubleSide }),
  )
  const norenGeom = trackDisposable(new THREE.PlaneGeometry(1.7, 1.0))
  const norenMesh = new THREE.Mesh(norenGeom, norenMat)
  norenMesh.position.set(6.04, 2.28, 0.25)
  norenMesh.rotation.y = -Math.PI / 2
  roomGroup.add(norenMesh)

  // 右侧复古特集海报
  const posterTex = makeCanvasTex(createWallPosterTexture(props.mood), maxAniso)
  const posterMat = trackDisposable(new THREE.MeshStandardMaterial({ map: posterTex, roughness: 0.72 }))
  addBox(roomGroup, 0.04, 1.08, 0.78, darkWoodMat, 6.14, 2.24, -1.9)
  const posterGeom = trackDisposable(new THREE.PlaneGeometry(0.68, 0.96))
  const poster = new THREE.Mesh(posterGeom, posterMat)
  poster.position.set(6.115, 2.24, -1.9)
  poster.rotation.y = -Math.PI / 2
  roomGroup.add(poster)

  // ── 前景低矮平積み岛台（平铺新刊展示台） ──
  addBox(roomGroup, TABLE_W, 0.07, TABLE_D, woodMat, TABLE_X, TABLE_TOP_Y - 0.035, TABLE_Z, true, true)
  addBox(roomGroup, TABLE_W - 0.14, 0.035, TABLE_D - 0.14, woodMat, TABLE_X, 0.18, TABLE_Z, true, true)
  // 桌沿黄铜饰线与围边
  addBox(roomGroup, TABLE_W + 0.02, 0.018, 0.012, brassMat, TABLE_X, TABLE_TOP_Y - 0.035, TABLE_Z + TABLE_D / 2 + 0.004)
  for (const lx of [-TABLE_W / 2 + 0.18, TABLE_W / 2 - 0.18]) {
    for (const lz of [-TABLE_D / 2 + 0.14, TABLE_D / 2 - 0.14]) {
      addBox(
        roomGroup,
        0.09,
        TABLE_TOP_Y - 0.07,
        0.09,
        darkWoodMat,
        TABLE_X + lx,
        (TABLE_TOP_Y - 0.07) / 2,
        TABLE_Z + lz,
        true,
        true,
      )
    }
  }
  // 岛台左下角立式小木牌「平積み」
  const tablePopTex = makeCanvasTex(createPopCardTexture('平積み', '話題の新刊', '#b6392f'), maxAniso)
  const tablePopMat = trackDisposable(new THREE.MeshStandardMaterial({ map: tablePopTex, roughness: 0.78 }))
  addBox(
    roomGroup,
    0.44,
    0.24,
    0.025,
    darkWoodMat,
    TABLE_X - TABLE_W / 2 + 0.34,
    TABLE_TOP_Y + 0.11,
    TABLE_Z + TABLE_D / 2 - 0.12,
  )
  const tpGeom = trackDisposable(new THREE.PlaneGeometry(0.4, 0.2))
  const tpMesh = new THREE.Mesh(tpGeom, tablePopMat)
  tpMesh.position.set(TABLE_X - TABLE_W / 2 + 0.34, TABLE_TOP_Y + 0.11, TABLE_Z + TABLE_D / 2 - 0.104)
  roomGroup.add(tpMesh)

  // ── 氛围装饰道具（不可点击，低饱和以免抢走真实漫画视觉焦点） ──
  // 右侧小木脚踏凳
  addBox(roomGroup, 0.56, 0.045, 0.36, woodMat, 5.45, 0.42, -2.55, true, true)
  for (const sx of [-0.21, 0.21]) {
    addBox(roomGroup, 0.055, 0.4, 0.3, darkWoodMat, 5.45 + sx, 0.2, -2.55, true, true)
  }
  // 左侧陶盆室内绿植（靠近窗边增加生机）
  const potMat = trackDisposable(
    new THREE.MeshStandardMaterial({ color: light ? 0xb67b56 : 0x704a36, roughness: 0.85 }),
  )
  const potGeom = trackDisposable(new THREE.CylinderGeometry(0.22, 0.16, 0.36, 12))
  const pot = new THREE.Mesh(potGeom, potMat)
  pot.position.set(-5.42, 0.18, -2.18)
  pot.castShadow = true
  roomGroup.add(pot)
  const leafMat = trackDisposable(
    new THREE.MeshStandardMaterial({ color: light ? 0x4b6e4e : 0x314d38, roughness: 0.82 }),
  )
  for (let i = 0; i < 6; i++) {
    const angle = (i / 6) * Math.PI * 2 + 0.3
    const stemH = 0.55 + (i % 3) * 0.18
    const stemGeom = trackDisposable(new THREE.CylinderGeometry(0.012, 0.018, stemH, 6))
    const stem = new THREE.Mesh(stemGeom, leafMat)
    stem.position.set(-5.42 + Math.cos(angle) * 0.06, 0.36 + stemH / 2, -2.18 + Math.sin(angle) * 0.06)
    stem.rotation.z = Math.cos(angle) * 0.18
    stem.rotation.x = Math.sin(angle) * 0.18
    roomGroup.add(stem)
    const leafGeom = trackDisposable(new THREE.SphereGeometry(0.11, 8, 6))
    leafGeom.scale(0.65, 0.2, 1.4)
    const leaf = new THREE.Mesh(leafGeom, leafMat)
    leaf.position.set(-5.42 + Math.cos(angle) * 0.16, 0.36 + stemH * 0.96, -2.18 + Math.sin(angle) * 0.16)
    leaf.rotation.y = angle
    roomGroup.add(leaf)
  }

  // 岛台下层收纳的牛皮纸新刊库存捆
  const bundleMat = trackDisposable(
    new THREE.MeshStandardMaterial({ color: light ? 0xc2ab88 : 0x7a654b, roughness: 0.9 }),
  )
  addBox(roomGroup, 0.56, 0.22, 0.42, bundleMat, -0.95, 0.31, TABLE_Z, true, true)
  addBox(roomGroup, 0.56, 0.16, 0.42, bundleMat, -0.22, 0.28, TABLE_Z + 0.04, true, true)
  addBox(roomGroup, 0.56, 0.24, 0.42, bundleMat, 0.85, 0.32, TABLE_Z - 0.04, true, true)

  invalidate()
}

function buildBooks() {
  if (!booksGroup || !hitGroup || !renderer) return
  disposeBooks()
  if (!props.books.length) {
    invalidate()
    return
  }

  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1)
  coverBump ??= createCoverBumpTexture()
  coverRough ??= createCoverRoughnessTexture()
  pageTopSet ??= createPageBlockTextures(true)
  pageSideSet ??= createPageBlockTextures(false)
  hitMat ??= new THREE.MeshBasicMaterial({ visible: false })
  pageSharedTop ??= new THREE.MeshStandardMaterial({
    map: pageTopSet.map,
    bumpMap: pageTopSet.bumpMap,
    bumpScale: 0.005,
    roughness: 0.94,
    envMapIntensity: 0.08,
  })
  pageSharedSide ??= new THREE.MeshStandardMaterial({
    map: pageSideSet.map,
    bumpMap: pageSideSet.bumpMap,
    bumpScale: 0.005,
    roughness: 0.94,
    envMapIntensity: 0.08,
  })
  spineSharedEdge ??= new THREE.MeshStandardMaterial({
    color: 0xf4f2ec,
    roughness: 0.56,
    envMapIntensity: 0.2,
  })

  const specs = planShelfLayout(props.books)
  const coverW = QUALITY_PROFILES[props.quality].coverWidth

  for (const spec of specs) {
    const { book, w, h, d } = spec
    const group = new THREE.Group()
    group.position.copy(spec.pos)
    group.rotation.copy(spec.rot)

    // 平積み底座书堆（仅岛台陈列书籍配备，还原日本书店成摞新刊效果）
    if (spec.kind === 'table' && spec.stackHeight > 0) {
      const stackGeom = new THREE.BoxGeometry(w, spec.stackHeight, h * 0.96)
      const stackMat = new THREE.MeshStandardMaterial({
        color: 0xe6dcc5,
        roughness: 0.94,
        envMapIntensity: 0.08,
      })
      bookDisposables.push(stackGeom, stackMat)
      const baseStack = new THREE.Mesh(stackGeom, [
        pageSharedSide,
        pageSharedSide,
        stackMat,
        stackMat,
        pageSharedSide,
        pageSharedSide,
      ])
      baseStack.position.set(spec.pos.x, TABLE_TOP_Y + spec.stackHeight / 2, spec.pos.z)
      baseStack.rotation.y = spec.rot.y
      baseStack.castShadow = true
      baseStack.receiveShadow = true
      booksGroup.add(baseStack)
    }

    const frontCanvas = generateFrontCoverCanvas(book, coverW)
    const frontTex = new THREE.CanvasTexture(frontCanvas)
    frontTex.colorSpace = THREE.SRGBColorSpace
    frontTex.anisotropy = maxAniso

    const spineCanvas = generateSpineCanvas(book)
    const spineTex = new THREE.CanvasTexture(spineCanvas)
    spineTex.colorSpace = THREE.SRGBColorSpace
    spineTex.anisotropy = maxAniso

    const edgeMat = new THREE.MeshStandardMaterial({ color: book.bgPrimary, roughness: 0.56, envMapIntensity: 0.2 })
    const frontMat = new THREE.MeshStandardMaterial({
      map: frontTex,
      bumpMap: coverBump,
      bumpScale: 0.005,
      roughnessMap: coverRough,
      roughness: 1,
      envMapIntensity: 0.24,
    })
    const spineMat = new THREE.MeshStandardMaterial({
      map: spineTex,
      roughnessMap: coverRough,
      roughness: 1,
      envMapIntensity: 0.26,
    })

    // 前后护封 + 书脊 + 再生纸芯
    const boardGeom = new RoundedBoxGeometry(w, h, JACKET_T, 1, JACKET_T * 0.45)
    const frontMesh = new THREE.Mesh(boardGeom, [edgeMat, edgeMat, edgeMat, edgeMat, frontMat, edgeMat])
    frontMesh.position.z = d / 2 - JACKET_T / 2
    frontMesh.castShadow = true
    frontMesh.receiveShadow = true
    group.add(frontMesh)

    const backMesh = new THREE.Mesh(boardGeom, edgeMat)
    backMesh.position.z = -(d / 2 - JACKET_T / 2)
    backMesh.castShadow = true
    backMesh.receiveShadow = true
    group.add(backMesh)

    const spineGeom = new RoundedBoxGeometry(0.01, h, d + 0.001, 1, 0.003)
    const spineMesh = new THREE.Mesh(spineGeom, [
      spineSharedEdge,
      spineMat,
      spineSharedEdge,
      spineSharedEdge,
      spineSharedEdge,
      spineSharedEdge,
    ])
    spineMesh.position.x = -w / 2 + 0.004
    spineMesh.castShadow = true
    spineMesh.receiveShadow = true
    group.add(spineMesh)

    const pageGeom = new THREE.BoxGeometry(w - JACKET_T * 2, h - 0.004, d - JACKET_T * 2)
    const pageMesh = new THREE.Mesh(pageGeom, [
      pageSharedSide,
      pageSharedSide,
      pageSharedTop,
      pageSharedTop,
      pageSharedSide,
      pageSharedSide,
    ])
    pageMesh.receiveShadow = true
    group.add(pageMesh)
    bookDisposables.push(frontTex, spineTex, edgeMat, frontMat, spineMat, boardGeom, spineGeom, pageGeom)

    // 未读新书保留日式腰封（帯），提升真实漫画店辨识度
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

      const obiEdgeMat = new THREE.MeshStandardMaterial({ color: obiPal.bg, roughness: 0.86, envMapIntensity: 0.1 })
      const obiFrontMat = new THREE.MeshStandardMaterial({ map: obiFrontTex, roughness: 0.86, envMapIntensity: 0.12 })
      const obiSpineMat = new THREE.MeshStandardMaterial({ map: obiSpineTex, roughness: 0.86, envMapIntensity: 0.12 })
      const obiBackMat = new THREE.MeshStandardMaterial({ map: obiBackTex, roughness: 0.86, envMapIntensity: 0.12 })
      const obiGeom = new RoundedBoxGeometry(w + OBI_OFFSET * 2, obiH, d + OBI_OFFSET * 2, 1, 0.003)
      const obiMesh = new THREE.Mesh(obiGeom, [
        obiEdgeMat,
        obiSpineMat,
        obiEdgeMat,
        obiEdgeMat,
        obiFrontMat,
        obiBackMat,
      ])
      obiMesh.position.y = -h / 2 + obiH / 2 + 0.002
      group.add(obiMesh)
      bookDisposables.push(
        obiFrontTex,
        obiSpineTex,
        obiBackTex,
        obiEdgeMat,
        obiFrontMat,
        obiSpineMat,
        obiBackMat,
        obiGeom,
      )
    }

    booksGroup.add(group)

    // 固定点击碰撞体，防止悬停动画引起射线抖动
    const hitGeom = new THREE.BoxGeometry(w + 0.03, h + 0.03, Math.max(d + 0.06, 0.12))
    bookDisposables.push(hitGeom)
    const hitMesh = new THREE.Mesh(hitGeom, hitMat)
    hitMesh.position.copy(spec.pos)
    hitMesh.rotation.copy(spec.rot)
    hitMesh.userData.entryIndex = bookEntries.length
    hitGroup.add(hitMesh)

    const entryIndex = bookEntries.length
    bookEntries.push({
      spec,
      group,
      hitMesh,
      frontTex,
      spineTex,
      basePos: spec.pos.clone(),
      baseRot: spec.rot.clone(),
      lift: 0,
      vLift: 0,
    })

    // 异步替换真实封面原图（保持原图色彩，不做滤镜）
    if (book.coverUrl) {
      const img = new Image()
      img.crossOrigin = 'anonymous'
      img.decoding = 'async'
      pendingImages.add(img)
      const finish = () => {
        if (!pendingImages.has(img)) return
        pendingImages.delete(img)
        if (img.naturalWidth && bookEntries[entryIndex]?.frontTex === frontTex) {
          drawRealImageOnFrontCover(frontTex.image, img)
          frontTex.needsUpdate = true
          drawRealImageOnSpine(spineTex.image, img)
          spineTex.needsUpdate = true
          invalidate(0.2)
        }
      }
      img.onload = img.onerror = finish
      img.src = book.coverUrl
    }
  }

  invalidate()
}

function updateResponsiveFraming() {
  const container = containerRef.value
  if (!container || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  const aspect = w / h
  camera.aspect = aspect
  // 竖屏手机自动加大视距与视角，确保书店招牌与核心展架完整入框
  if (aspect < 0.78) {
    camera.fov = 54
    dist = targetDist = 9.4
    minDist = 5.2
    maxDist = 11.4
  } else if (aspect < 1.15) {
    camera.fov = 48
    dist = targetDist = 8.4
    minDist = 4.6
    maxDist = 10.8
  } else {
    camera.fov = 42
    dist = targetDist = 7.45
    minDist = 4.0
    maxDist = 10.2
  }
  camera.updateProjectionMatrix()
  invalidate(0.2)
}

function resizeRenderer() {
  const container = containerRef.value
  if (!container || !renderer || !camera) return
  const w = Math.max(container.clientWidth, 1)
  const h = Math.max(container.clientHeight, 1)
  const dpr = Math.min(window.devicePixelRatio || 1, QUALITY_PROFILES[props.quality].dpr)
  renderer.setPixelRatio(dpr)
  renderer.setSize(w, h, false)
  updateResponsiveFraming()
}

function setHoveredEntry(index: number | null) {
  if (hoveredEntry === index) return
  hoveredEntry = index
  if (containerRef.value) {
    containerRef.value.style.cursor = isDragging ? 'grabbing' : index !== null ? 'pointer' : 'grab'
  }
  if (index !== null && bookEntries[index]) {
    activeKbIndex = index
    emit('hover-change', bookEntries[index].spec.book)
  } else {
    emit('hover-change', null)
  }
  invalidate()
}

function updateRaycast() {
  if (!camera || !hitGroup || !pointerInside || isDragging) return
  raycaster.setFromCamera(pointerNdc, camera)
  const hits = raycaster.intersectObjects(hitGroup.children, false)
  if (hits.length > 0) {
    const idx = Number(hits[0].object.userData.entryIndex)
    if (Number.isInteger(idx) && idx >= 0 && idx < bookEntries.length) {
      setHoveredEntry(idx)
      return
    }
  }
  setHoveredEntry(null)
}

function focusOnId(id?: string) {
  if (!id) {
    targetLook.copy(baseLook)
    invalidate()
    return
  }
  if (!webglSupported.value) {
    fallbackFocusedId.value = id
    const el = containerRef.value?.querySelector<HTMLElement>(`[data-book-id="${id}"]`)
    el?.scrollIntoView?.({ block: 'nearest', inline: 'center', behavior: 'smooth' })
    return
  }
  const idx = bookEntries.findIndex(e => e.spec.book.id === id)
  if (idx < 0) return
  const entry = bookEntries[idx]
  activeKbIndex = idx
  targetYaw = THREE.MathUtils.clamp(entry.basePos.x * 0.085, -0.5, 0.5)
  targetLook.set(entry.basePos.x * 0.25, THREE.MathUtils.clamp(entry.basePos.y * 0.45 + 0.9, 1.35, 2.25), baseLook.z)
  invalidate()
}

function renderLoop(now: number) {
  rafId = null
  if (disposed || isTabHidden || !renderer || !scene || !camera) return
  const rawDt = lastFrameTime ? (now - lastFrameTime) / 1000 : 0.016
  lastFrameTime = now
  const dt = Math.min(Math.max(rawDt, 0.001), 0.05)
  settleTime -= dt

  if (!isDragging && Math.abs(yawVel) > 0.001) {
    targetYaw = THREE.MathUtils.clamp(targetYaw + yawVel * dt, -0.58, 0.58)
    yawVel *= Math.exp(-4.5 * dt)
    if (Math.abs(yawVel) < 0.002) yawVel = 0
    invalidate(0.35)
  }

  const ease = prefersReducedMotion ? 1 : 1 - Math.exp(-9 * dt)
  yaw = THREE.MathUtils.lerp(yaw, targetYaw, ease)
  pitch = THREE.MathUtils.lerp(pitch, targetPitch, ease)
  dist = THREE.MathUtils.lerp(dist, targetDist, ease)
  currentLook.lerp(targetLook, ease)

  // 以店面中心为基准做克制弧形观察，防止穿墙
  const camX = currentLook.x + Math.sin(yaw) * Math.cos(pitch) * dist
  const camY = THREE.MathUtils.clamp(currentLook.y + Math.sin(pitch) * dist, 1.05, 3.85)
  const camZ = THREE.MathUtils.clamp(currentLook.z + Math.cos(yaw) * Math.cos(pitch) * dist, 1.2, 7.6)
  camera.position.set(camX, camY, camZ)
  camera.lookAt(currentLook)
  camera.updateMatrixWorld()

  if (pointerInside && !isDragging) updateRaycast()

  // 悬停或焦点书目轻微抽起迎向读者
  let animatingBooks = false
  for (let i = 0; i < bookEntries.length; i++) {
    const entry = bookEntries[i]
    const active = hoveredEntry === i
    const targetLift = active ? 1 : 0
    if (prefersReducedMotion) {
      entry.lift = targetLift
      entry.vLift = 0
    } else {
      ;[entry.lift, entry.vLift] = stepSpring(entry.lift, entry.vLift, targetLift, 190, 22, dt)
    }
    if (Math.abs(entry.lift - targetLift) > 0.002 || Math.abs(entry.vLift) > 0.002) animatingBooks = true

    const k = entry.lift
    if (entry.spec.kind === 'table') {
      entry.group.position.set(entry.basePos.x, entry.basePos.y + k * 0.14, entry.basePos.z + k * 0.1)
      entry.group.rotation.set(entry.baseRot.x + k * 0.24, entry.baseRot.y, entry.baseRot.z)
    } else if (entry.spec.kind === 'spine') {
      entry.group.position.set(entry.basePos.x, entry.basePos.y + k * 0.06, entry.basePos.z + k * 0.34)
      entry.group.rotation.set(entry.baseRot.x, THREE.MathUtils.lerp(entry.baseRot.y, 0, k * 0.85), entry.baseRot.z)
    } else {
      entry.group.position.set(entry.basePos.x, entry.basePos.y + k * 0.07, entry.basePos.z + k * 0.28)
      entry.group.rotation.set(entry.baseRot.x + k * 0.08, entry.baseRot.y, entry.baseRot.z)
    }
  }

  renderer.render(scene, camera)
  const cameraMoving =
    Math.abs(yaw - targetYaw) > 0.001 ||
    Math.abs(pitch - targetPitch) > 0.001 ||
    Math.abs(dist - targetDist) > 0.005 ||
    currentLook.distanceToSquared(targetLook) > 0.0001
  if (settleTime > 0 || animatingBooks || cameraMoving || Math.abs(yawVel) > 0.001) {
    scheduleFrame()
  } else {
    lastFrameTime = 0
  }
}

function initScene() {
  const canvas = canvasRef.value
  const container = containerRef.value
  if (!canvas || !container) return

  try {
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
  renderer.toneMapping = THREE.NeutralToneMapping
  renderer.shadowMap.enabled = QUALITY_PROFILES[props.quality].shadows
  renderer.shadowMap.type = THREE.PCFShadowMap

  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(42, 1, 0.1, 45)
  roomGroup = new THREE.Group()
  booksGroup = new THREE.Group()
  hitGroup = new THREE.Group()
  scene.add(roomGroup, booksGroup, hitGroup)

  buildBookstoreEnvironment()
  resizeRenderer()
  buildBooks()
  if (props.focusId) focusOnId(props.focusId)

  canvas.addEventListener('webglcontextlost', handleContextLost, false)
  resizeObserver = new ResizeObserver(() => resizeRenderer())
  resizeObserver.observe(container)
  invalidate()
}

function handleContextLost(event: Event) {
  event.preventDefault()
  webglSupported.value = false
  disposeBooks()
  disposeRoom()
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

function handlePointerDown(e: PointerEvent) {
  if (!webglSupported.value || isDragging || (e.button !== 0 && e.pointerType === 'mouse')) return
  handlePointerMove(e)
  isDragging = true
  activePointerId = e.pointerId
  dragMoved = false
  dragStartX = e.clientX
  dragStartY = e.clientY
  dragStartYaw = targetYaw
  dragStartPitch = targetPitch
  yawVel = 0
  containerRef.value?.setPointerCapture?.(e.pointerId)
  if (containerRef.value) containerRef.value.style.cursor = 'grabbing'
}

function handlePointerMove(e: PointerEvent) {
  if (!webglSupported.value || (isDragging && e.pointerId !== activePointerId)) return
  const container = containerRef.value
  if (!container) return
  const rect = container.getBoundingClientRect()
  pointerNdc.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -(((e.clientY - rect.top) / rect.height) * 2 - 1))
  pointerInside = true

  if (isDragging && activePointerId === e.pointerId) {
    const dx = e.clientX - dragStartX
    const dy = e.clientY - dragStartY
    if (Math.hypot(dx, dy) > 5) {
      if (!dragMoved) {
        dragMoved = true
        setHoveredEntry(null)
      }
      const nextYaw = THREE.MathUtils.clamp(dragStartYaw - dx * 0.0038, -0.58, 0.58)
      yawVel = (nextYaw - targetYaw) * 8
      targetYaw = nextYaw
      targetPitch = THREE.MathUtils.clamp(dragStartPitch + dy * 0.0024, -0.02, 0.34)
      invalidate(0.45)
    }
    return
  }
  updateRaycast()
}

function handlePointerUp(e: PointerEvent) {
  if (!isDragging || (activePointerId !== null && e.pointerId !== activePointerId)) return
  const wasClick = !dragMoved && e.type !== 'pointercancel'
  isDragging = false
  try {
    containerRef.value?.releasePointerCapture?.(e.pointerId)
  } catch {
    // 指针捕获可能已被系统释放
  }
  activePointerId = null
  if (wasClick && webglSupported.value) {
    updateRaycast()
    if (hoveredEntry !== null && bookEntries[hoveredEntry]) {
      emit('select', bookEntries[hoveredEntry].spec.book)
    }
  }
  if (containerRef.value) {
    containerRef.value.style.cursor = hoveredEntry !== null ? 'pointer' : 'grab'
  }
  invalidate()
}

function handlePointerLeave() {
  pointerInside = false
  if (!isDragging) setHoveredEntry(null)
}

function handleWheel(e: WheelEvent) {
  if (!webglSupported.value || e.ctrlKey) return
  if (Math.abs(e.deltaY) < 1) return
  e.preventDefault()
  targetDist = THREE.MathUtils.clamp(targetDist + e.deltaY * 0.0052, minDist, maxDist)
  invalidate(0.45)
}

function handleKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented || e.altKey || e.metaKey || e.ctrlKey) return
  if (
    e.target instanceof HTMLElement &&
    (e.target.isContentEditable || e.target.closest('input,textarea,select,[role="slider"]'))
  )
    return
  if (!webglSupported.value || !bookEntries.length) return
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault()
    const dir = e.key === 'ArrowRight' ? 1 : -1
    const base = hoveredEntry ?? activeKbIndex
    const next = (base + dir + bookEntries.length) % bookEntries.length
    setHoveredEntry(next)
    focusOnId(bookEntries[next].spec.book.id)
  } else if (e.key === 'Enter' && hoveredEntry !== null && bookEntries[hoveredEntry]) {
    emit('select', bookEntries[hoveredEntry].spec.book)
  }
}

function handleVisibilityChange() {
  isTabHidden = document.visibilityState === 'hidden'
  if (!isTabHidden) invalidate()
}

// ── WebGL 不可用时的日式书店 CSS 降级陈列 ────────────────
const fallbackShelves = computed(() => {
  const rows: ShelfBookData[][] = []
  const chunk = props.books.length > 14 ? 8 : 6
  for (let i = 0; i < props.books.length; i += chunk) {
    rows.push(props.books.slice(i, i + chunk))
  }
  return rows
})

const vFallbackCover = {
  mounted(canvas: HTMLCanvasElement, { value: book }: { value: ShelfBookData }) {
    const art = generateFrontCoverCanvas(book, 220)
    canvas.width = art.width
    canvas.height = art.height
    canvas.getContext('2d')?.drawImage(art, 0, 0)
  },
}

function onFallbackHover(book: ShelfBookData | null) {
  fallbackHovered.value = book?.id ?? null
  emit('hover-change', book)
}

watch(
  () => props.books,
  () => {
    if (webglSupported.value && booksGroup) {
      buildBooks()
      if (props.focusId) focusOnId(props.focusId)
    }
  },
)

watch([() => props.mood, () => props.quality], () => {
  if (!webglSupported.value || !renderer || !scene) return
  renderer.shadowMap.enabled = QUALITY_PROFILES[props.quality].shadows
  buildBookstoreEnvironment()
  resizeRenderer()
  buildBooks()
})

watch(
  () => props.focusId,
  id => focusOnId(id),
)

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

  disposeBooks()
  disposeRoom()
  coverBump?.dispose()
  coverRough?.dispose()
  pageTopSet?.dispose()
  pageSideSet?.dispose()
  pageSharedTop?.dispose()
  pageSharedSide?.dispose()
  spineSharedEdge?.dispose()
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
    class="bookstore-stage"
    :class="[`bookstore-stage--${mood}`, { 'is-fallback': !webglSupported }]"
    @pointerdown="handlePointerDown"
    @pointermove="handlePointerMove"
    @pointerup="handlePointerUp"
    @pointercancel="handlePointerUp"
    @pointerleave="handlePointerLeave"
    @wheel="handleWheel"
  >
    <canvas v-if="webglSupported" ref="canvasRef" class="bookstore-stage__canvas" />

    <!-- WebGL 不可用时的日式漫画店 CSS 降级货架 -->
    <div v-else class="bookstore-fallback">
      <div class="bookstore-fallback__header" aria-hidden="true">
        <span class="lantern">漫</span>
        <div class="signboard">
          <span class="signboard__seal">漫</span>
          <span class="signboard__title">漫画書店</span>
          <span class="signboard__sub">新刊 · 名作</span>
        </div>
        <span class="lantern lantern--cream">書</span>
      </div>

      <div class="bookstore-fallback__shelves">
        <div v-for="(row, rowIdx) in fallbackShelves" :key="rowIdx" class="shelf-bay">
          <div class="shelf-bay__books">
            <button
              v-for="book in row"
              :key="book.id"
              :data-book-id="book.id"
              type="button"
              class="shop-book"
              :class="{
                'is-active': fallbackHovered === book.id || fallbackFocusedId === book.id,
              }"
              :aria-label="`${book.title} · ${book.volumeLabel}`"
              @mouseenter="onFallbackHover(book)"
              @focus="onFallbackHover(book)"
              @mouseleave="onFallbackHover(null)"
              @blur="onFallbackHover(null)"
              @click="emit('select', book)"
            >
              <img v-if="book.coverUrl" :src="book.coverUrl" :alt="book.title" loading="lazy" draggable="false" />
              <canvas v-else v-fallback-cover="book" />
              <span
                v-if="isUnreadBook(book)"
                class="shop-book__obi"
                :style="{ background: getObiPalette(book).bg, color: getObiPalette(book).fg }"
              >
                新刊 · {{ book.volumeLabel }}
              </span>
            </button>
          </div>
          <div class="shelf-bay__plank" aria-hidden="true">
            <span class="pop-tag">{{ rowIdx === 0 ? '店長推' : rowIdx === 1 ? '話題作' : '新刊!' }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.bookstore-stage {
  position: relative;
  overflow: hidden;
  block-size: 100%;
  cursor: grab;
  inline-size: 100%;
  touch-action: pan-y;
  user-select: none;
  background: #e8dcc4;
}

.bookstore-stage--obsidian {
  background: #201813;
}

.bookstore-stage__canvas {
  display: block;
  block-size: 100%;
  inline-size: 100%;
}

.is-fallback {
  cursor: default;
  touch-action: auto;
}

.bookstore-fallback {
  --wood: #b9936a;
  --wood-dark: #4f3523;
  --wall: #ede0c6;
  --sign-bg: #3e281c;
  --sign-ink: #faf0da;

  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  block-size: 100%;
  overflow-y: auto;
  padding: 6.5rem clamp(1rem, 4vw, 3.5rem) 7.5rem;
  background: radial-gradient(ellipse at 18% 12%, rgba(255, 245, 212, 0.55), transparent 52%), var(--wall);
}

.bookstore-stage--obsidian .bookstore-fallback {
  --wood: #593e2d;
  --wood-dark: #281b14;
  --wall: #241b15;
  --sign-bg: #1e140f;
  --sign-ink: #ffe7b8;
  background: radial-gradient(ellipse at 50% 8%, rgba(255, 200, 120, 0.16), transparent 58%), var(--wall);
}

.bookstore-fallback__header {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: clamp(0.75rem, 3vw, 2.25rem);
}

.signboard {
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.65rem 1.5rem;
  border-radius: 6px;
  background: var(--sign-bg);
  color: var(--sign-ink);
  border: 2px solid #d8b47c;
  box-shadow: 0 10px 24px rgba(18, 10, 6, 0.28);
}

.signboard__seal {
  display: inline-grid;
  place-items: center;
  inline-size: 2rem;
  block-size: 2rem;
  border-radius: 4px;
  background: #b6392f;
  color: #faf0da;
  font-weight: 900;
}

.signboard__title {
  font-family: 'Songti SC', 'Noto Serif SC', Georgia, serif;
  font-size: clamp(1.25rem, 2.8vw, 1.85rem);
  font-weight: 900;
  letter-spacing: 0.18em;
}

.signboard__sub {
  font-size: var(--mp-text-caption, 0.75rem);
  color: #d8b47c;
  letter-spacing: 0.1em;
}

.lantern {
  display: grid;
  place-items: center;
  inline-size: 2.6rem;
  block-size: 3.1rem;
  border-radius: 46%;
  background: radial-gradient(circle at 45% 40%, #e16454, #9f2d23);
  color: #fff5df;
  font-family: 'Songti SC', 'Noto Serif SC', serif;
  font-weight: 900;
  font-size: 1.15rem;
  border-block: 4px solid #241814;
  box-shadow: 0 6px 18px rgba(182, 57, 47, 0.34);
}

.lantern--cream {
  background: radial-gradient(circle at 45% 40%, #fff7df, #d7bc8c);
  color: #2c1e16;
  box-shadow: 0 6px 18px rgba(214, 174, 102, 0.32);
}

.bookstore-fallback__shelves {
  display: flex;
  flex-direction: column;
  gap: 1.75rem;
  max-inline-size: 72rem;
  inline-size: 100%;
  margin-inline: auto;
}

.shelf-bay__books {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: 1rem;
  padding-inline: 0.75rem;
  align-items: end;
}

.shop-book {
  position: relative;
  display: block;
  inline-size: 100%;
  aspect-ratio: 600 / 860;
  padding: 0;
  border: 0;
  border-radius: 3px;
  overflow: hidden;
  background: #f4e9cf;
  cursor: pointer;
  box-shadow: 0 8px 18px rgba(20, 12, 6, 0.28);
  transition:
    transform 0.2s ease,
    box-shadow 0.2s ease;
}

.shop-book:hover,
.shop-book.is-active,
.shop-book:focus-visible {
  transform: translateY(-10px) scale(1.03);
  box-shadow: 0 16px 28px rgba(20, 12, 6, 0.38);
  outline: 2px solid #b6392f;
  outline-offset: 2px;
}

.shop-book img,
.shop-book canvas {
  display: block;
  inline-size: 100%;
  block-size: 100%;
  object-fit: cover;
}

.shop-book__obi {
  position: absolute;
  inset-inline: 0;
  inset-block-end: 0;
  padding: 0.22rem 0.35rem;
  font-size: var(--mp-text-micro, 0.6875rem);
  font-weight: 700;
  text-align: center;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.shelf-bay__plank {
  position: relative;
  block-size: 1.15rem;
  margin-block-start: -0.15rem;
  border-radius: 3px;
  background: linear-gradient(180deg, var(--wood), var(--wood-dark));
  box-shadow: 0 8px 16px rgba(18, 10, 6, 0.28);
}

.pop-tag {
  position: absolute;
  inset-inline-end: 1.25rem;
  inset-block-start: -0.35rem;
  padding: 0.1rem 0.48rem;
  border-radius: 2px;
  background: #fff5cf;
  border: 2px solid #b6392f;
  color: #b6392f;
  font-size: var(--mp-text-micro, 0.6875rem);
  font-weight: 900;
  line-height: 1.25;
}

@media (max-width: 600px) {
  .bookstore-fallback {
    padding-block: 6rem 8rem;
  }

  .signboard__sub,
  .lantern {
    display: none;
  }

  .shelf-bay__books {
    grid-template-columns: repeat(auto-fill, minmax(88px, 1fr));
    gap: 0.75rem;
  }
}
</style>
