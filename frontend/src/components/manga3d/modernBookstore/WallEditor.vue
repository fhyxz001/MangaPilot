<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, triggerRef, watch } from 'vue'
import { stageLighting } from '../stageLighting'
import type { StageMood } from '../types'
import {
  defaults,
  height,
  importSticker,
  kinds,
  makeSticker,
  wallStorage,
  width,
  type Kind,
  type Place,
  type PropImage,
  type StandeeImage,
} from './wallStickers'
import { paintPlaster } from './plaster'

const props = withDefaults(defineProps<{ mood?: StageMood }>(), { mood: 'obsidian' })
const emit = defineEmits<{
  refresh: []
  editing: [open: boolean]
  preview: [active: boolean]
  'draft-standee': [standee: StandeeImage | undefined]
}>()
const isDark = computed(() => props.mood === 'obsidian')
type Sticker = Awaited<ReturnType<typeof makeSticker>>
type HandleKind = 'nw' | 'ne' | 'se' | 'sw' | 'rotate'
type DragState =
  | {
      mode: 'move'
      id: number
      dx: number
      dy: number
      originX: number
      originY: number
      startX: number
      startY: number
      moved: boolean
    }
  | {
      mode: 'scale'
      id: number
      handle: Exclude<HandleKind, 'rotate'>
      startDist: number
      startScale: number
      moved: boolean
    }
  | {
      mode: 'rotate'
      id: number
      startPointerAngle: number
      startAngle: number
      moved: boolean
    }
  | {
      mode: 'prop'
      id: number
      dx: number
      moved: boolean
    }
  | {
      mode: 'standee-scale'
      id: number
      moved: boolean
    }
  | {
      mode: 'standee-rotate'
      source: 'compass' | 'canvas'
      id: number
      startX: number
      startAngle: number
      moved: boolean
    }

const MAX_HISTORY = 40
const MAX_WALL_STICKERS = 24
const SNAP_THRESHOLD = 14
const STANDEE_BASE_CM = 168
const STANDEE_FLOOR_Y = height - 118
const STANDEE_BASE_PX = (STANDEE_FLOOR_Y - 120) * 0.72
const STANDEE_COMPASS = { x: width - 170, y: 168, r: 104 }
const STANDEE_HEIGHT_PRESETS = [150, 168, 180, 200]
const STANDEE_ANGLE_PRESETS: Array<{ label: string; deg: number }> = [
  { label: '正对入口', deg: 0 },
  { label: '微偏左', deg: -25 },
  { label: '微偏右', deg: 25 },
  { label: '朝左柜', deg: -60 },
  { label: '朝右柜', deg: 60 },
]

function isNarrowViewport() {
  if (typeof window === 'undefined') return false
  if (typeof window.matchMedia === 'function') return window.matchMedia('(max-width: 780px)').matches
  return window.innerWidth <= 780
}

const dialog = ref<HTMLDialogElement>()
const preview = ref<HTMLCanvasElement>()
const chooser = ref<HTMLInputElement>()
const showLayers = ref(!isNarrowViewport())
const fileHover = ref(false)
const hoverCursor = ref<'default' | 'grab' | 'grabbing' | 'nwse-resize' | 'nesw-resize' | 'ns-resize' | 'crosshair' | 'pointer'>('default')
const editing = ref(false)
const previewing = ref(false)
const confirmingExit = ref(false)

const board = document.createElement('canvas')
board.width = width
board.height = height
paintPlaster(board)

// 编辑器专用背景画布：复用三维背墙肌理并按当前照明标定，避免与非编辑态色差；board 保持原色供 WebGL 受光。
const wallBackdrop = document.createElement('canvas')
wallBackdrop.width = width
wallBackdrop.height = height
function paintWallBackdrop() {
  const ctx = wallBackdrop.getContext('2d')!
  paintPlaster(wallBackdrop)
  const posterHex = `#${stageLighting(props.mood).poster.toString(16).padStart(6, '0')}`
  ctx.save()
  ctx.globalCompositeOperation = 'multiply'
  ctx.fillStyle = posterHex
  ctx.fillRect(0, 0, width, height)
  if (props.mood === 'obsidian') {
    // 贴合夜间灯光与 NeutralToneMapping(0.94) 下的实际背墙观感
    ctx.fillStyle = '#dad7d2'
    ctx.fillRect(0, 0, width, height)
  }
  ctx.restore()
}
paintWallBackdrop()
watch(
  () => props.mood,
  () => {
    paintWallBackdrop()
    if (dialog.value?.open) draw()
  },
)

const selected = shallowRef<Sticker>()
const place = ref<Place>('wall')
const kind = ref<Kind>('sticker')
const busy = ref(true)
const saving = ref(false)
const message = ref('正在加载装饰…')
const layerRevision = ref(0)
const draftRevision = ref(0)
const baselineSignature = ref('[]')
const historyIndex = ref(-1)
const historyLength = ref(0)
const thumbMap = new WeakMap<HTMLCanvasElement, string>()
const sourceIds = new WeakMap<Blob, number>()
let nextSourceId = 1
let previewedThisSession = false

let saved: Sticker[] = []
let draft: Sticker[] = []
let history: Array<Sticker[]> = []
let session = 0
let drag: DragState | undefined
let raf = 0
let guideX: number | null = null
let guideY: number | null = null
let hudText = ''

function getSourceId(source: Blob) {
  let id = sourceIds.get(source)
  if (!id) {
    id = nextSourceId++
    sourceIds.set(source, id)
  }
  return id
}

function roundSig(value: number, digits = 3) {
  const factor = 10 ** digits
  const rounded = Math.round(value * factor) / factor
  return Object.is(rounded, -0) ? 0 : rounded
}

function draftSignature(items: Sticker[]) {
  return JSON.stringify(
    items.map(item => ({
      source: getSourceId(item.source),
      x: roundSig(item.x, 1),
      y: roundSig(item.y, 1),
      size: roundSig(item.size, 1),
      angle: roundSig(item.angle, 4),
      kind: item.kind,
      place: item.place,
      scale: roundSig(item.scale, 4),
      offset: roundSig(item.offset, 4),
    })),
  )
}

function isDirtyNow() {
  return editing.value && draftSignature(draft) !== baselineSignature.value
}

const isDirty = computed(() => {
  void draftRevision.value
  return isDirtyNow()
})

const editorTabs: Array<{ key: 'wall' | 'standee'; label: string }> = [
  { key: 'wall', label: '后墙贴纸' },
  { key: 'standee', label: '等身立牌' },
]

const isStandeeTab = computed(() => place.value === 'standee')
const isWallTab = computed(() => place.value === 'wall')
const scaleMin = computed(() => (isStandeeTab.value ? 0.5 : 0.4))
const scaleMax = computed(() => (isStandeeTab.value ? 1.4 : 2.5))
const scaleStep = computed(() => (isStandeeTab.value ? 0.02 : 0.05))
const currentScale = computed(() => selected.value?.scale ?? 1)
const currentScalePct = computed(() => Math.round(currentScale.value * 100))
const currentAngleDeg = computed(() => Math.round(((selected.value?.angle ?? 0) * 180) / Math.PI))
const currentX = computed(() => Math.round(selected.value?.x ?? 0))
const currentY = computed(() => Math.round(selected.value?.y ?? 0))
const standeeHeightCm = computed(() => Math.round(168 * currentScale.value))
const canUndo = computed(() => historyIndex.value > 0 && !busy.value)
const canRedo = computed(() => historyIndex.value >= 0 && historyIndex.value < historyLength.value - 1 && !busy.value)

// 图层面板自顶向下显示（与 PS 一致：列表上方对应画面前景）
const wallLayers = computed(() => {
  void layerRevision.value
  return draft.filter(item => item.place === 'wall').reverse()
})
const wallCount = computed(() => wallLayers.value.length)
const selectedWallIndex = computed(() => {
  void layerRevision.value
  if (!selected.value || selected.value.place !== 'wall') return -1
  return draft.filter(item => item.place === 'wall').indexOf(selected.value)
})
const canMoveUp = computed(() => selectedWallIndex.value >= 0 && selectedWallIndex.value < wallCount.value - 1)
const canMoveDown = computed(() => selectedWallIndex.value > 0)

function layerThumb(item: Sticker) {
  const cached = thumbMap.get(item.canvas)
  if (cached) return cached
  const mini = document.createElement('canvas')
  const ratio = Math.min(48 / Math.max(1, item.canvas.width), 48 / Math.max(1, item.canvas.height))
  mini.width = Math.max(1, Math.round(item.canvas.width * ratio))
  mini.height = Math.max(1, Math.round(item.canvas.height * ratio))
  mini.getContext('2d')!.drawImage(item.canvas, 0, 0, mini.width, mini.height)
  const url = mini.toDataURL('image/png')
  thumbMap.set(item.canvas, url)
  return url
}

function normalizeAngle(rad: number) {
  let deg = Math.round((rad * 180) / Math.PI)
  while (deg > 180) deg -= 360
  while (deg < -180) deg += 360
  return (deg * Math.PI) / 180
}

function snapshotDraft(): Sticker[] {
  return draft.map(item => ({ ...item }))
}

function resetHistory() {
  history = [snapshotDraft()]
  historyIndex.value = 0
  historyLength.value = 1
}

function pushHistory() {
  if (historyIndex.value < history.length - 1) history = history.slice(0, historyIndex.value + 1)
  history.push(snapshotDraft())
  if (history.length > MAX_HISTORY) history.shift()
  historyIndex.value = history.length - 1
  historyLength.value = history.length
  layerRevision.value++
  draftRevision.value++
}

function applyHistory(index: number) {
  const snap = history[index]
  if (!snap) return
  historyIndex.value = index
  const prevCanvas = selected.value?.canvas
  const prevPlace = selected.value?.place
  draft = snap.map(item => ({ ...item }))
  selected.value =
    (prevCanvas && draft.find(item => item.place === prevPlace && item.canvas === prevCanvas)) ||
    (place.value === 'wall' ? undefined : draft.find(item => item.place === place.value))
  kind.value = selected.value?.kind ?? (place.value === 'wall' ? 'sticker' : 'acrylic')
  layerRevision.value++
  draftRevision.value++
  draw()
}

function undo() {
  if (!canUndo.value) return
  applyHistory(historyIndex.value - 1)
  message.value = '已撤销'
}

function redo() {
  if (!canRedo.value) return
  applyHistory(historyIndex.value + 1)
  message.value = '已重做'
}

function unitScale() {
  const rect = preview.value?.getBoundingClientRect()
  if (!rect || !rect.width) return 1
  return width / rect.width
}

function localToWorld(item: Sticker, lx: number, ly: number) {
  const cos = Math.cos(item.angle)
  const sin = Math.sin(item.angle)
  return {
    x: item.x + lx * cos - ly * sin,
    y: item.y + lx * sin + ly * cos,
  }
}

function getTransformHandles(item: Sticker) {
  const hw = (item.canvas.width * item.scale) / 2
  const hh = (item.canvas.height * item.scale) / 2
  const stem = 34 * unitScale()
  return {
    nw: localToWorld(item, -hw, -hh),
    ne: localToWorld(item, hw, -hh),
    se: localToWorld(item, hw, hh),
    sw: localToWorld(item, -hw, hh),
    top: localToWorld(item, 0, -hh),
    rotate: localToWorld(item, 0, -hh - stem),
  }
}

function hitHandle(item: Sticker, x: number, y: number): HandleKind | null {
  const hs = getTransformHandles(item)
  const radius = 14 * unitScale()
  const outer = 28 * unitScale()
  const check = (p: { x: number; y: number }, r: number) => Math.hypot(x - p.x, y - p.y) <= r
  if (check(hs.rotate, radius)) return 'rotate'
  for (const key of ['nw', 'ne', 'se', 'sw'] as const) {
    if (check(hs[key], radius)) return key
  }
  // 贴近控制点外侧同样可触发旋转（经典 PS 自由变换手感）
  for (const key of ['nw', 'ne', 'se', 'sw'] as const) {
    if (check(hs[key], outer)) return 'rotate'
  }
  return null
}

function hitWallItem(x: number, y: number) {
  return [...draft].reverse().find(item => {
    if (item.place !== 'wall') return false
    const dx = x - item.x
    const dy = y - item.y
    const cos = Math.cos(-item.angle)
    const sin = Math.sin(-item.angle)
    const lx = (dx * cos - dy * sin) / item.scale
    const ly = (dx * sin + dy * cos) / item.scale
    const u = Math.floor(lx + item.canvas.width / 2)
    const v = Math.floor(ly + item.canvas.height / 2)
    return (
      u >= 0 &&
      v >= 0 &&
      u < item.canvas.width &&
      v < item.canvas.height &&
      item.ctx.getImageData(u, v, 1, 1).data[3] > 30
    )
  })
}

function itemExtents(item: Sticker) {
  const hw = (item.canvas.width * item.scale) / 2
  const hh = (item.canvas.height * item.scale) / 2
  const cos = Math.abs(Math.cos(item.angle))
  const sin = Math.abs(Math.sin(item.angle))
  return { extW: hw * cos + hh * sin, extH: hw * sin + hh * cos }
}

function clampPosition(item: Sticker, x: number, y: number) {
  const { extW, extH } = itemExtents(item)
  const minX = Math.min(extW, width / 2)
  const maxX = Math.max(width - extW, width / 2)
  const minY = Math.min(extH, height / 2)
  const maxY = Math.max(height - extH, height / 2)
  item.x = Math.max(minX, Math.min(maxX, x))
  item.y = Math.max(minY, Math.min(maxY, y))
}

function applySmartSnap(item: Sticker, rawX: number, rawY: number, disableSnap: boolean) {
  guideX = null
  guideY = null
  if (disableSnap) return { x: rawX, y: rawY }
  const { extW, extH } = itemExtents(item)
  const targetsX: number[] = [width / 2]
  const targetsY: number[] = [height / 2]
  for (const other of draft) {
    if (other.place !== 'wall' || other === item) continue
    const oExt = itemExtents(other)
    targetsX.push(other.x, other.x - oExt.extW, other.x + oExt.extW)
    targetsY.push(other.y, other.y - oExt.extH, other.y + oExt.extH)
  }

  let x = rawX
  let bestDx = SNAP_THRESHOLD
  for (const anchor of [0, -extW, extW]) {
    for (const target of targetsX) {
      const dist = Math.abs(rawX + anchor - target)
      if (dist < bestDx) {
        bestDx = dist
        x = target - anchor
        guideX = target
      }
    }
  }

  let y = rawY
  let bestDy = SNAP_THRESHOLD
  for (const anchor of [0, -extH, extH]) {
    for (const target of targetsY) {
      const dist = Math.abs(rawY + anchor - target)
      if (dist < bestDy) {
        bestDy = dist
        y = target - anchor
        guideY = target
      }
    }
  }
  return { x, y }
}

// 书架与展台共用示意台面；等身立牌使用独立落地底座与朝向罗盘预览。
function propBounds(item: Sticker) {
  const factor = Math.min(730 / item.canvas.height, 790 / item.canvas.width) * item.scale
  const w = item.canvas.width * factor
  const h = item.canvas.height * factor
  return { w, h, travel: (width - w) / 2 - 100 }
}

function standeeMetrics(item: Sticker) {
  const drawH = STANDEE_BASE_PX * item.scale
  const drawW = drawH * (item.canvas.width / Math.max(1, item.canvas.height))
  const cx = width / 2
  const topY = STANDEE_FLOOR_Y - drawH
  return { drawH, drawW, cx, topY }
}

function hitStandeeControl(item: Sticker, x: number, y: number): 'compass' | 'scale' | 'canvas' {
  const u = unitScale()
  const distCompass = Math.hypot(x - STANDEE_COMPASS.x, y - STANDEE_COMPASS.y)
  if (distCompass <= STANDEE_COMPASS.r + 36 * u) return 'compass'
  const { drawW, cx, topY } = standeeMetrics(item)
  const hitPad = 22 * u
  if (Math.abs(y - topY) <= hitPad && Math.abs(x - cx) <= Math.max(drawW * 0.55, 90 * u)) return 'scale'
  return 'canvas'
}

function drawStandeePreview(ctx: CanvasRenderingContext2D) {
  const floorY = STANDEE_FLOOR_Y
  const dark = isDark.value
  const u = unitScale()
  const accent = dark ? '#f2bd27' : '#1d56d8'
  ctx.save()
  const wallGrad = ctx.createLinearGradient(0, 0, 0, floorY)
  if (dark) {
    wallGrad.addColorStop(0, '#9fa5ae')
    wallGrad.addColorStop(0.5, '#b5b8bc')
    wallGrad.addColorStop(1, '#969ca4')
  } else {
    wallGrad.addColorStop(0, '#eef1f6')
    wallGrad.addColorStop(1, '#dfe4ec')
  }
  ctx.fillStyle = wallGrad
  ctx.fillRect(0, 0, width, floorY)
  ctx.fillStyle = dark ? '#343b46' : '#cfd5df'
  ctx.fillRect(0, floorY, width, height - floorY)
  ctx.fillStyle = dark ? '#5a6372' : '#8d96a4'
  ctx.fillRect(0, floorY, width, 6)

  // 左侧真实身高标尺（100 / 150 / 168 / 200 cm）
  const rulerLine = dark ? 'rgba(20, 26, 36, 0.22)' : 'rgba(40, 52, 72, 0.16)'
  const rulerInk = dark ? 'rgba(24, 30, 40, 0.65)' : 'rgba(55, 68, 88, 0.68)'
  ctx.font = `600 ${Math.round(11 * u)}px system-ui, -apple-system, sans-serif`
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  for (const cm of [100, 150, 168, 200]) {
    const ry = floorY - STANDEE_BASE_PX * (cm / STANDEE_BASE_CM)
    ctx.strokeStyle = rulerLine
    ctx.lineWidth = Math.max(1, u)
    ctx.setLineDash([4 * u, 6 * u])
    ctx.beginPath()
    ctx.moveTo(42, ry)
    ctx.lineTo(width - 330, ry)
    ctx.stroke()
    ctx.setLineDash([])
    ctx.fillStyle = rulerInk
    ctx.fillText(`${cm} cm`, 48, ry - 11 * u)
  }

  const item = selected.value
  if (!item) {
    ctx.fillStyle = dark ? 'rgba(17, 23, 32, 0.14)' : 'rgba(255, 255, 255, 0.35)'
    ctx.strokeStyle = dark ? 'rgba(17, 23, 32, 0.36)' : 'rgba(55, 68, 88, 0.3)'
    ctx.setLineDash([12, 8])
    ctx.lineWidth = 4
    ctx.beginPath()
    ctx.roundRect(width / 2 - 420, height / 2 - 150, 840, 280, 24)
    ctx.fill()
    ctx.stroke()
    ctx.setLineDash([])
    ctx.fillStyle = dark ? '#1a202a' : '#3e4a5c'
    ctx.textAlign = 'center'
    ctx.font = 'bold 46px sans-serif'
    ctx.fillText('点击或拖入透明 PNG 立绘上传等身立牌', width / 2, height / 2 - 22)
    ctx.font = '30px sans-serif'
    ctx.fillStyle = dark ? '#2d3542' : '#647184'
    ctx.fillText('上传后可直接在画布上下拖拉调整身高，拖动右上罗盘调整 3D 朝向', width / 2, height / 2 + 44)
    ctx.restore()
    return
  }

  const { drawH, drawW, cx, topY } = standeeMetrics(item)

  // 磨砂亚克力椭圆底座与投影
  const baseRx = Math.max(120, Math.min(340, drawW * 0.44))
  const baseRy = 22
  ctx.fillStyle = 'rgba(25, 30, 40, 0.24)'
  ctx.beginPath()
  ctx.ellipse(cx, floorY + 10, baseRx + 18, baseRy + 6, 0, 0, Math.PI * 2)
  ctx.fill()

  ctx.fillStyle = 'rgba(220, 238, 246, 0.88)'
  ctx.strokeStyle = 'rgba(130, 168, 184, 0.88)'
  ctx.lineWidth = 4
  ctx.beginPath()
  ctx.ellipse(cx, floorY + 2, baseRx, baseRy, 0, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  ctx.drawImage(item.canvas, cx - drawW / 2, topY, drawW, drawH)

  // 顶部可直接拖动的身高调整控制条 + 实时 cm 标注
  const barHalf = Math.max(85, Math.min(260, drawW * 0.45))
  const activeScale = drag?.mode === 'standee-scale'
  ctx.strokeStyle = accent
  ctx.lineWidth = (activeScale ? 2.6 : 1.8) * u
  ctx.setLineDash(activeScale ? [] : [6 * u, 4 * u])
  ctx.beginPath()
  ctx.moveTo(cx - barHalf, topY)
  ctx.lineTo(cx + barHalf, topY)
  ctx.stroke()
  ctx.setLineDash([])
  ctx.fillStyle = '#ffffff'
  ctx.beginPath()
  ctx.arc(cx, topY, 6.5 * u, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  const heightLabel = `${Math.round(STANDEE_BASE_CM * item.scale)} cm`
  const fontSize = Math.round(12 * u)
  ctx.font = `600 ${fontSize}px system-ui, -apple-system, sans-serif`
  const labelW = ctx.measureText(heightLabel).width + 18 * u
  const labelH = 22 * u
  const ly = Math.max(10 * u, topY - labelH - 12 * u)
  ctx.fillStyle = 'rgba(17, 23, 32, 0.88)'
  ctx.beginPath()
  ctx.roundRect(cx - labelW / 2, ly, labelW, labelH, 6 * u)
  ctx.fill()
  ctx.fillStyle = '#f0f2f5'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(heightLabel, cx, ly + labelH / 2)

  // 右上角可拖拽旋转罗盘（直接拖动即可实时调整 3D 书店朝向）
  const { x: px, y: py, r } = STANDEE_COMPASS
  const activeRot = drag?.mode === 'standee-rotate'
  ctx.fillStyle = dark ? 'rgba(24, 30, 40, 0.84)' : 'rgba(255, 255, 255, 0.92)'
  ctx.strokeStyle = activeRot ? accent : dark ? 'rgba(232, 236, 242, 0.32)' : 'rgba(55, 68, 88, 0.35)'
  ctx.lineWidth = (activeRot ? 3 : 2) * u
  ctx.beginPath()
  ctx.arc(px, py, r, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  // 罗盘十字参考线
  ctx.strokeStyle = dark ? 'rgba(232, 236, 242, 0.14)' : 'rgba(55, 68, 88, 0.14)'
  ctx.lineWidth = Math.max(1, u)
  ctx.beginPath()
  ctx.moveTo(px - r + 14, py)
  ctx.lineTo(px + r - 14, py)
  ctx.moveTo(px, py - r + 14)
  ctx.lineTo(px, py + r - 14)
  ctx.stroke()

  ctx.fillStyle = dark ? '#e8ecf2' : '#26303d'
  ctx.font = `600 ${Math.round(12 * u)}px system-ui, -apple-system, sans-serif`
  ctx.textAlign = 'center'
  ctx.fillText('入口 0°', px, py + r + 24 * u * 0.72)
  ctx.fillStyle = accent
  ctx.fillText(`朝向 ${Math.round((item.angle * 180) / Math.PI)}°`, px, py - r - 16 * u * 0.72)

  // 立牌正面朝向箭头 + 可拖拽圆点
  ctx.save()
  ctx.translate(px, py)
  ctx.rotate(-item.angle)
  ctx.strokeStyle = dark ? '#e8ecf2' : '#26303d'
  ctx.lineWidth = 8
  ctx.beginPath()
  ctx.moveTo(-48, 0)
  ctx.lineTo(48, 0)
  ctx.stroke()
  ctx.fillStyle = accent
  ctx.beginPath()
  ctx.moveTo(0, r - 16)
  ctx.lineTo(-14, r - 44)
  ctx.lineTo(14, r - 44)
  ctx.closePath()
  ctx.fill()
  ctx.beginPath()
  ctx.arc(0, r - 12, 9, 0, Math.PI * 2)
  ctx.fillStyle = '#ffffff'
  ctx.fill()
  ctx.lineWidth = 3.5
  ctx.strokeStyle = accent
  ctx.stroke()
  ctx.restore()

  ctx.restore()
}

function drawProp(ctx: CanvasRenderingContext2D) {
  if (place.value === 'standee') return drawStandeePreview(ctx)
  const y = height - 110
  ctx.save()
  ctx.fillStyle = '#ccaa84'
  ctx.fillRect(60, y, width - 120, 42)
  ctx.fillStyle = '#956e50'
  ctx.fillRect(60, y + 42, width - 120, 10)
  const item = selected.value
  if (item) {
    const { w, h, travel } = propBounds(item)
    const x = width / 2 + item.offset * travel
    if (item.kind === 'acrylic') {
      ctx.fillStyle = '#aec7ccaa'
      ctx.beginPath()
      ctx.ellipse(x, y, Math.min(w / 2, 200), 14, 0, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.drawImage(item.canvas, x - w / 2, y - h, w, h)
  }
  ctx.restore()
}

function drawSmartGuides(ctx: CanvasRenderingContext2D, u: number) {
  if (guideX === null && guideY === null) return
  ctx.save()
  ctx.strokeStyle = isDark.value ? '#38bdf8' : '#0284c7'
  ctx.lineWidth = 1.5 * u
  ctx.setLineDash([6 * u, 4 * u])
  if (guideX !== null) {
    ctx.beginPath()
    ctx.moveTo(guideX, 0)
    ctx.lineTo(guideX, height)
    ctx.stroke()
  }
  if (guideY !== null) {
    ctx.beginPath()
    ctx.moveTo(0, guideY)
    ctx.lineTo(width, guideY)
    ctx.stroke()
  }
  ctx.restore()
}

function drawTransformBox(ctx: CanvasRenderingContext2D, item: Sticker, u: number) {
  const accent = isDark.value ? '#f2bd27' : '#1d56d8'
  const hs = getTransformHandles(item)
  const boxSize = 9 * u
  const half = boxSize / 2
  const rotRadius = 6.5 * u

  ctx.save()
  // 外框线（沿贴纸旋转角绘制）
  ctx.strokeStyle = accent
  ctx.lineWidth = 1.8 * u
  ctx.beginPath()
  ctx.moveTo(hs.nw.x, hs.nw.y)
  ctx.lineTo(hs.ne.x, hs.ne.y)
  ctx.lineTo(hs.se.x, hs.se.y)
  ctx.lineTo(hs.sw.x, hs.sw.y)
  ctx.closePath()
  ctx.stroke()

  // 顶部旋转连接杆
  ctx.beginPath()
  ctx.moveTo(hs.top.x, hs.top.y)
  ctx.lineTo(hs.rotate.x, hs.rotate.y)
  ctx.stroke()

  // 中心基准十字（参考点）
  const cross = 6 * u
  ctx.lineWidth = 1.4 * u
  ctx.beginPath()
  ctx.moveTo(item.x - cross, item.y)
  ctx.lineTo(item.x + cross, item.y)
  ctx.moveTo(item.x, item.y - cross)
  ctx.lineTo(item.x, item.y + cross)
  ctx.stroke()

  // 四个角缩放方块控制点
  ctx.fillStyle = '#ffffff'
  ctx.lineWidth = 1.8 * u
  for (const key of ['nw', 'ne', 'se', 'sw'] as const) {
    const p = hs[key]
    ctx.fillRect(p.x - half, p.y - half, boxSize, boxSize)
    ctx.strokeRect(p.x - half, p.y - half, boxSize, boxSize)
  }

  // 顶部旋转圆形控制点
  ctx.beginPath()
  ctx.arc(hs.rotate.x, hs.rotate.y, rotRadius, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  // 实时变换数值提示（缩放 / 角度 / 坐标）
  if (hudText) {
    const fontSize = Math.round(12 * u)
    ctx.font = `600 ${fontSize}px system-ui, -apple-system, sans-serif`
    const padX = 8 * u
    const textW = ctx.measureText(hudText).width
    const boxW = textW + padX * 2
    const boxH = 22 * u
    const hx = Math.max(8 * u, Math.min(width - boxW - 8 * u, item.x - boxW / 2))
    const hy = Math.max(8 * u, hs.rotate.y - boxH - 12 * u)
    ctx.fillStyle = 'rgba(17, 23, 32, 0.88)'
    ctx.beginPath()
    ctx.roundRect(hx, hy, boxW, boxH, 5 * u)
    ctx.fill()
    ctx.fillStyle = '#f0f2f5'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(hudText, hx + boxW / 2, hy + boxH / 2)
  }
  ctx.restore()
}

function draw(target = preview.value, sourceItems?: Sticker[]) {
  if (!target) return
  const ctx = target.getContext('2d')!
  // 提交三维贴图时绘制原始墙面供 WebGL 光照处理；编辑预览绘制同色标定墙面，拖动不重绘颗粒。
  if (target === board) paintPlaster(board)
  else if (place.value === 'wall') ctx.drawImage(wallBackdrop, 0, 0)
  else ctx.clearRect(0, 0, width, height)
  if (target !== board && place.value !== 'wall') return drawProp(ctx)
  for (const item of sourceItems ?? (target === board ? saved : draft)) {
    if (item.place !== 'wall') continue
    const { x, y, canvas, scale, angle } = item
    const w = canvas.width * scale
    const h = canvas.height * scale
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(angle)
    ctx.shadowColor = 'rgba(20,24,32,.36)'
    ctx.shadowBlur = 7
    ctx.shadowOffsetY = 4
    ctx.drawImage(canvas, -w / 2, -h / 2, w, h)
    ctx.restore()
  }
  if (target !== board) {
    const u = unitScale()
    drawSmartGuides(ctx, u)
    if (selected.value && selected.value.place === 'wall') drawTransformBox(ctx, selected.value, u)
  }
  if (target === board) emit('refresh')
}

function scheduleDraw() {
  if (!raf)
    raf = requestAnimationFrame(() => {
      raf = 0
      draw()
    })
}

function switchPlace(next: Place) {
  drag = undefined
  guideX = null
  guideY = null
  hudText = ''
  place.value = next
  selected.value = next === 'wall' ? undefined : draft.find(item => item.place === next)
  kind.value = selected.value?.kind ?? (next === 'wall' ? 'sticker' : 'acrylic')
  if (!busy.value) message.value = ''
  draw()
}

function getProps(): PropImage[] {
  const props: PropImage[] = []
  for (const { place, canvas, scale, kind, offset } of saved) {
    if (place !== 'wall' && place !== 'standee') props.push({ place, canvas, scale, kind, offset })
  }
  return props
}

function getStandee(): StandeeImage | undefined {
  const item = saved.find(entry => entry.place === 'standee')
  if (!item) return undefined
  return { canvas: item.canvas, scale: item.scale, angle: item.angle, kind: item.kind }
}

function getDraftStandee(): StandeeImage | undefined {
  const source = editing.value ? draft : saved
  const item = source.find(entry => entry.place === 'standee')
  if (!item) return undefined
  return { canvas: item.canvas, scale: item.scale, angle: item.angle, kind: item.kind }
}

function teardownDraft() {
  cancelAnimationFrame(raf)
  raf = 0
  drag = undefined
  guideX = null
  guideY = null
  hudText = ''
  selected.value = undefined
  draft = []
  history = []
  historyIndex.value = -1
  historyLength.value = 0
  baselineSignature.value = '[]'
  draftRevision.value++
  layerRevision.value++
  message.value = ''
  confirmingExit.value = false
  previewedThisSession = false
}

function closeClean() {
  const hadPreview = previewedThisSession
  confirmingExit.value = false
  previewing.value = false
  editing.value = false
  if (hadPreview) {
    emit('draft-standee', getStandee())
    draw(board, saved)
  }
  emit('editing', false)
  teardownDraft()
  if (dialog.value?.open) dialog.value.close()
}

function enterPreview() {
  if (!editing.value || busy.value || previewing.value) return
  confirmingExit.value = false
  previewedThisSession = true
  previewing.value = true
  emit('draft-standee', getDraftStandee())
  draw(board, draft)
  emit('preview', true)
  dialog.value?.close()
}

function exitPreview() {
  if (!previewing.value) return
  confirmingExit.value = false
  previewing.value = false
  emit('preview', false)
  if (editing.value && !dialog.value?.open) dialog.value?.showModal()
  draw()
}

function dismissConfirm() {
  confirmingExit.value = false
}

function discard() {
  if (saving.value) return
  confirmingExit.value = false
  previewing.value = false
  editing.value = false
  emit('draft-standee', getStandee())
  draw(board, saved)
  emit('preview', false)
  emit('editing', false)
  teardownDraft()
  if (dialog.value?.open) dialog.value.close()
}

function back(): boolean {
  if (saving.value) return true
  if (confirmingExit.value) {
    dismissConfirm()
    return true
  }
  if (previewing.value) {
    exitPreview()
    return true
  }
  if (editing.value && isDirtyNow()) {
    confirmingExit.value = true
    return true
  }
  if (editing.value) {
    closeClean()
    return true
  }
  return false
}

function close(): boolean {
  return back()
}

function open(initialPlace: Place = 'wall') {
  session++
  draft = saved.map(item => ({ ...item }))
  baselineSignature.value = draftSignature(draft)
  draftRevision.value++
  confirmingExit.value = false
  previewing.value = false
  previewedThisSession = false
  editing.value = true
  resetHistory()
  layerRevision.value++
  if (!dialog.value?.open) dialog.value?.showModal()
  switchPlace(initialPlace)
  emit('editing', true)
}

async function reload() {
  try {
    const items = await wallStorage().catch(() => defaults)
    saved = await Promise.all(items.map(makeSticker))
    if (editing.value) {
      draft = saved.map(item => ({ ...item }))
      baselineSignature.value = draftSignature(draft)
      draftRevision.value++
      confirmingExit.value = false
      resetHistory()
      layerRevision.value++
      switchPlace(place.value)
      if (previewing.value) {
        emit('draft-standee', getDraftStandee())
        draw(board, draft)
      } else {
        draw(board, saved)
      }
    } else {
      draw(board, saved)
    }
    message.value = ''
  } catch {
    message.value = '装饰读取失败，可以清空重来或重新上传。'
  } finally {
    busy.value = false
  }
}

defineExpose({ board, open, close, back, getProps, getStandee, getDraftStandee, reload })

function onPreviewKeydown(e: KeyboardEvent) {
  if (!previewing.value || e.key !== 'Escape' || e.defaultPrevented || saving.value) return
  e.preventDefault()
  back()
}

onMounted(() => {
  window.addEventListener('keydown', onPreviewKeydown)
  void reload()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onPreviewKeydown)
  cancelAnimationFrame(raf)
})

function point(e: PointerEvent) {
  const rect = preview.value!.getBoundingClientRect()
  return { x: ((e.clientX - rect.left) * width) / rect.width, y: ((e.clientY - rect.top) * height) / rect.height }
}

function cursorForHandle(handle: HandleKind | null, hitBody: boolean) {
  if (handle === 'rotate') return 'crosshair'
  if (handle === 'nw' || handle === 'se') return 'nwse-resize'
  if (handle === 'ne' || handle === 'sw') return 'nesw-resize'
  return hitBody ? 'grab' : 'default'
}

function start(e: PointerEvent) {
  if (busy.value || drag || e.button !== 0) return
  const { x, y } = point(e)
  if (place.value === 'standee') {
    const item = selected.value
    if (!item) {
      chooser.value?.click()
      return
    }
    const zone = hitStandeeControl(item, x, y)
    preview.value!.setPointerCapture(e.pointerId)
    if (zone === 'scale') {
      drag = { mode: 'standee-scale', id: e.pointerId, moved: false }
      hoverCursor.value = 'ns-resize'
    } else if (zone === 'compass') {
      drag = {
        mode: 'standee-rotate',
        source: 'compass',
        id: e.pointerId,
        startX: x,
        startAngle: item.angle,
        moved: true,
      }
      item.angle = normalizeAngle(Math.atan2(x - STANDEE_COMPASS.x, y - STANDEE_COMPASS.y))
      if (e.shiftKey) {
        const step = (15 * Math.PI) / 180
        item.angle = Math.round(item.angle / step) * step
      }
      hoverCursor.value = 'crosshair'
      triggerRef(selected)
      draftRevision.value++
    } else {
      drag = {
        mode: 'standee-rotate',
        source: 'canvas',
        id: e.pointerId,
        startX: x,
        startAngle: item.angle,
        moved: false,
      }
      hoverCursor.value = 'grabbing'
    }
    draw()
    return
  }
  if (place.value !== 'wall') {
    const item = selected.value
    if (!item) return
    preview.value!.setPointerCapture(e.pointerId)
    drag = { mode: 'prop', id: e.pointerId, dx: x - item.offset * propBounds(item).travel, moved: false }
    return
  }

  // 1) 若当前选中贴纸，优先检测自由变换控制点（缩放/旋转）
  if (selected.value && selected.value.place === 'wall') {
    const handle = hitHandle(selected.value, x, y)
    if (handle === 'rotate') {
      preview.value!.setPointerCapture(e.pointerId)
      drag = {
        mode: 'rotate',
        id: e.pointerId,
        startPointerAngle: Math.atan2(y - selected.value.y, x - selected.value.x),
        startAngle: selected.value.angle,
        moved: false,
      }
      hoverCursor.value = 'crosshair'
      hudText = `${currentAngleDeg.value}°`
      draw()
      return
    }
    if (handle) {
      preview.value!.setPointerCapture(e.pointerId)
      drag = {
        mode: 'scale',
        id: e.pointerId,
        handle,
        startDist: Math.max(12, Math.hypot(x - selected.value.x, y - selected.value.y)),
        startScale: selected.value.scale,
        moved: false,
      }
      hoverCursor.value = cursorForHandle(handle, false)
      hudText = `${currentScalePct.value}%`
      draw()
      return
    }
  }

  // 2) 选中贴纸但不破坏用户排好的图层顺序（PS 操作逻辑：调整前后请用图层面板或 Ctrl+[/]）
  const item = hitWallItem(x, y)
  selected.value = item
  if (item) {
    kind.value = item.kind
    preview.value!.setPointerCapture(e.pointerId)
    drag = {
      mode: 'move',
      id: e.pointerId,
      dx: x - item.x,
      dy: y - item.y,
      originX: item.x,
      originY: item.y,
      startX: x,
      startY: y,
      moved: false,
    }
    hoverCursor.value = 'grabbing'
    hudText = `X ${Math.round(item.x)} · Y ${Math.round(item.y)}`
  } else {
    guideX = null
    guideY = null
    hudText = ''
    hoverCursor.value = 'default'
  }
  draw()
}

function move(e: PointerEvent) {
  const { x, y } = point(e)
  if (!drag) {
    if (busy.value) return
    if (place.value === 'standee') {
      if (!selected.value) {
        hoverCursor.value = 'pointer'
        return
      }
      const zone = hitStandeeControl(selected.value, x, y)
      hoverCursor.value = zone === 'compass' ? 'crosshair' : zone === 'scale' ? 'ns-resize' : 'grab'
      return
    }
    if (place.value !== 'wall') return
    const handle = selected.value?.place === 'wall' ? hitHandle(selected.value, x, y) : null
    hoverCursor.value = cursorForHandle(handle, !handle && Boolean(hitWallItem(x, y)))
    return
  }
  const item = selected.value
  if (e.pointerId !== drag.id || !item || busy.value) return

  if (drag.mode === 'standee-scale') {
    let cm = ((STANDEE_FLOOR_Y - y) / STANDEE_BASE_PX) * STANDEE_BASE_CM
    if (e.shiftKey) cm = Math.round(cm / 5) * 5
    const nextScale = Math.max(scaleMin.value, Math.min(scaleMax.value, cm / STANDEE_BASE_CM))
    if (Math.abs(nextScale - item.scale) > 0.001) drag.moved = true
    item.scale = nextScale
    triggerRef(selected)
    draftRevision.value++
  } else if (drag.mode === 'standee-rotate') {
    let nextAngle =
      drag.source === 'compass'
        ? normalizeAngle(Math.atan2(x - STANDEE_COMPASS.x, y - STANDEE_COMPASS.y))
        : normalizeAngle(drag.startAngle + ((x - drag.startX) / 480) * Math.PI)
    if (e.shiftKey) {
      const step = (15 * Math.PI) / 180
      nextAngle = Math.round(nextAngle / step) * step
    }
    if (Math.abs(nextAngle - item.angle) > 0.001) drag.moved = true
    item.angle = nextAngle
    triggerRef(selected)
    draftRevision.value++
  } else if (drag.mode === 'prop') {
    const next = Math.max(-1, Math.min(1, (x - drag.dx) / propBounds(item).travel))
    if (next !== item.offset) drag.moved = true
    item.offset = next
    triggerRef(selected)
    draftRevision.value++
  } else if (drag.mode === 'move') {
    let targetX = x - drag.dx
    let targetY = y - drag.dy
    // 按住 Shift 锁定水平或垂直轴向移动（PS 经典手感）
    if (e.shiftKey) {
      if (Math.abs(x - drag.startX) >= Math.abs(y - drag.startY)) targetY = drag.originY
      else targetX = drag.originX
    }
    const snapped = applySmartSnap(item, targetX, targetY, e.altKey)
    clampPosition(item, snapped.x, snapped.y)
    if (Math.hypot(item.x - drag.originX, item.y - drag.originY) > 0.5) drag.moved = true
    hudText = `X ${Math.round(item.x)} · Y ${Math.round(item.y)}`
    triggerRef(selected)
    draftRevision.value++
  } else if (drag.mode === 'scale') {
    const dist = Math.max(12, Math.hypot(x - item.x, y - item.y))
    let nextScale = Math.max(scaleMin.value, Math.min(scaleMax.value, drag.startScale * (dist / drag.startDist)))
    if (e.shiftKey) nextScale = Math.round(nextScale * 20) / 20
    if (Math.abs(nextScale - item.scale) > 0.001) drag.moved = true
    item.scale = nextScale
    clampPosition(item, item.x, item.y)
    hudText = `${Math.round(item.scale * 100)}%`
    triggerRef(selected)
    draftRevision.value++
  } else if (drag.mode === 'rotate') {
    const angleNow = Math.atan2(y - item.y, x - item.x)
    let nextAngle = normalizeAngle(drag.startAngle + (angleNow - drag.startPointerAngle))
    // 按住 Shift 按 15° 步进吸附旋转（经典 PS 旋转吸附）
    if (e.shiftKey) {
      const step = (15 * Math.PI) / 180
      nextAngle = Math.round(nextAngle / step) * step
    }
    if (Math.abs(nextAngle - item.angle) > 0.001) drag.moved = true
    item.angle = nextAngle
    clampPosition(item, item.x, item.y)
    hudText = `${Math.round((item.angle * 180) / Math.PI)}°`
    triggerRef(selected)
    draftRevision.value++
  }
  scheduleDraw()
}

function end(e: PointerEvent) {
  if (!drag || drag.id !== e.pointerId) return
  const didMove = drag.moved
  drag = undefined
  guideX = null
  guideY = null
  hudText = ''
  hoverCursor.value = selected.value && (place.value === 'wall' || place.value === 'standee') ? 'grab' : 'default'
  if (didMove) {
    message.value = ''
    pushHistory()
  }
  draw()
}

function onCanvasDblClick(e: MouseEvent) {
  if (busy.value || place.value !== 'standee' || !selected.value) return
  e.preventDefault()
  if (Math.abs(selected.value.angle) > 0.0001) {
    selected.value.angle = 0
    message.value = ''
    triggerRef(selected)
    pushHistory()
    draw()
  }
}

function onCanvasWheel(e: WheelEvent) {
  if (busy.value || place.value !== 'standee' || !selected.value) return
  e.preventDefault()
  if (e.deltaY === 0) return
  const stepCm = e.shiftKey ? 1 : 5
  const deltaCm = e.deltaY < 0 ? stepCm : -stepCm
  const minCm = Math.round(scaleMin.value * STANDEE_BASE_CM)
  const maxCm = Math.floor(scaleMax.value * STANDEE_BASE_CM)
  const currentCm = Math.round(STANDEE_BASE_CM * selected.value.scale)
  const nextCm = Math.max(minCm, Math.min(maxCm, currentCm + deltaCm))
  const nextScale = Math.max(scaleMin.value, Math.min(scaleMax.value, nextCm / STANDEE_BASE_CM))
  if (Math.abs(nextScale - selected.value.scale) > 0.0001) {
    selected.value.scale = nextScale
    message.value = ''
    triggerRef(selected)
    pushHistory()
    scheduleDraw()
  }
}

function selectLayer(item: Sticker) {
  if (busy.value) return
  selected.value = item
  kind.value = item.kind
  draw()
}

function moveLayer(dir: 'up' | 'down' | 'top' | 'bottom') {
  const item = selected.value
  if (!item || item.place !== 'wall' || busy.value) return
  const wallOnly = draft.filter(entry => entry.place === 'wall')
  const pos = wallOnly.indexOf(item)
  if (pos < 0) return
  let targetPos = pos
  if (dir === 'up') targetPos = Math.min(wallOnly.length - 1, pos + 1)
  else if (dir === 'down') targetPos = Math.max(0, pos - 1)
  else if (dir === 'top') targetPos = wallOnly.length - 1
  else targetPos = 0
  if (targetPos === pos) return
  wallOnly.splice(pos, 1)
  wallOnly.splice(targetPos, 0, item)
  draft = [...draft.filter(entry => entry.place !== 'wall'), ...wallOnly]
  layerRevision.value++
  pushHistory()
  draw()
}

function duplicateSelected() {
  const item = selected.value
  if (!item || item.place !== 'wall' || busy.value) return
  if (draft.filter(entry => entry.place === 'wall').length >= MAX_WALL_STICKERS) {
    message.value = `最多放置 ${MAX_WALL_STICKERS} 张墙饰，请先移除一张。`
    return
  }
  const copy: Sticker = { ...item }
  clampPosition(copy, item.x + 36, item.y + 36)
  draft.push(copy)
  selected.value = copy
  kind.value = copy.kind
  layerRevision.value++
  pushHistory()
  message.value = '已复制图层'
  draw()
}

function alignSelected(axis: 'centerX' | 'centerY') {
  const item = selected.value
  if (!item || item.place !== 'wall' || busy.value) return
  if (axis === 'centerX') clampPosition(item, width / 2, item.y)
  else clampPosition(item, item.x, height / 2)
  triggerRef(selected)
  pushHistory()
  draw()
}

function setCoord(axis: 'x' | 'y', event: Event) {
  const item = selected.value
  if (!item || item.place !== 'wall') return
  const num = Number((event.target as HTMLInputElement).value)
  if (!Number.isFinite(num)) return
  clampPosition(item, axis === 'x' ? num : item.x, axis === 'y' ? num : item.y)
  triggerRef(selected)
  pushHistory()
  draw()
}

function adjustScale(event: Event, commit = false) {
  const item = selected.value
  if (!item) return
  const num = (event.target as HTMLInputElement).valueAsNumber
  if (!Number.isFinite(num)) return
  item.scale = Math.max(scaleMin.value, Math.min(scaleMax.value, num))
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  draftRevision.value++
  if (commit) pushHistory()
  scheduleDraw()
}

function setScalePct(event: Event) {
  const item = selected.value
  if (!item) return
  const pct = Number((event.target as HTMLInputElement).value)
  if (!Number.isFinite(pct)) return
  item.scale = Math.max(scaleMin.value, Math.min(scaleMax.value, pct / 100))
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  pushHistory()
  draw()
}

function adjustAngle(event: Event, commit = false) {
  const item = selected.value
  if (!item) return
  const num = (event.target as HTMLInputElement).valueAsNumber
  if (!Number.isFinite(num)) return
  item.angle = Math.max(-180, Math.min(180, num)) * (Math.PI / 180)
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  draftRevision.value++
  if (commit) pushHistory()
  scheduleDraw()
}

function setAngleDeg(event: Event) {
  const item = selected.value
  if (!item) return
  const deg = Number((event.target as HTMLInputElement).value)
  if (!Number.isFinite(deg)) return
  item.angle = normalizeAngle((deg * Math.PI) / 180)
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  pushHistory()
  draw()
}

function rotateBy(deltaDeg: number) {
  const item = selected.value
  if (!item) return
  item.angle = deltaDeg === 0 ? 0 : normalizeAngle(item.angle + (deltaDeg * Math.PI) / 180)
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  pushHistory()
  scheduleDraw()
}

function setStandeeHeightCm(event: Event) {
  const item = selected.value
  if (!item || !isStandeeTab.value) return
  const cm = Number((event.target as HTMLInputElement).value)
  if (!Number.isFinite(cm)) return
  item.scale = Math.max(scaleMin.value, Math.min(scaleMax.value, cm / STANDEE_BASE_CM))
  triggerRef(selected)
  pushHistory()
  draw()
}

function applyStandeeHeight(cm: number) {
  const item = selected.value
  if (!item || !isStandeeTab.value || busy.value) return
  item.scale = Math.max(scaleMin.value, Math.min(scaleMax.value, cm / STANDEE_BASE_CM))
  triggerRef(selected)
  pushHistory()
  draw()
}

function applyStandeeAngle(deg: number) {
  const item = selected.value
  if (!item || !isStandeeTab.value || busy.value) return
  item.angle = normalizeAngle((deg * Math.PI) / 180)
  triggerRef(selected)
  pushHistory()
  draw()
}

function resetScale() {
  const item = selected.value
  if (!item) return
  item.scale = 1
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  pushHistory()
  scheduleDraw()
}

function remove() {
  if (!selected.value || busy.value) return
  draft = draft.filter(item => item !== selected.value)
  selected.value = undefined
  layerRevision.value++
  pushHistory()
  message.value = ''
  draw()
}

async function changeKind(e: Event) {
  const next = (e.target as HTMLSelectElement).value as Kind
  const item = selected.value
  kind.value = next
  if (!item) return
  const current = session
  busy.value = true
  try {
    const changed = await makeSticker({ ...item, kind: next })
    if (current !== session || !editing.value) return
    if (changed.place === 'wall') clampPosition(changed, item.x, item.y)
    draft[draft.indexOf(item)] = changed
    selected.value = changed
    layerRevision.value++
    pushHistory()
    message.value = ''
    draw()
  } catch {
    kind.value = item.kind
    message.value = '样式生成失败，已保留原图。'
  } finally {
    busy.value = false
  }
}

async function uploadFile(file: File) {
  const old = place.value === 'wall' ? undefined : selected.value
  if (place.value === 'wall' && draft.filter(item => item.place === 'wall').length >= MAX_WALL_STICKERS) {
    message.value = `最多放置 ${MAX_WALL_STICKERS} 张墙饰，请先移除一张。`
    return
  }
  busy.value = true
  message.value = place.value === 'standee' ? '正在制作等身立牌…' : '正在制作装饰…'
  const current = session
  try {
    const source = await importSticker(file)
    const item = await makeSticker({
      source,
      x: width / 2,
      y: height / 2,
      size: place.value === 'standee' ? 960 : 490,
      angle: old?.angle ?? 0,
      place: place.value,
      kind: old ? old.kind : place.value === 'standee' ? 'acrylic' : kind.value,
      scale: old?.scale ?? 1,
      offset: old?.offset ?? 0,
    })
    if (current !== session || !editing.value) return
    if (old) draft[draft.indexOf(old)] = item
    else draft.push(item)
    selected.value = item
    kind.value = item.kind
    layerRevision.value++
    pushHistory()
    message.value = ''
    draw()
  } catch (error) {
    message.value =
      error instanceof Error && error.message.startsWith('请选择') ? error.message : '图片无法读取，请换一张。'
  } finally {
    busy.value = false
  }
}

async function upload() {
  const input = chooser.value!
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  await uploadFile(file)
}

function onDragOver(e: DragEvent) {
  if (!e.dataTransfer?.types.includes('Files')) return
  fileHover.value = true
}

function onDropFile(e: DragEvent) {
  fileHover.value = false
  const file = e.dataTransfer?.files?.[0]
  if (file && !busy.value) void uploadFile(file)
}

async function reset() {
  busy.value = true
  const current = session
  try {
    const restored = await Promise.all(defaults.map(makeSticker))
    if (current !== session || !editing.value) return
    draft = restored
    layerRevision.value++
    pushHistory()
    switchPlace(place.value)
    message.value = '保存后清空所有墙贴和立牌，可按 Ctrl+Z 撤销。'
  } catch {
    message.value = '重置失败。'
  } finally {
    busy.value = false
  }
}

async function save() {
  if (busy.value) return
  busy.value = true
  saving.value = true
  try {
    const payload = draft.map(({ source, x, y, size, angle, kind, place, scale, offset }) => ({
      source,
      x,
      y,
      size,
      angle,
      kind,
      place,
      scale,
      offset,
    }))
    await wallStorage(payload)
    saved = draft.map(item => ({ ...item }))
    baselineSignature.value = draftSignature(saved)
    confirmingExit.value = false
    previewing.value = false
    editing.value = false
    emit('draft-standee', getStandee())
    draw(board, saved)
    emit('preview', false)
    emit('editing', false)
    teardownDraft()
    if (dialog.value?.open) dialog.value.close()
  } catch {
    message.value = '本机保存失败，请检查浏览器存储权限和可用空间。'
  } finally {
    saving.value = false
    busy.value = false
  }
}

function onDialogCancel(e: Event) {
  e.preventDefault()
  if (saving.value) return
  back()
}

function onDialogClose() {
  // 切换至场景预览或已完成保存/放弃/关闭时，忽略 dialog close 事件，避免清空草稿。
  if (previewing.value || !editing.value || dialog.value?.open) return
  if (isDirtyNow()) {
    dialog.value?.showModal()
    confirmingExit.value = true
    return
  }
  closeClean()
}

function onKeydown(e: KeyboardEvent) {
  if (!editing.value || previewing.value) return
  if (e.key === 'Escape') {
    e.preventDefault()
    if (!saving.value) back()
    return
  }
  if (confirmingExit.value || busy.value) return
  const target = e.target as HTMLElement | null
  const typing = target && (target.tagName === 'INPUT' || target.tagName === 'SELECT' || target.tagName === 'TEXTAREA')
  const mod = e.ctrlKey || e.metaKey

  if (mod && e.key.toLowerCase() === 'z' && !typing) {
    e.preventDefault()
    if (e.shiftKey) redo()
    else undo()
    return
  }
  if (mod && e.key.toLowerCase() === 'y' && !typing) {
    e.preventDefault()
    redo()
    return
  }
  if (typing) return

  if (mod && e.key.toLowerCase() === 'j' && selected.value && isWallTab.value) {
    e.preventDefault()
    duplicateSelected()
    return
  }
  if (mod && e.key === ']' && isWallTab.value) {
    e.preventDefault()
    moveLayer(e.shiftKey ? 'top' : 'up')
    return
  }
  if (mod && e.key === '[' && isWallTab.value) {
    e.preventDefault()
    moveLayer(e.shiftKey ? 'bottom' : 'down')
    return
  }
  if ((e.key === 'Delete' || e.key === 'Backspace') && selected.value) {
    e.preventDefault()
    remove()
    return
  }
  if (isStandeeTab.value && selected.value?.place === 'standee') {
    const heightStep = e.shiftKey ? 10 : 2
    const angleStep = e.shiftKey ? 15 : 5
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      selected.value.scale = Math.min(scaleMax.value, (standeeHeightCm.value + heightStep) / STANDEE_BASE_CM)
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      selected.value.scale = Math.max(scaleMin.value, (standeeHeightCm.value - heightStep) / STANDEE_BASE_CM)
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault()
      selected.value.angle = normalizeAngle(selected.value.angle - (angleStep * Math.PI) / 180)
    } else if (e.key === 'ArrowRight') {
      e.preventDefault()
      selected.value.angle = normalizeAngle(selected.value.angle + (angleStep * Math.PI) / 180)
    } else return
    triggerRef(selected)
    pushHistory()
    scheduleDraw()
    return
  }
  if (isWallTab.value && selected.value?.place === 'wall') {
    const step = e.shiftKey ? 10 : 2
    if (e.key === 'ArrowLeft') {
      e.preventDefault()
      clampPosition(selected.value, selected.value.x - step, selected.value.y)
    } else if (e.key === 'ArrowRight') {
      e.preventDefault()
      clampPosition(selected.value, selected.value.x + step, selected.value.y)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      clampPosition(selected.value, selected.value.x, selected.value.y - step)
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      clampPosition(selected.value, selected.value.x, selected.value.y + step)
    } else return
    triggerRef(selected)
    pushHistory()
    scheduleDraw()
  }
}
</script>

<template>
  <dialog
    ref="dialog"
    :class="{ dark: isDark }"
    aria-label="布置书店装饰"
    @close="onDialogClose"
    @cancel="onDialogCancel"
    @keydown="onKeydown"
  >
    <header>
      <div class="header-left">
        <button type="button" :disabled="saving" @click="back()">取消</button>
        <button type="button" class="tool-btn" :disabled="!canUndo" title="撤销 (Ctrl+Z)" @click="undo">撤销</button>
        <button type="button" class="tool-btn" :disabled="!canRedo" title="重做 (Ctrl+Shift+Z)" @click="redo">
          重做
        </button>
      </div>
      <div class="header-center">
        <div class="tabs" role="tablist" aria-label="布置区域">
          <button
            v-for="tab in editorTabs"
            :key="tab.key"
            type="button"
            role="tab"
            :aria-selected="place === tab.key"
            :class="{ active: place === tab.key }"
            @click="switchPlace(tab.key)"
          >
            {{ tab.label }}
          </button>
        </div>
        <div class="mode-switch" role="group" aria-label="视图模式">
          <button type="button" :class="{ active: !previewing }" :aria-pressed="!previewing" @click="exitPreview">
            编辑
          </button>
          <button
            type="button"
            :class="{ active: previewing }"
            :aria-pressed="previewing"
            :disabled="busy"
            @click="enterPreview"
          >
            场景预览
          </button>
        </div>
      </div>
      <div class="header-right">
        <button
          v-if="isWallTab"
          type="button"
          class="tool-btn"
          :aria-pressed="showLayers"
          @click="showLayers = !showLayers"
        >
          图层 ({{ wallCount }})
        </button>
        <button type="button" class="save" :disabled="busy" @click="save">
          <span v-if="isDirty" class="dirty-dot" aria-hidden="true" />
          保存并返回
        </button>
      </div>
    </header>

    <div v-if="confirmingExit && !previewing" class="confirm-overlay" role="alertdialog" aria-label="未保存的更改">
      <div class="confirm-card">
        <span class="confirm-text">当前布置尚未保存</span>
        <div class="confirm-actions">
          <button type="button" :disabled="saving" @click="dismissConfirm">继续编辑</button>
          <button type="button" class="danger-btn" :disabled="saving" @click="discard">放弃修改</button>
          <button type="button" class="save" :disabled="busy" @click="save">保存并退出</button>
        </div>
      </div>
    </div>

    <div class="workspace" :class="{ 'has-layers': isWallTab && showLayers }">
      <div
        class="surface"
        :class="{ 'file-hover': fileHover }"
        @dragover.prevent="onDragOver"
        @dragleave="fileHover = false"
        @drop.prevent="onDropFile"
      >
        <canvas
          ref="preview"
          :width="width"
          :height="height"
          :style="{
            width: `min(100cqw, ${(100 * width) / height}cqh)`,
            cursor: hoverCursor,
          }"
          :aria-label="
            isStandeeTab
              ? selected
                ? '拖动立牌画布旋转朝向，双击归零，滚轮或拖动顶部横条调整身高，拖动右上罗盘定朝向，或拖入图片替换'
                : '点击或拖入透明 PNG 立绘上传等身立牌'
              : '拖动移动贴纸，拖动四角缩放，拖动顶部圆点旋转'
          "
          @pointerdown="start"
          @pointermove="move"
          @pointerup="end"
          @pointercancel="end"
          @lostpointercapture="end"
          @dblclick="onCanvasDblClick"
          @wheel="onCanvasWheel"
        />
      </div>

      <!-- PS 风格图层面板（列表上方为画面前景，选中不打乱层级） -->
      <aside v-if="isWallTab && showLayers" class="layers-panel" aria-label="图层列表">
        <div class="layers-head">
          <span>图层</span>
          <span class="layers-count num">{{ wallCount }} / {{ MAX_WALL_STICKERS }}</span>
        </div>
        <div v-if="wallLayers.length" class="layers-list">
          <button
            v-for="(item, idx) in wallLayers"
            :key="`${getSourceId(item.source)}-${idx}`"
            type="button"
            class="layer-row"
            :class="{ active: selected === item }"
            @click="selectLayer(item)"
          >
            <img :src="layerThumb(item)" alt="" class="layer-thumb" />
            <div class="layer-meta">
              <span class="layer-name">{{ kinds[item.kind] }}</span>
              <span class="layer-sub num">{{ Math.round(item.scale * 100) }}% · {{ Math.round((item.angle * 180) / Math.PI) }}°</span>
            </div>
          </button>
        </div>
        <p v-else class="layers-empty">暂无墙面贴纸</p>
        <div class="layers-actions">
          <button type="button" class="mini-btn" :disabled="!canMoveUp || busy" title="上移一层 (Ctrl+])" @click="moveLayer('up')">
            上移
          </button>
          <button type="button" class="mini-btn" :disabled="!canMoveDown || busy" title="下移一层 (Ctrl+[)" @click="moveLayer('down')">
            下移
          </button>
          <button type="button" class="mini-btn" :disabled="!selected || busy" title="复制图层 (Ctrl+J)" @click="duplicateSelected">
            复制
          </button>
          <button type="button" class="mini-btn danger" :disabled="!selected || busy" title="删除 (Delete)" @click="remove">
            删除
          </button>
        </div>
      </aside>
    </div>

    <footer>
      <span role="status" class="status">
        {{
          message ||
          (isStandeeTab
            ? selected
              ? `等身立牌 ${standeeHeightCm} cm · 拖动立牌画布旋转（双击归零）· 滚轮或拖顶条调身高（Shift 1cm / 5cm / 15°）· 拖右上罗盘定朝向`
              : '点击画布或直接拖入透明 PNG 角色立绘上传 · 仅保存在此浏览器'
            : selected
              ? '拖四角缩放 · 拖顶圆旋转（按住 Shift 15° 吸附）· 拖动移动（Shift 锁轴 / Alt 关吸附）· 方向键微调'
              : '点选贴纸进入自由变换 · Ctrl+Z 撤销 · Ctrl+J 复制 · Delete 删除')
        }}
      </span>

      <!-- 底部 PS 属性选项栏 -->
      <div v-if="selected" class="controls">
        <label class="ctrl-field">
          <span>样式</span>
          <select :value="kind" :disabled="busy" @change="changeKind">
            <option v-for="(label, key) in kinds" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>

        <template v-if="isWallTab">
          <label class="ctrl-field num-field">
            <span>X</span>
            <input type="number" :value="currentX" :disabled="busy" @change="setCoord('x', $event)" />
          </label>
          <label class="ctrl-field num-field">
            <span>Y</span>
            <input type="number" :value="currentY" :disabled="busy" @change="setCoord('y', $event)" />
          </label>
        </template>

        <template v-if="isStandeeTab">
          <label class="ctrl-field slider-field">
            <span>身高</span>
            <input
              type="range"
              :min="scaleMin"
              :max="scaleMax"
              :step="scaleStep"
              :value="currentScale"
              :disabled="busy"
              @input="adjustScale($event, false)"
              @change="adjustScale($event, true)"
            />
            <input
              type="number"
              class="inline-num"
              :min="Math.round(scaleMin * 168)"
              :max="Math.round(scaleMax * 168)"
              :value="standeeHeightCm"
              :disabled="busy"
              @change="setStandeeHeightCm"
            />
            <span class="unit">cm</span>
            <button
              v-for="preset in STANDEE_HEIGHT_PRESETS"
              :key="preset"
              type="button"
              class="mini-btn"
              :class="{ active: Math.abs(standeeHeightCm - preset) <= 1 }"
              :disabled="busy"
              @click="applyStandeeHeight(preset)"
            >
              {{ preset }}
            </button>
          </label>

          <label class="ctrl-field slider-field">
            <span>朝向</span>
            <input
              type="range"
              min="-180"
              max="180"
              step="1"
              :value="currentAngleDeg"
              :disabled="busy"
              @input="adjustAngle($event, false)"
              @change="adjustAngle($event, true)"
            />
            <input
              type="number"
              class="inline-num"
              min="-180"
              max="180"
              :value="currentAngleDeg"
              :disabled="busy"
              @change="setAngleDeg"
            />
            <span class="unit">°</span>
          </label>

          <div class="ctrl-group">
            <button
              v-for="preset in STANDEE_ANGLE_PRESETS"
              :key="preset.deg"
              type="button"
              class="mini-btn"
              :class="{ active: currentAngleDeg === preset.deg }"
              :disabled="busy"
              @click="applyStandeeAngle(preset.deg)"
            >
              {{ preset.label }}
            </button>
          </div>
        </template>

        <template v-else>
          <label class="ctrl-field slider-field">
            <span>缩放</span>
            <input
              type="range"
              :min="scaleMin"
              :max="scaleMax"
              :step="scaleStep"
              :value="currentScale"
              :disabled="busy"
              @input="adjustScale($event, false)"
              @change="adjustScale($event, true)"
            />
            <input
              type="number"
              class="inline-num"
              :min="Math.round(scaleMin * 100)"
              :max="Math.round(scaleMax * 100)"
              :value="currentScalePct"
              :disabled="busy"
              @change="setScalePct"
            />
            <span class="unit">%</span>
            <button type="button" class="mini-btn" :disabled="busy" @click="resetScale">100%</button>
          </label>

          <label class="ctrl-field slider-field">
            <span>角度</span>
            <input
              type="range"
              min="-180"
              max="180"
              step="1"
              :value="currentAngleDeg"
              :disabled="busy"
              @input="adjustAngle($event, false)"
              @change="adjustAngle($event, true)"
            />
            <input
              type="number"
              class="inline-num"
              min="-180"
              max="180"
              :value="currentAngleDeg"
              :disabled="busy"
              @change="setAngleDeg"
            />
            <span class="unit">°</span>
            <button type="button" class="mini-btn" :disabled="busy" @click="rotateBy(-90)">-90°</button>
            <button type="button" class="mini-btn" :disabled="busy" @click="rotateBy(0)">0°</button>
            <button type="button" class="mini-btn" :disabled="busy" @click="rotateBy(90)">+90°</button>
          </label>

          <div v-if="isWallTab" class="ctrl-group">
            <button type="button" class="mini-btn" :disabled="busy" @click="alignSelected('centerX')">水平居中</button>
            <button type="button" class="mini-btn" :disabled="busy" @click="alignSelected('centerY')">垂直居中</button>
          </div>
        </template>
      </div>

      <div class="actions">
        <input ref="chooser" hidden type="file" accept="image/png,image/jpeg,image/webp" @change="upload" />
        <button :disabled="busy" @click="chooser?.click()">
          {{ isStandeeTab && selected ? '替换立牌图片' : isStandeeTab ? '＋ 上传立牌图片' : '＋ 上传图片' }}
        </button>
        <button v-if="isWallTab" :disabled="busy || !selected" @click="duplicateSelected">复制图层</button>
        <button :disabled="busy || !selected" @click="remove">{{ isStandeeTab ? '移除立牌' : '移除选中' }}</button>
        <button :disabled="busy" @click="reset">清空全部</button>
      </div>
    </footer>
  </dialog>

  <div v-if="previewing" class="preview-bar-shell" :class="{ dark: isDark }">
    <div v-if="confirmingExit" class="preview-bar preview-confirm" role="alertdialog" aria-label="未保存的更改">
      <span class="confirm-text">当前布置尚未保存</span>
      <div class="preview-actions">
        <button type="button" :disabled="saving" @click="dismissConfirm">继续编辑</button>
        <button type="button" class="danger-btn" :disabled="saving" @click="discard">放弃修改</button>
        <button type="button" class="save" :disabled="busy" @click="save">保存并退出</button>
      </div>
    </div>
    <div v-else class="preview-bar" role="region" aria-label="场景预览控制栏">
      <span role="status" class="preview-hint">{{ message || '拖动调整镜头查看实际效果' }}</span>
      <div class="preview-actions">
        <button type="button" :disabled="saving" @click="exitPreview">← 返回编辑</button>
        <button type="button" class="danger-btn" :disabled="saving" @click="discard">放弃修改</button>
        <button type="button" class="save" :disabled="busy" @click="save">保存并退出</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
dialog[open],
.preview-bar-shell {
  --ed-bg: #dce2ea;
  --ed-ink: #1f2733;
  --ed-muted: #5a6575;
  --ed-bar: #cbd3df;
  --ed-panel: #e6ebf2;
  --ed-surface: #eef2f7;
  --ed-chip: #e4eaf2;
  --ed-mini: #d5dde8;
  --ed-line: rgba(31, 39, 51, 0.14);
  --ed-accent: #1d56d8;
  --ed-accent-ink: #ffffff;
  --ed-canvas-bg: #e8edf4;
  --ed-danger: #c62828;
  --ed-float: rgba(244, 247, 251, 0.88);
}
dialog[open].dark,
.preview-bar-shell.dark {
  --ed-bg: #1e232c;
  --ed-ink: #e8ecf2;
  --ed-muted: #98a3b3;
  --ed-bar: #28303d;
  --ed-panel: #232934;
  --ed-surface: #323b4a;
  --ed-chip: #28303d;
  --ed-mini: #394354;
  --ed-line: rgba(232, 236, 242, 0.12);
  --ed-accent: #f2bd27;
  --ed-accent-ink: #111720;
  --ed-canvas-bg: #b5b8bc;
  --ed-danger: #ff8a80;
  --ed-float: rgba(24, 30, 40, 0.84);
}
dialog[open] {
  position: fixed;
  inset: 0;
  box-sizing: border-box;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  width: 100%;
  height: 100%;
  max-width: none;
  max-height: none;
  margin: 0;
  border: 0;
  padding: env(safe-area-inset-top) 0 env(safe-area-inset-bottom);
  background: var(--ed-bg);
  color: var(--ed-ink);
  overflow: hidden;
  animation: wall-editor-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
dialog[open] *,
.preview-bar-shell * {
  box-sizing: border-box;
}
dialog[open]::backdrop {
  background: rgba(16, 20, 28, 0.45);
  animation: wall-backdrop-in 260ms ease both;
}
dialog[open] .surface canvas {
  animation: wall-canvas-in 320ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
@keyframes wall-editor-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@keyframes wall-backdrop-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@keyframes wall-canvas-in {
  from {
    opacity: 0.4;
    transform: scale(0.95);
  }
  to {
    opacity: 1;
    transform: scale(1);
  }
}
@media (prefers-reduced-motion: reduce) {
  dialog[open],
  dialog[open]::backdrop,
  dialog[open] .surface canvas {
    animation: none;
  }
}

header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.45rem 0.6rem;
  padding: 0.55rem 1rem;
  border-bottom: 1px solid var(--ed-line);
  max-width: 100%;
}
.header-left,
.header-right,
.header-center {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-width: 0;
}
.header-center {
  flex-wrap: wrap;
  justify-content: center;
}
.tool-btn {
  padding: 0.42rem 0.78rem;
  font-size: var(--mp-text-subbody);
  background: var(--ed-chip);
}
.tool-btn[aria-pressed='true'] {
  color: var(--ed-accent);
  background: var(--ed-surface);
}
.tabs,
.mode-switch {
  display: inline-flex;
  gap: 0.2rem;
  padding: 0.2rem;
  border-radius: 2rem;
  background: var(--ed-bar);
  max-width: 100%;
}
.tabs button,
.mode-switch button {
  padding: 0.38rem 0.82rem;
  background: transparent;
  white-space: nowrap;
}
.tabs button.active,
.mode-switch button.active {
  background: var(--ed-surface);
  font-weight: 600;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}
.dirty-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-inline-end: 0.3rem;
  border-radius: 50%;
  background: currentColor;
  vertical-align: middle;
}

.confirm-overlay {
  position: fixed;
  inset: 0;
  z-index: 20;
  display: grid;
  place-items: center;
  padding: 1rem;
  background: rgba(12, 16, 24, 0.46);
  backdrop-filter: blur(4px);
}
.confirm-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.85rem;
  width: min(100%, 420px);
  padding: 1rem 1.1rem;
  border: 1px solid var(--ed-line);
  border-radius: 0.95rem;
  background: var(--ed-panel);
  color: var(--ed-ink);
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.35);
}
.confirm-text {
  font-size: var(--mp-text-body);
  font-weight: 600;
  text-align: center;
}
.confirm-actions,
.preview-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.45rem;
}
.danger-btn {
  color: var(--ed-danger);
}

.preview-bar-shell {
  position: fixed;
  inset-inline: 0;
  bottom: max(0.9rem, env(safe-area-inset-bottom));
  z-index: 40;
  display: flex;
  justify-content: center;
  padding-inline: 0.75rem;
  pointer-events: none;
  color: var(--ed-ink);
}
.preview-bar {
  pointer-events: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.45rem;
  max-width: min(100%, 560px);
  padding: 0.6rem 0.85rem;
  border: 1px solid var(--ed-line);
  border-radius: 1.1rem;
  background: var(--ed-float);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.28);
  backdrop-filter: blur(12px);
}
.preview-hint {
  font-size: var(--mp-text-caption);
  color: var(--ed-muted);
  text-align: center;
}

.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
}
.workspace.has-layers {
  grid-template-columns: minmax(0, 1fr) 232px;
}
.surface {
  display: grid;
  place-items: center;
  container-type: size;
  padding: 0.65rem;
  min-width: 0;
  min-height: 0;
  transition: background-color 0.16s ease;
}
.surface.file-hover canvas {
  outline: 3px dashed var(--ed-accent);
  outline-offset: 6px;
}
canvas {
  display: block;
  height: auto;
  background: var(--ed-canvas-bg);
  box-shadow: 0 10px 34px rgba(0, 0, 0, 0.34);
  touch-action: none;
}

/* PS 风格右侧图层面板 */
.layers-panel {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  background: var(--ed-panel);
  border-inline-start: 1px solid var(--ed-line);
  min-height: 0;
}
.layers-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.65rem 0.85rem;
  font-size: var(--mp-text-subbody);
  font-weight: 600;
  border-bottom: 1px solid var(--ed-line);
}
.layers-count {
  color: var(--ed-muted);
  font-weight: 500;
}
.layers-list {
  display: flex;
  flex-direction: column;
  overflow: auto;
}
.layer-row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  width: 100%;
  padding: 0.5rem 0.75rem;
  border: 0;
  border-bottom: 1px solid var(--ed-line);
  border-radius: 0;
  background: transparent;
  text-align: left;
}
.layer-row:hover {
  background: var(--ed-chip);
}
.layer-row.active {
  background: var(--ed-surface);
}
.layer-thumb {
  width: 34px;
  height: 34px;
  object-fit: contain;
  border-radius: 4px;
  background: var(--ed-bg);
  flex-shrink: 0;
}
.layer-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.layer-name {
  font-size: var(--mp-text-subbody);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.layer-sub {
  font-size: var(--mp-text-caption);
  color: var(--ed-muted);
}
.layers-empty {
  margin: 0;
  padding: 1.5rem 0.75rem;
  font-size: var(--mp-text-subbody);
  color: var(--ed-muted);
  text-align: center;
}
.layers-actions {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.3rem;
  padding: 0.55rem;
  border-top: 1px solid var(--ed-line);
}

footer {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.45rem;
  padding: 0.55rem 1rem 0.65rem;
  border-top: 1px solid var(--ed-line);
  max-width: 100%;
  overflow-x: hidden;
}
.status {
  font-size: var(--mp-text-caption);
  color: var(--ed-muted);
  text-align: center;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.controls,
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.45rem;
  max-width: 100%;
}
.ctrl-field {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  padding: 0.24rem 0.55rem;
  border-radius: 0.55rem;
  background: var(--ed-chip);
  font-size: var(--mp-text-caption);
  max-width: 100%;
}
.ctrl-field select {
  background: transparent;
  color: inherit;
  border: 0;
  font: inherit;
  cursor: pointer;
}
.num-field input,
.inline-num {
  width: 3.3rem;
  padding: 0.14rem 0.28rem;
  border: 1px solid var(--ed-line);
  border-radius: 4px;
  background: var(--ed-panel);
  color: inherit;
  font: inherit;
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.unit {
  color: var(--ed-muted);
  margin-inline-start: -0.15rem;
}
.slider-field input[type='range'] {
  width: min(6.5rem, 22vw);
  accent-color: var(--ed-accent);
}
.ctrl-group {
  display: inline-flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0.3rem;
  max-width: 100%;
}

button {
  background: var(--ed-surface);
  color: inherit;
  border: 0;
  border-radius: 2rem;
  padding: 0.46rem 0.88rem;
  font-size: var(--mp-text-subbody);
  cursor: pointer;
}
.mini-btn {
  padding: 0.24rem 0.48rem;
  border-radius: 6px;
  font-size: var(--mp-text-caption);
  background: var(--ed-mini);
}
.mini-btn.active {
  background: var(--ed-accent);
  color: var(--ed-accent-ink);
  font-weight: 600;
}
.mini-btn.danger:hover:not(:disabled) {
  color: #ffb4a9;
}
button:disabled {
  opacity: 0.45;
  cursor: default;
}
.save {
  background: var(--ed-accent);
  color: var(--ed-accent-ink);
  font-weight: 600;
}
.num {
  font-variant-numeric: tabular-nums;
}

@media (max-width: 780px) {
  .workspace.has-layers {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) 172px;
  }
  .layers-panel {
    border-inline-start: 0;
    border-top: 1px solid var(--ed-line);
  }
  header {
    padding: 0.4rem 0.5rem;
    gap: 0.35rem 0.4rem;
    justify-content: space-between;
  }
  .header-left,
  .header-right {
    gap: 0.28rem;
  }
  .header-center {
    order: 3;
    width: 100%;
    gap: 0.35rem;
  }
  .tabs button,
  .mode-switch button {
    padding: 0.32rem 0.62rem;
    font-size: var(--mp-text-caption);
  }
  .tool-btn {
    padding: 0.34rem 0.54rem;
    font-size: var(--mp-text-caption);
  }
  footer {
    padding: 0.4rem 0.45rem 0.5rem;
    gap: 0.35rem;
  }
  .status {
    font-size: var(--mp-text-caption);
  }
  .ctrl-field {
    padding: 0.22rem 0.42rem;
    gap: 0.28rem;
    font-size: var(--mp-text-caption);
  }
  .slider-field input[type='range'] {
    width: min(5.2rem, 24vw);
  }
  button {
    padding: 0.38rem 0.62rem;
    font-size: var(--mp-text-caption);
  }
  .preview-bar {
    width: 100%;
    padding: 0.52rem 0.65rem;
    border-radius: 0.9rem;
  }
}
</style>
