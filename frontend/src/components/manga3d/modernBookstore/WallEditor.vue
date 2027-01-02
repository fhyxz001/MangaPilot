<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, triggerRef } from 'vue'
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

const emit = defineEmits<{ refresh: [] }>()
type Sticker = Awaited<ReturnType<typeof makeSticker>>
const dialog = ref<HTMLDialogElement>()
const preview = ref<HTMLCanvasElement>()
const chooser = ref<HTMLInputElement>()
const board = document.createElement('canvas')
board.width = width
board.height = height
paintPlaster(board)
const selected = shallowRef<Sticker>()
const place = ref<Place>('wall')
const kind = ref<Kind>('sticker')
const busy = ref(true)
const saving = ref(false)
const message = ref('正在加载装饰…')
let saved: Sticker[] = []
let draft: Sticker[] = []
let session = 0
let drag: { id: number; dx: number; dy: number } | undefined
let raf = 0

const editorTabs: Array<{ key: 'wall' | 'standee'; label: string }> = [
  { key: 'wall', label: '后墙贴纸' },
  { key: 'standee', label: '等身立牌' },
]

const isStandeeTab = computed(() => place.value === 'standee')
const scaleMin = computed(() => (isStandeeTab.value ? 0.5 : 0.4))
const scaleMax = computed(() => (isStandeeTab.value ? 1.4 : 2.5))
const scaleStep = computed(() => (isStandeeTab.value ? 0.02 : 0.05))
const currentScale = computed(() => selected.value?.scale ?? 1)
const currentAngleDeg = computed(() => Math.round((((selected.value?.angle ?? 0) * 180) / Math.PI) * 1) )
const standeeHeightCm = computed(() => Math.round(168 * currentScale.value))

function normalizeAngle(rad: number) {
  let deg = Math.round((rad * 180) / Math.PI)
  while (deg > 180) deg -= 360
  while (deg < -180) deg += 360
  return (deg * Math.PI) / 180
}

// 书架与展台共用示意台面；等身立牌使用独立落地底座与朝向罗盘预览。
function propBounds(item: Sticker) {
  const factor = Math.min(730 / item.canvas.height, 790 / item.canvas.width) * item.scale
  const w = item.canvas.width * factor
  const h = item.canvas.height * factor
  return { w, h, travel: (width - w) / 2 - 100 }
}

function drawStandeePreview(ctx: CanvasRenderingContext2D) {
  const floorY = height - 118
  ctx.save()
  // 浅灰白日系零售店背景与瓷砖地面线
  const wallGrad = ctx.createLinearGradient(0, 0, 0, floorY)
  wallGrad.addColorStop(0, '#eef1f6')
  wallGrad.addColorStop(1, '#dfe4ec')
  ctx.fillStyle = wallGrad
  ctx.fillRect(0, 0, width, floorY)
  ctx.fillStyle = '#cfd5df'
  ctx.fillRect(0, floorY, width, height - floorY)
  ctx.fillStyle = '#8d96a4'
  ctx.fillRect(0, floorY, width, 6)

  const item = selected.value
  if (!item) {
    ctx.fillStyle = '#826e58'
    ctx.textAlign = 'center'
    ctx.font = '50px sans-serif'
    ctx.fillText('等身立牌 · 上传自定义角色立绘（推荐透明 PNG）', width / 2, height / 2 - 20)
    ctx.font = '32px sans-serif'
    ctx.fillStyle = '#9c8873'
    ctx.fillText('将摆放在书店右前侧，搭配日系钢架专区', width / 2, height / 2 + 44)
    ctx.restore()
    return
  }

  // 按标准 168cm 高度映射，缩放实时体现大小变化
  const basePx = (floorY - 120) * 0.72
  const drawH = basePx * item.scale
  const drawW = drawH * (item.canvas.width / item.canvas.height)
  const cx = width / 2

  // 椭圆亚克力底座与插槽投影
  const baseRx = Math.max(120, Math.min(340, drawW * 0.44))
  const baseRy = 22
  ctx.fillStyle = 'rgba(65, 48, 30, 0.16)'
  ctx.beginPath()
  ctx.ellipse(cx, floorY + 10, baseRx + 18, baseRy + 6, 0, 0, Math.PI * 2)
  ctx.fill()

  ctx.fillStyle = 'rgba(220, 238, 246, 0.86)'
  ctx.strokeStyle = 'rgba(130, 168, 184, 0.85)'
  ctx.lineWidth = 4
  ctx.beginPath()
  ctx.ellipse(cx, floorY + 2, baseRx, baseRy, 0, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  ctx.drawImage(item.canvas, cx - drawW / 2, floorY - drawH, drawW, drawH)

  // 右上角俯视朝向示意盘（展示立牌在 3D 书店中的旋转角）
  const r = 92
  const px = width - 160
  const py = 152
  ctx.fillStyle = 'rgba(255, 252, 246, 0.9)'
  ctx.strokeStyle = '#9a8064'
  ctx.lineWidth = 3
  ctx.beginPath()
  ctx.arc(px, py, r, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  ctx.fillStyle = '#78624c'
  ctx.font = '24px sans-serif'
  ctx.textAlign = 'center'
  ctx.fillText('入口', px, py + r + 32)
  ctx.fillText(`朝向 ${Math.round((item.angle * 180) / Math.PI)}°`, px, py - r - 16)

  // 立牌正面对方向箭头（向上=背墙，向下=默认面向入口镜头）
  ctx.save()
  ctx.translate(px, py)
  ctx.rotate(-item.angle)
  ctx.strokeStyle = '#594432'
  ctx.lineWidth = 10
  ctx.beginPath()
  ctx.moveTo(-48, 0)
  ctx.lineTo(48, 0)
  ctx.stroke()
  ctx.fillStyle = '#b45c3c'
  ctx.beginPath()
  ctx.moveTo(0, 56)
  ctx.lineTo(-14, 24)
  ctx.lineTo(14, 24)
  ctx.closePath()
  ctx.fill()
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

function draw(target = preview.value) {
  if (!target) return
  const ctx = target.getContext('2d')!
  // 只在提交场景贴图时合成墙面，编辑拖动不重绘光照和颗粒。
  if (target === board) paintPlaster(board)
  else ctx.clearRect(0, 0, width, height)
  if (target !== board && place.value !== 'wall') return drawProp(ctx)
  for (const item of target === board ? saved : draft) {
    if (item.place !== 'wall') continue
    const { x, y, canvas, scale, angle } = item
    const w = canvas.width * scale
    const h = canvas.height * scale
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(angle)
    ctx.shadowColor = 'rgba(45,29,12,.34)'
    ctx.shadowBlur = 7
    ctx.shadowOffsetY = 4
    ctx.drawImage(canvas, -w / 2, -h / 2, w, h)
    if (target !== board && selected.value === item) {
      ctx.shadowColor = 'transparent'
      ctx.shadowBlur = 0
      ctx.shadowOffsetY = 0
      ctx.strokeStyle = '#89633f'
      ctx.setLineDash([12, 8])
      ctx.lineWidth = 4
      ctx.strokeRect(-w / 2, -h / 2, w, h)
      // 顶部旋转指示点，方便确认贴纸正方向
      ctx.fillStyle = '#89633f'
      ctx.beginPath()
      ctx.arc(0, -h / 2 - 22, 10, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.restore()
  }
  if (target === board) emit('refresh')
}

// 拖动与滑块调节只在下一帧重绘一次，既不重新解码图片也不触发三维场景刷新。
function scheduleDraw() {
  if (!raf)
    raf = requestAnimationFrame(() => {
      raf = 0
      draw()
    })
}

function switchPlace(next: Place) {
  drag = undefined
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

function open(initialPlace: Place = 'wall') {
  session++
  draft = saved.map(item => ({ ...item }))
  dialog.value?.showModal()
  switchPlace(initialPlace)
}

async function reload() {
  try {
    const items = await wallStorage().catch(() => defaults)
    saved = await Promise.all(items.map(makeSticker))
    draw(board)
    if (dialog.value?.open) {
      draft = saved.map(item => ({ ...item }))
      switchPlace(place.value)
    }
    message.value = ''
  } catch {
    message.value = '装饰读取失败，可以清空重来或重新上传。'
  } finally {
    busy.value = false
  }
}

defineExpose({ board, open, getProps, getStandee, reload })

onMounted(reload)
onBeforeUnmount(() => cancelAnimationFrame(raf))

function point(e: PointerEvent) {
  const rect = preview.value!.getBoundingClientRect()
  return { x: ((e.clientX - rect.left) * width) / rect.width, y: ((e.clientY - rect.top) * height) / rect.height }
}

function start(e: PointerEvent) {
  if (busy.value || drag || e.button !== 0) return
  if (place.value === 'standee') return
  const { x, y } = point(e)
  if (place.value !== 'wall') {
    const item = selected.value
    if (!item) return
    preview.value!.setPointerCapture(e.pointerId)
    drag = { id: e.pointerId, dx: x - item.offset * propBounds(item).travel, dy: 0 }
    return
  }
  const item = [...draft].reverse().find(({ canvas, ctx, x: cx, y: cy, scale, angle, place }) => {
    if (place !== 'wall') return false
    // 逆旋转指针坐标到贴纸局部坐标系，确保任意角度和缩放都可精准选中。
    const dx = x - cx
    const dy = y - cy
    const cos = Math.cos(-angle)
    const sin = Math.sin(-angle)
    const lx = (dx * cos - dy * sin) / scale
    const ly = (dx * sin + dy * cos) / scale
    const u = Math.floor(lx + canvas.width / 2)
    const v = Math.floor(ly + canvas.height / 2)
    return u >= 0 && v >= 0 && u < canvas.width && v < canvas.height && ctx.getImageData(u, v, 1, 1).data[3] > 30
  })
  selected.value = item
  if (item) {
    kind.value = item.kind
    draft.splice(draft.indexOf(item), 1)
    draft.push(item)
    preview.value!.setPointerCapture(e.pointerId)
    drag = { id: e.pointerId, dx: x - item.x, dy: y - item.y }
  }
  draw()
}

function clampPosition(item: Sticker, x: number, y: number) {
  const hw = (item.canvas.width * item.scale) / 2
  const hh = (item.canvas.height * item.scale) / 2
  const cos = Math.abs(Math.cos(item.angle))
  const sin = Math.abs(Math.sin(item.angle))
  const extW = hw * cos + hh * sin
  const extH = hw * sin + hh * cos
  const minX = Math.min(extW, width / 2)
  const maxX = Math.max(width - extW, width / 2)
  const minY = Math.min(extH, height / 2)
  const maxY = Math.max(height - extH, height / 2)
  item.x = Math.max(minX, Math.min(maxX, x))
  item.y = Math.max(minY, Math.min(maxY, y))
}

function adjustScale(event: Event) {
  const item = selected.value
  if (!item) return
  item.scale = (event.target as HTMLInputElement).valueAsNumber
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  scheduleDraw()
}

function adjustAngle(event: Event) {
  const item = selected.value
  if (!item) return
  item.angle = ((event.target as HTMLInputElement).valueAsNumber * Math.PI) / 180
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  scheduleDraw()
}

function rotateBy(deltaDeg: number) {
  const item = selected.value
  if (!item) return
  item.angle = deltaDeg === 0 ? 0 : normalizeAngle(item.angle + (deltaDeg * Math.PI) / 180)
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  scheduleDraw()
}

function resetScale() {
  const item = selected.value
  if (!item) return
  item.scale = 1
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  scheduleDraw()
}

function move(e: PointerEvent) {
  const item = selected.value
  if (!drag || e.pointerId !== drag.id || !item || busy.value) return
  const { x, y } = point(e)
  if (item.place === 'wall') clampPosition(item, x - drag.dx, y - drag.dy)
  else if (item.place !== 'standee') {
    item.offset = Math.max(-1, Math.min(1, (x - drag.dx) / propBounds(item).travel))
    triggerRef(selected)
  }
  scheduleDraw()
}

function end(e: PointerEvent) {
  if (drag?.id === e.pointerId) drag = undefined
}

function remove() {
  draft = draft.filter(item => item !== selected.value)
  selected.value = undefined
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
    if (current !== session || !dialog.value?.open) return
    if (changed.place === 'wall') clampPosition(changed, item.x, item.y)
    draft[draft.indexOf(item)] = changed
    selected.value = changed
    message.value = ''
    draw()
  } catch {
    kind.value = item.kind
    message.value = '样式生成失败，已保留原图。'
  } finally {
    busy.value = false
  }
}

async function upload() {
  const input = chooser.value!
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  const old = place.value === 'wall' ? undefined : selected.value
  if (place.value === 'wall' && draft.filter(item => item.place === 'wall').length >= 24) {
    message.value = '最多放置 24 张墙饰，请先移除一张。'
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
    if (current !== session || !dialog.value?.open) return
    if (old) draft[draft.indexOf(old)] = item
    else draft.push(item)
    selected.value = item
    kind.value = item.kind
    message.value = ''
    draw()
  } catch (error) {
    message.value =
      error instanceof Error && error.message.startsWith('请选择') ? error.message : '图片无法读取，请换一张。'
  } finally {
    busy.value = false
  }
}

async function reset() {
  busy.value = true
  const current = session
  try {
    const restored = await Promise.all(defaults.map(makeSticker))
    if (current !== session || !dialog.value?.open) return
    draft = restored
    switchPlace(place.value)
    message.value = '保存后清空所有墙贴和立牌，取消可撤销。'
  } catch {
    message.value = '重置失败。'
  } finally {
    busy.value = false
  }
}

async function save() {
  busy.value = true
  saving.value = true
  try {
    await wallStorage(
      draft.map(({ source, x, y, size, angle, kind, place, scale, offset }) => ({
        source,
        x,
        y,
        size,
        angle,
        kind,
        place,
        scale,
        offset,
      })),
    )
    saved = draft
    draw(board)
    dialog.value?.close()
  } catch {
    message.value = '本机保存失败，请检查浏览器存储权限和可用空间。'
  } finally {
    saving.value = false
    busy.value = false
  }
}

function close() {
  cancelAnimationFrame(raf)
  raf = 0
  drag = undefined
  selected.value = undefined
  draft = []
  message.value = ''
}
</script>

<template>
  <dialog ref="dialog" aria-label="布置书店装饰" @close="close" @cancel="saving && $event.preventDefault()">
    <header>
      <button :disabled="saving" @click="dialog?.close()">取消</button>
      <div class="tabs" role="tablist" aria-label="布置区域">
        <button
          v-for="tab in editorTabs"
          :key="tab.key"
          role="tab"
          :aria-selected="place === tab.key"
          :class="{ active: place === tab.key }"
          @click="switchPlace(tab.key)"
        >
          {{ tab.label }}
        </button>
      </div>
      <button class="save" :disabled="busy" @click="save">保存并返回</button>
    </header>
    <div class="surface">
      <canvas
        ref="preview"
        :width="width"
        :height="height"
        :style="{ width: `min(100cqw, ${(100 * width) / height}cqh)` }"
        :class="{ static: isStandeeTab }"
        :aria-label="isStandeeTab ? '等身立牌预览' : '拖动贴纸调整位置'"
        @pointerdown="start"
        @pointermove="move"
        @pointerup="end"
        @pointercancel="end"
        @lostpointercapture="end"
      />
    </div>
    <footer>
      <span role="status" class="status">
        {{
          message ||
          (isStandeeTab
            ? selected
              ? `等身立牌高度约 ${standeeHeightCm} cm · 拖动滑块调整大小与 3D 朝向`
              : '上传透明 PNG 角色立绘效果最佳 · 仅保存在此浏览器'
            : selected
              ? '拖动调整位置 · 使用下方滑块缩放和旋转'
              : '点选贴纸可放大或旋转 · 仅保存在此浏览器')
        }}
      </span>

      <div v-if="selected" class="controls">
        <label class="ctrl-field">
          <span>样式</span>
          <select :value="kind" :disabled="busy" @change="changeKind">
            <option v-for="(label, key) in kinds" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label class="ctrl-field slider-field">
          <span>{{ isStandeeTab ? `缩放 (${standeeHeightCm}cm)` : `缩放 (${Math.round(currentScale * 100)}%)` }}</span>
          <input
            type="range"
            :min="scaleMin"
            :max="scaleMax"
            :step="scaleStep"
            :value="currentScale"
            :disabled="busy"
            @input="adjustScale"
          />
          <button type="button" class="mini-btn" :disabled="busy" @click="resetScale">100%</button>
        </label>
        <label class="ctrl-field slider-field">
          <span>{{ isStandeeTab ? `朝向 (${currentAngleDeg}°)` : `旋转 (${currentAngleDeg}°)` }}</span>
          <input
            type="range"
            min="-180"
            max="180"
            step="1"
            :value="currentAngleDeg"
            :disabled="busy"
            @input="adjustAngle"
          />
          <button type="button" class="mini-btn" :disabled="busy" @click="rotateBy(-90)">-90°</button>
          <button type="button" class="mini-btn" :disabled="busy" @click="rotateBy(0)">回正</button>
          <button type="button" class="mini-btn" :disabled="busy" @click="rotateBy(90)">+90°</button>
        </label>
      </div>

      <div class="actions">
        <input ref="chooser" hidden type="file" accept="image/png,image/jpeg,image/webp" @change="upload" />
        <button :disabled="busy" @click="chooser?.click()">
          {{ isStandeeTab && selected ? '替换立牌图片' : isStandeeTab ? '＋ 上传立牌图片' : '＋ 上传图片' }}
        </button>
        <button :disabled="busy || !selected" @click="remove">{{ isStandeeTab ? '移除立牌' : '移除选中' }}</button>
        <button :disabled="busy" @click="reset">清空全部</button>
      </div>
    </footer>
  </dialog>
</template>

<style scoped>
dialog[open] {
  position: fixed;
  inset: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  width: 100%;
  height: 100%;
  max-width: none;
  max-height: none;
  margin: 0;
  border: 0;
  padding: env(safe-area-inset-top) 0 env(safe-area-inset-bottom);
  background: #e7dfd2;
  color: #443c30;
  animation: wall-editor-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both;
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
header,
footer {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.65rem 1rem;
}
header {
  justify-content: space-between;
}
.tabs {
  display: inline-flex;
  gap: 0.25rem;
  padding: 0.2rem;
  border-radius: 2rem;
  background: #d8cebe;
}
.tabs button {
  padding: 0.45rem 0.9rem;
  background: transparent;
}
.tabs button.active {
  background: #fffcf6;
  font-weight: 600;
  box-shadow: 0 2px 6px #3825051a;
}
footer {
  flex-direction: column;
  gap: 0.55rem;
}
.status {
  font-size: 0.82rem;
  text-align: center;
}
.controls,
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.55rem;
}
.ctrl-field {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.3rem 0.65rem;
  border-radius: 1.5rem;
  background: #f5efe4;
  font-size: 0.8rem;
}
.ctrl-field select {
  background: transparent;
  color: inherit;
  border: 0;
  font: inherit;
  cursor: pointer;
}
.slider-field input[type='range'] {
  width: min(8.5rem, 28vw);
  accent-color: #594432;
}
button {
  background: #fffcf6;
  color: inherit;
  border: 0;
  border-radius: 2rem;
  padding: 0.55rem 0.95rem;
  font-size: 0.84rem;
  cursor: pointer;
}
.mini-btn {
  padding: 0.25rem 0.5rem;
  font-size: 0.74rem;
  background: #e9e0d1;
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
.save {
  background: #594432;
  color: white;
}
.surface {
  display: grid;
  place-items: center;
  container-type: size;
}
canvas {
  display: block;
  height: auto;
  background: radial-gradient(ellipse at top, #fffdf7, #efe9dd);
  box-shadow: 0 4px 24px #38250519;
  touch-action: none;
  cursor: grab;
}
canvas.static {
  cursor: default;
}
canvas:not(.static):active {
  cursor: grabbing;
}
@media (max-width: 600px) {
  header {
    padding: 0.55rem 0.5rem;
    gap: 0.35rem;
  }
  footer {
    padding: 0.55rem 0.35rem;
  }
  .ctrl-field {
    padding: 0.28rem 0.55rem;
  }
  button {
    padding-inline: 0.7rem;
  }
}
</style>
