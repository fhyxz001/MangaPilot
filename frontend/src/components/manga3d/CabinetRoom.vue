<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { generateFrontCoverCanvas } from './coverArt'
import type { ShelfBookData, StageMood } from './types'

/** 每本书只出现一次；排序始终使用父级本页书单的索引。 */
const props = defineProps<{
  books: ShelfBookData[]
  mood: StageMood
  featured: boolean
  focusId: string
  quality: 'low' | 'standard' | 'high'
  arranging: boolean
}>()
const emit = defineEmits<{
  select: [book: ShelfBookData]
  hoverChange: [book: ShelfBookData | null]
  move: [fromIndex: number, toIndex: number]
}>()
const room = ref<HTMLElement>()
const width = ref(960)
const height = ref(680)
const picked = ref('')
const target = ref('')
const failed = ref(new Set<string>())
const selectedIndex = computed(() => props.books.findIndex(book => book.id === picked.value))
const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
const available = computed(() => Math.max(160, width.value - (width.value < 600 ? 38 : 80)))
// 每层优先填满整本书，留出层板与翻起书签的空间。精选模式只展示正面。
const bookHeight = computed(() => {
  const compact = width.value < 600
  const levels = props.featured || width.value > height.value * 1.6 ? 2 : 3
  const ideal = Math.min(props.featured ? 298 : 260, Math.max(128, height.value / levels - 60))
  const minColumns = compact ? (props.featured ? 2 : 3) : props.featured ? 3 : 4
  const columns = Math.max(minColumns, Math.round(available.value / (ideal * 0.8)))
  return Math.floor(Math.min(ideal, available.value / columns / 0.8))
})
const rows = computed(() => {
  const layers: { book: ShelfBookData; index: number; spine: boolean }[][] = []
  const coverWidth = bookHeight.value * 0.8
  const spineWidth = Math.max(40, bookHeight.value * 0.23)
  let index = 0
  while (index < props.books.length) {
    const layer = []
    let left = available.value
    while (index < props.books.length) {
      const spine: boolean = !props.featured && layers.length > 0 && (layer.length + layers.length) % 5 !== 0
      const size = spine ? spineWidth : coverWidth
      if (left + 0.001 < size && layer.length) break
      left -= size
      layer.push({ book: props.books[index], index, spine })
      index++
    }
    layers.push(layer)
  }
  return layers
})

let resize: ResizeObserver | undefined
let visible: IntersectionObserver | undefined
const pending = new Map<HTMLCanvasElement, ShelfBookData>()
// 缺图时复用 3D 书衣，仅在进入视口后绘制并缩小，避免缓存整批大画布。
function print(canvas: HTMLCanvasElement) {
  const book = pending.get(canvas)
  if (!book) return
  pending.delete(canvas)
  visible?.unobserve(canvas)
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const art = generateFrontCoverCanvas(book)
  canvas.width = props.quality === 'low' ? 160 : props.quality === 'high' ? 420 : 280
  canvas.height = Math.round((canvas.width * art.height) / art.width)
  ctx.drawImage(art, 0, 0, canvas.width, canvas.height)
}
const vPrint = {
  mounted(canvas: HTMLCanvasElement, { value }: { value: ShelfBookData }) {
    pending.set(canvas, value)
    if (typeof IntersectionObserver === 'undefined') return print(canvas)
    visible ??= new IntersectionObserver(entries => {
      for (const entry of entries) if (entry.isIntersecting) print(entry.target as HTMLCanvasElement)
    })
    visible.observe(canvas)
  },
  unmounted(canvas: HTMLCanvasElement) {
    pending.delete(canvas)
    visible?.unobserve(canvas)
  },
}
function slot(index: number) {
  return room.value?.querySelector<HTMLButtonElement>(`[data-book-index="${index}"]`)
}
function reveal() {
  const index = props.books.findIndex(book => book.id === props.focusId)
  if (index < 0) return
  slot(index)?.scrollIntoView?.({ block: 'nearest', inline: 'nearest', behavior: reduced() ? 'instant' : 'smooth' })
}
// 翻页从顶层开始；本页重新陈列时保留当前位置。
watch(
  () => props.books,
  (next, old) => {
    if (room.value && !next.some(book => book.id === old[0]?.id)) room.value.scrollTop = 0
  },
)
watch([() => props.focusId, rows], reveal, { flush: 'post' })
onMounted(() => {
  if (!room.value) return
  if (typeof ResizeObserver !== 'undefined') {
    resize = new ResizeObserver(([entry]) => {
      width.value = entry.contentRect.width
      height.value = entry.contentRect.height
    })
    resize.observe(room.value)
  }
  reveal()
})
onBeforeUnmount(() => {
  resize?.disconnect()
  visible?.disconnect()
  pending.clear()
})
function cancel() {
  picked.value = ''
  target.value = ''
}
watch([() => props.arranging, () => props.books.map(book => book.id).join('|')], cancel)
function place(index: number) {
  const from = selectedIndex.value
  cancel()
  if (from >= 0 && from !== index) emit('move', from, index)
}
function activate(index: number) {
  const book = props.books[index]
  if (!props.arranging) return emit('select', book)
  if (selectedIndex.value < 0) picked.value = book.id
  else place(index)
}
// 触屏使用浏览器原生滚动。鼠标超过阈值才转为拖动，避免把点击误判为拖动。
let pan: { id: number; start: number; top: number } | undefined
function startPan(event: PointerEvent) {
  const el = room.value
  if (
    !el ||
    event.pointerType !== 'mouse' ||
    event.button !== 0 ||
    props.arranging ||
    el.scrollHeight <= el.clientHeight
  )
    return
  pan = { id: event.pointerId, start: event.clientY, top: el.scrollTop }
}
function dragPan(event: PointerEvent) {
  const el = room.value
  if (!el || !pan || pan.id !== event.pointerId) return
  if (!event.buttons) {
    pan = undefined
    return
  }
  const delta = event.clientY - pan.start
  if (!el.hasPointerCapture(pan.id)) {
    if (Math.abs(delta) < 5) return
    el.setPointerCapture(pan.id)
  }
  el.scrollTop = pan.top - delta
}
function navigate(e: KeyboardEvent, row: number, col: number, index: number) {
  if (e.key === 'Escape' && picked.value) {
    e.stopPropagation()
    cancel()
    return
  }
  let next: number | undefined
  if (e.key === 'ArrowRight') next = index + 1
  if (e.key === 'ArrowLeft') next = index - 1
  if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
    const layer = rows.value[row + (e.key === 'ArrowUp' ? -1 : 1)]
    next = layer?.[Math.min(layer.length - 1, col)].index
  }
  if (next === undefined) return
  e.preventDefault()
  e.stopPropagation()
  slot(next)?.focus()
}
</script>

<template>
  <div
    ref="room"
    class="cabinet"
    :class="[mood, quality, { featured, arranging }]"
    :style="{ '--height': `${bookHeight}px` }"
    role="region"
    :aria-label="featured ? '精选展柜' : '藏书室'"
    @pointerdown="startPan"
    @pointermove="dragPan"
    @pointerup="pan = undefined"
    @pointercancel="pan = undefined"
  >
    <div v-for="(layer, r) in rows" :key="r" class="layer">
      <button
        v-for="({ book, index, spine }, c) in layer"
        :key="book.id"
        :data-book-index="index"
        type="button"
        class="slot"
        :class="{ spine, located: book.id === focusId, picked: book.id === picked, drop: book.id === target }"
        :title="`${book.title} · ${book.volumeLabel}`"
        :aria-label="`${book.title} · ${book.volumeLabel}`"
        :aria-pressed="arranging ? picked === book.id : undefined"
        :draggable="arranging"
        :style="{ '--paper': book.bgPrimary, '--ink': book.secondaryAccent, '--foil': book.accent }"
        @click="activate(index)"
        @keydown="navigate($event, r, c, index)"
        @mouseenter="emit('hoverChange', book)"
        @mouseleave="emit('hoverChange', null)"
        @focus="emit('hoverChange', book)"
        @blur="emit('hoverChange', null)"
        @dragstart="picked = book.id"
        @dragover.prevent="target = book.id"
        @dragleave="target = ''"
        @drop.prevent="place(index)"
        @dragend="cancel"
      >
        <span class="volume" aria-hidden="true">
          <span v-if="spine" class="binding">
            <b>{{ book.volumeNumber }}</b
            ><span>{{ book.title }}</span
            ><i>MP</i>
          </span>
          <img
            v-else-if="book.coverUrl && !failed.has(book.coverUrl)"
            :key="book.coverUrl"
            loading="lazy"
            decoding="async"
            :src="book.coverUrl"
            alt=""
            draggable="false"
            @error="book.coverUrl && failed.add(book.coverUrl)"
          />
          <canvas v-else :key="quality" v-print="book" />
          <span
            v-if="book.progress && book.progress < 1"
            class="ribbon"
            :style="{ left: `${20 + book.progress * 55}%` }"
          />
          <span v-else-if="book.progress === 1" class="finished">✓</span>
        </span>
      </button>
      <div class="ledge" aria-hidden="true">
        <span>{{ String(r + 1).padStart(2, '0') }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cabinet {
  --wood: #72523f;
  --wall: #473428;
  --sun: #f6be7936;
  --edge: 40px;
  height: 100%;
  width: 100%;
  min-height: 0;
  overflow: auto;
  overflow-x: clip;
  overscroll-behavior: contain;
  background: linear-gradient(90deg, #0005, transparent 12%, transparent 88%, #0005), var(--wall);
  scrollbar-width: thin;
  scrollbar-color: var(--wood) transparent;
  touch-action: pan-y;
  user-select: none;
}
.alabaster {
  --wood: #bd976f;
  --wall: #cead85;
  --sun: #fff5c770;
}
.layer {
  position: relative;
  display: flex;
  align-items: end;
  justify-content: center;
  padding: 34px var(--edge) 26px;
  background:
    radial-gradient(ellipse at 50% 6%, var(--sun), transparent 77%),
    repeating-linear-gradient(92deg, #27140306 0 1px, transparent 2px 7px),
    linear-gradient(#12080073, transparent 25%, transparent 75%, #14090063), var(--wall);
  box-shadow: inset 0 12px 20px #11060152;
}
.layer::before,
.layer::after {
  content: '';
  position: absolute;
  inset: 0 auto 0 0;
  width: calc(var(--edge) * 0.4);
  background: linear-gradient(90deg, #27130566, #fff2 80%, #190d0766), var(--wood);
  box-shadow: 5px 0 13px #14090060;
}
.layer::after {
  left: auto;
  right: 0;
  transform: scaleX(-1);
}
.ledge {
  position: absolute;
  inset: auto 0 0;
  height: 21px;
  background:
    linear-gradient(#fffa, transparent 10%, #12080330 72%, #1309007a),
    repeating-linear-gradient(1deg, #160e0522 0 1px, transparent 1px 4px), var(--wood);
  z-index: 1;
  box-shadow: 0 4px 9px #1c100c50;
  text-align: center;
}
.ledge::before {
  content: '';
  position: absolute;
  inset: auto 0 100%;
  height: 15px;
  clip-path: polygon(1% 0, 99% 0, 100% 100%, 0 100%);
  background: linear-gradient(#210d025c, #f6c88c44), var(--wood);
}
.ledge span {
  display: inline-block;
  vertical-align: top;
  margin-top: 3px;
  min-width: 46px;
  line-height: 14px;
  font:
    bold 11px/14px Georgia,
    serif;
  color: #432b13;
  letter-spacing: 1px;
  border-radius: 2px;
  background: linear-gradient(105deg, #b08049, #f7e1a4, #b28850);
  box-shadow: 0 1px 2px #0008;
}
.slot {
  position: relative;
  z-index: 2;
  display: grid;
  grid-template-rows: 100%;
  place-items: end center;
  flex: none;
  height: var(--height);
  width: calc(var(--height) * 0.8);
  padding: 0;
  border: 0;
  background: none;
  perspective: 800px;
  cursor: pointer;
}
.slot.spine {
  width: max(40px, calc(var(--height) * 0.23));
}
.volume {
  position: relative;
  display: block;
  height: 100%;
  width: 86%;
  background: var(--paper);
  color: var(--ink);
  border-radius: 2px 4px 4px 2px;
  box-shadow:
    -6px 0 0 -2px var(--paper),
    -7px 3px 5px #1307027a,
    0 4px 5px #1405009c;
  transform: rotateY(-8deg);
  transform-origin: center bottom;
  transition:
    transform 0.23s ease,
    box-shadow 0.23s ease;
}
.volume::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  background:
    linear-gradient(90deg, #12080260, #fff3 3%, #0004 5%, transparent 8%),
    linear-gradient(120deg, #fff2, transparent 56%, #0002);
  box-shadow:
    inset 0 1px 1px #fff8,
    inset 0 -4px 6px #0002;
}
.volume > img,
.volume > canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: inherit;
}
.spine .volume {
  width: 98%;
  height: 96%;
  transform: none;
  box-shadow: -3px 3px 6px #1c0b0290;
  border-radius: 3px;
}
.spine:nth-child(3n) .volume {
  height: 94%;
}
.spine .volume::after {
  background: linear-gradient(90deg, #14050066, #fff3 23%, transparent 57%, #14050052);
}
.binding {
  position: absolute;
  inset: 5% 0;
  display: flex;
  align-items: center;
  flex-direction: column;
  justify-content: space-between;
  gap: 4px;
  font:
    bold clamp(11px, calc(var(--height) * 0.074), 18px)/1.2 Georgia,
    serif;
}
.binding b {
  font-size: 0.87em;
  border-block: 1px solid currentColor;
  padding: 1px 4px;
}
.binding span {
  writing-mode: vertical-rl;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
  min-height: 0;
}
.binding i {
  font:
    bold 9px Georgia,
    serif;
  background: var(--foil);
  color: var(--paper);
  padding: 2px;
}
.ribbon {
  position: absolute;
  top: -9px;
  width: 10px;
  height: 29px;
  z-index: 2;
  background: linear-gradient(90deg, #8b171b, #ed4647, #9d1717);
  clip-path: polygon(0 0, 100% 0, 100% 100%, 50% 79%, 0 100%);
}
.finished {
  position: absolute;
  right: 4px;
  bottom: 5px;
  background: #24211ccf;
  color: #fce9ac;
  border: 1px solid currentColor;
  font: bold 11px/16px sans-serif;
  width: 18px;
  border-radius: 50%;
}
.featured .volume {
  transform: rotateY(-12deg);
  box-shadow:
    -8px 0 0 -2px var(--paper),
    -11px 4px 9px #170a0194;
}
.high .layer {
  background-image:
    radial-gradient(ellipse at 50% 0, var(--sun), transparent 83%),
    repeating-linear-gradient(93deg, #2109030a 0 1px, transparent 2px 5px),
    linear-gradient(#12080073, transparent 25%, transparent 75%, #14090063);
}
.low .volume {
  box-shadow: 0 3px 5px #0008;
  transform: none;
}
.slot.located .volume {
  outline: 2px solid #ffe3a2;
  outline-offset: 2px;
}
.arranging .slot {
  cursor: grab;
}
.arranging .volume {
  pointer-events: none;
}
.slot:is(:hover, :focus-visible, .picked, .drop) {
  z-index: 3;
}
.slot:is(:hover, :focus-visible, .picked, .drop) .volume {
  transform: translateY(-7px) translateZ(22px);
  box-shadow: -7px 9px 12px #18090080;
}
.slot:is(:focus-visible, .picked, .drop) .volume {
  outline: 3px solid #ffda77;
  outline-offset: 2px;
}
.slot.drop .volume {
  outline-style: dashed;
}
@media (max-width: 600px) {
  .cabinet {
    --edge: 19px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .volume {
    transition: none;
  }
  .slot:is(:hover, :focus-visible, .picked, .drop) .volume {
    transform: none;
  }
}
</style>
