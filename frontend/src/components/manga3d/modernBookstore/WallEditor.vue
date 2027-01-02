<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef, triggerRef } from 'vue'
import {
  defaults,
  height,
  importSticker,
  kinds,
  makeSticker,
  places,
  wallStorage,
  width,
  type Kind,
  type Place,
  type PropImage,
} from './wallStickers'
import { paintPlaster } from './plaster'
import { setWallBounds } from './posters'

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
const message = ref('正在加载墙贴…')
let saved: Sticker[] = []
let draft: Sticker[] = []
let session = 0
let drag: { id: number; dx: number; dy: number } | undefined
let raf = 0

// 书架与展台共用一张示意台面，横向偏移按可用范围归一化。
function propBounds(item: Sticker) {
  const factor = Math.min(730 / item.canvas.height, 790 / item.canvas.width) * item.scale
  const w = item.canvas.width * factor
  const h = item.canvas.height * factor
  return { w, h, travel: (width - w) / 2 - 100 }
}
function drawProp(ctx: CanvasRenderingContext2D) {
  const y = height - 110
  ctx.save()
  ctx.fillStyle = '#ccaa84'
  ctx.fillRect(60, y, width - 120, 42)
  ctx.fillStyle = '#956e50'
  ctx.fillRect(60, y + 42, width - 120, 10)
  const item = selected.value
  if (!item) {
    ctx.fillStyle = '#877360'
    ctx.textAlign = 'center'
    ctx.font = '54px sans-serif'
    ctx.fillText(`${places[place.value]} · 上传图片添加摆件`, width / 2, height / 2)
  } else {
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
    const { x, y, canvas, scale } = item
    const w = canvas.width * scale
    const h = canvas.height * scale
    const left = x - w / 2
    const top = y - h / 2
    ctx.drawImage(canvas, left, top, w, h)
    if (target !== board && selected.value === item) {
      ctx.strokeStyle = '#89633f'
      ctx.setLineDash([12, 8])
      ctx.lineWidth = 3
      ctx.strokeRect(left, top, w, h)
    }
  }
  if (target === board) {
    setWallBounds(board, saved)
    emit('refresh')
  }
}
// 拖动只在下一帧重绘一次，既不重新处理图片也不触发三维场景刷新。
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
    if (place !== 'wall') props.push({ place, canvas, scale, kind, offset })
  }
  return props
}
function open() {
  session++
  draft = saved.map(item => ({ ...item }))
  dialog.value?.showModal()
  switchPlace('wall')
}
defineExpose({ board, open, getProps })

onMounted(async () => {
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
    message.value = '装饰读取失败，可以恢复默认或重新上传。'
  } finally {
    busy.value = false
  }
})
onBeforeUnmount(() => cancelAnimationFrame(raf))

function point(e: PointerEvent) {
  const rect = preview.value!.getBoundingClientRect()
  return { x: ((e.clientX - rect.left) * width) / rect.width, y: ((e.clientY - rect.top) * height) / rect.height }
}
function start(e: PointerEvent) {
  if (busy.value || drag || e.button !== 0) return
  const { x, y } = point(e)
  if (place.value !== 'wall') {
    const item = selected.value
    if (!item) return
    preview.value!.setPointerCapture(e.pointerId)
    drag = { id: e.pointerId, dx: x - item.offset * propBounds(item).travel, dy: 0 }
    return
  }
  const item = [...draft].reverse().find(({ canvas, ctx, x: cx, y: cy, scale, place }) => {
    if (place !== 'wall') return false
    const u = Math.floor((x - cx) / scale + canvas.width / 2)
    const v = Math.floor((y - cy) / scale + canvas.height / 2)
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
  const halfW = (item.canvas.width * item.scale) / 2
  const halfH = (item.canvas.height * item.scale) / 2
  item.x = Math.max(halfW, Math.min(width - halfW, x))
  item.y = Math.max(halfH, Math.min(height - halfH, y))
}
function adjust(field: 'scale' | 'offset', event: Event) {
  const item = selected.value
  if (!item) return
  item[field] = (event.target as HTMLInputElement).valueAsNumber
  if (item.place === 'wall') clampPosition(item, item.x, item.y)
  triggerRef(selected)
  scheduleDraw()
}
function move(e: PointerEvent) {
  const item = selected.value
  if (!drag || e.pointerId !== drag.id || !item || busy.value) return
  const { x, y } = point(e)
  if (item.place === 'wall') clampPosition(item, x - drag.dx, y - drag.dy)
  else {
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
    clampPosition(changed, item.x, item.y)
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
  message.value = '正在制作装饰…'
  const current = session
  try {
    const source = await importSticker(file)
    const item = await makeSticker({
      source,
      x: width / 2,
      y: height / 2,
      size: 490,
      angle: 0,
      place: place.value,
      kind: kind.value,
      scale: old?.scale,
      offset: old?.offset,
    })
    if (current !== session || !dialog.value?.open) return
    if (old) draft[draft.indexOf(old)] = item
    else draft.push(item)
    selected.value = item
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
    switchPlace('wall')
    message.value = '保存后恢复默认墙贴并清空所有摆件，取消可撤销。'
  } catch {
    message.value = '默认贴纸加载失败。'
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
  <dialog ref="dialog" aria-label="编辑书店贴纸墙" @close="close" @cancel="saving && $event.preventDefault()">
    <header>
      <button :disabled="saving" @click="dialog?.close()">取消</button>
      <strong>贴纸墙</strong>
      <button class="save" :disabled="busy" @click="save">保存并返回</button>
    </header>
    <div class="surface">
      <canvas
        ref="preview"
        :width="width"
        :height="height"
        :style="{ width: `min(100cqw, ${(100 * width) / height}cqh)` }"
        aria-label="拖动贴纸调整位置"
        @pointerdown="start"
        @pointermove="move"
        @pointerup="end"
        @pointercancel="end"
        @lostpointercapture="end"
      />
    </div>
    <footer>
      <span role="status">{{ message || '拖动贴纸调整位置 · 仅保存在此浏览器' }}</span>
      <select aria-label="墙饰样式" :value="kind" :disabled="busy" @change="changeKind">
        <option v-for="(name, key) in kinds" :key="key" :value="key">{{ name }}</option>
      </select>
      <input
        v-if="selected"
        type="range"
        aria-label="墙饰缩放"
        :value="selected.scale"
        min="0.4"
        max="1.5"
        step="0.05"
        :disabled="busy"
        @input="adjust('scale', $event)"
      />
      <input ref="chooser" hidden type="file" accept="image/png,image/jpeg,image/webp" @change="upload" />
      <button :disabled="busy" @click="chooser?.click()">＋ 上传图片</button>
      <button :disabled="busy || !selected" @click="remove">移除选中</button>
      <button :disabled="busy" @click="reset">恢复默认</button>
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
}
header,
footer {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.75rem 1rem;
}
header {
  justify-content: space-between;
}
footer {
  justify-content: center;
  flex-wrap: wrap;
}
footer span {
  flex-basis: 100%;
  font-size: 0.82rem;
  text-align: center;
}
button {
  background: #fffcf6;
  color: inherit;
  border-radius: 2rem;
  padding: 0.65rem 0.95rem;
  font-size: 0.85rem;
  cursor: pointer;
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
canvas:active {
  cursor: grabbing;
}
@media (max-width: 480px) {
  footer {
    padding: 0.6rem 0.25rem;
    gap: 0.35rem;
  }
  button {
    padding-inline: 0.7rem;
  }
}
</style>
