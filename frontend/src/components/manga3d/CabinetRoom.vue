<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  generateFrontCoverCanvas,
  getObiPalette,
  getPublisherMonogram,
  getSpineBadgeColor,
  isUnreadBook,
} from './coverArt'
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
const available = computed(() => Math.max(160, width.value - (width.value < 600 ? 44 : 96)))
// 精选展柜留出更大的画廊呼吸感与展签高度；普通藏书室按日本单行本纤长开本排布。
const bookHeight = computed(() => {
  const compact = width.value < 600
  const levels = props.featured || width.value > height.value * 1.6 ? 2 : 3
  const reserve = props.featured ? 88 : 66
  const ideal = Math.min(props.featured ? 286 : 254, Math.max(122, height.value / levels - reserve))
  const spread = props.featured ? 0.8 : 0.68
  const minColumns = compact ? (props.featured ? 2 : 3) : props.featured ? 3 : 5
  const columns = Math.max(minColumns, Math.round(available.value / (ideal * spread)))
  return Math.floor(Math.min(ideal, available.value / columns / spread))
})
const rows = computed(() => {
  const layers: { book: ShelfBookData; index: number; spine: boolean }[][] = []
  const coverWidth = bookHeight.value * (props.featured ? 0.8 : 0.68)
  const spineWidth = Math.max(34, bookHeight.value * 0.18)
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

function isLatinTitle(title: string) {
  return /^[\x20-\x7E\u00C0-\u024F]+$/.test(title.trim())
}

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
    <div class="room-inner">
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
            <span v-if="spine" class="binding" :class="{ latin: isLatinTitle(book.title) }">
              <span class="binding-title">{{ book.title }}</span>
              <b class="binding-vol" :style="{ background: getSpineBadgeColor(book) }">{{
                Number.parseInt(book.volumeNumber, 10) || book.volumeNumber
              }}</b>
              <span
                class="binding-thumb"
                :style="{ background: `linear-gradient(180deg, ${book.bgPrimary}, ${book.bgSecondary})` }"
              >
                <img
                  v-if="book.coverUrl && !failed.has(book.coverUrl)"
                  :key="book.coverUrl"
                  loading="lazy"
                  decoding="async"
                  :src="book.coverUrl"
                  alt=""
                  draggable="false"
                  @error="book.coverUrl && failed.add(book.coverUrl)"
                />
              </span>
              <span class="binding-author">{{ book.author.split('/')[0].trim() }}</span>
              <i class="binding-pub"
                ><span>{{ getPublisherMonogram(book.publisher) }}</span></i
              >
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
              v-if="isUnreadBook(book)"
              class="obi"
              :class="{ 'obi-spine': spine }"
              :style="{
                '--obi-bg': getObiPalette(book).bg,
                '--obi-fg': getObiPalette(book).fg,
                '--obi-accent': getObiPalette(book).accent,
                '--obi-badge-fg':
                  getObiPalette(book).accent === '#b93a32' || getObiPalette(book).accent === '#a82c26'
                    ? '#faf6ee'
                    : '#1c1814',
              }"
            >
              <template v-if="spine">未读</template>
              <template v-else>
                <b>未读</b>
                <span class="obi-text">{{ book.volumeLabel }}</span>
              </template>
            </span>
            <span
              v-if="book.progress && book.progress < 1"
              class="ribbon"
              :style="{ left: `${22 + book.progress * 52}%` }"
            />
            <span v-else-if="book.progress === 1" class="finished">✓</span>
          </span>
          <span v-if="featured" class="plaque" aria-hidden="true">{{ book.title }}</span>
        </button>
        <div class="ledge" aria-hidden="true">
          <span class="ledge-lip" />
          <span class="ledge-front">
            <span class="ledge-trim" />
            <span class="ledge-tag">{{ String(r + 1).padStart(2, '0') }}</span>
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cabinet {
  --wood: #5c4638;
  --wood-top: #6d5444;
  --wood-dark: #3f2f25;
  --wall: #312d29;
  --brass: #c9a675;
  --brass-muted: rgba(201, 166, 117, 0.78);
  --wash: rgba(255, 226, 184, 0.14);
  --edge: 48px;
  --pillar: 16px;
  --focus-ring: rgba(226, 192, 138, 0.9);
  --focus-glow: rgba(226, 192, 138, 0.28);

  position: relative;
  block-size: 100%;
  inline-size: 100%;
  min-block-size: 0;
  overflow: auto;
  overflow-x: clip;
  overscroll-behavior: contain;
  /* 统一自上而下的建筑壁龛光照，告别每层生硬重复的亮斑。 */
  background:
    radial-gradient(ellipse 90% 42% at 50% 0%, var(--wash), transparent 72%),
    linear-gradient(90deg, rgba(8, 6, 4, 0.42), transparent 11%, transparent 89%, rgba(8, 6, 4, 0.42)), var(--wall);
  scrollbar-width: thin;
  scrollbar-color: rgba(201, 166, 117, 0.35) transparent;
  touch-action: pan-y;
  user-select: none;
}

.alabaster {
  --wood: #c6b298;
  --wood-top: #d6c4ab;
  --wood-dark: #9e886d;
  --wall: #dbd5cb;
  --brass: #8f6b41;
  --brass-muted: rgba(112, 82, 48, 0.8);
  --wash: rgba(255, 250, 240, 0.45);
  --focus-ring: rgba(143, 107, 65, 0.92);
  --focus-glow: rgba(143, 107, 65, 0.22);
  scrollbar-color: rgba(120, 96, 68, 0.3) transparent;
}

.room-inner {
  min-block-size: 100%;
  padding-block: 5.5rem 6.5rem;
}

.featured .room-inner {
  padding-block: 6rem 7rem;
}

.layer {
  position: relative;
  display: flex;
  align-items: end;
  justify-content: center;
  padding: 2.25rem var(--edge) 1.9rem;
  background:
    repeating-linear-gradient(90deg, rgba(255, 255, 255, 0.015) 0 1px, transparent 1px 160px),
    linear-gradient(180deg, rgba(16, 11, 7, 0.26) 0%, transparent 26%, transparent 78%, rgba(16, 11, 7, 0.22) 100%);
}

.alabaster .layer {
  background:
    repeating-linear-gradient(90deg, rgba(60, 48, 34, 0.03) 0 1px, transparent 1px 160px),
    linear-gradient(180deg, rgba(48, 38, 26, 0.14) 0%, transparent 24%, transparent 80%, rgba(48, 38, 26, 0.1) 100%);
}

.featured .layer {
  padding-block: 2.75rem 2.35rem;
  gap: clamp(0.65rem, 1.8vw, 1.5rem);
  background:
    linear-gradient(180deg, var(--wash) 0%, transparent 56%),
    linear-gradient(180deg, rgba(16, 11, 7, 0.28) 0%, transparent 22%, transparent 82%, rgba(16, 11, 7, 0.18) 100%);
}

/* 两侧竖向实木立柱 */
.layer::before,
.layer::after {
  content: '';
  position: absolute;
  inset-block: 0;
  inset-inline-start: 0;
  inline-size: var(--pillar);
  background:
    linear-gradient(90deg, rgba(0, 0, 0, 0.34) 0%, rgba(255, 248, 236, 0.1) 70%, rgba(0, 0, 0, 0.28) 100%), var(--wood);
  box-shadow: 6px 0 18px rgba(12, 8, 5, 0.28);
}

.layer::after {
  inset-inline-start: auto;
  inset-inline-end: 0;
  transform: scaleX(-1);
}

/* 三层结构立体倒角层板：微斜承书顶面 + 厚实前缘 + 拉丝铜嵌线 */
.ledge {
  position: absolute;
  inset-inline: 0;
  inset-block-end: 0;
  z-index: 1;
  pointer-events: none;
}

.ledge-lip {
  display: block;
  block-size: 13px;
  margin-inline: calc(var(--pillar) - 2px);
  background: linear-gradient(180deg, rgba(14, 10, 6, 0.36) 0%, rgba(255, 248, 235, 0.12) 100%), var(--wood-top);
}

.alabaster .ledge-lip {
  background: linear-gradient(180deg, rgba(64, 48, 30, 0.2) 0%, rgba(255, 252, 244, 0.28) 100%), var(--wood-top);
}

.ledge-front {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  block-size: 20px;
  background:
    linear-gradient(180deg, rgba(255, 250, 240, 0.2) 0%, transparent 18%, rgba(12, 8, 4, 0.28) 100%),
    repeating-linear-gradient(1deg, rgba(18, 10, 4, 0.08) 0 1px, transparent 1px 4px), var(--wood);
  box-shadow: 0 8px 18px rgba(12, 8, 4, 0.34);
}

.ledge-trim {
  position: absolute;
  inset-inline: 0;
  inset-block-start: 46%;
  block-size: 1.5px;
  background: var(--brass);
  opacity: 0.62;
}

/* 极克制的暗哑微缩层号铜标 */
.ledge-tag {
  position: relative;
  z-index: 1;
  padding: 0 0.55rem;
  font:
    500 var(--mp-text-micro, 0.6875rem)/1.25rem Georgia,
    serif;
  letter-spacing: 0.14em;
  color: var(--brass-muted);
  background: var(--wood-dark);
  border: 1px solid rgba(255, 244, 220, 0.12);
  border-radius: 2px;
  font-variant-numeric: tabular-nums;
}

.alabaster .ledge-tag {
  background: #ede4d6;
  border-color: rgba(86, 62, 36, 0.16);
}

.slot {
  position: relative;
  z-index: 2;
  display: grid;
  grid-template-rows: 100%;
  place-items: end center;
  flex: none;
  block-size: var(--height);
  inline-size: calc(var(--height) * 0.68);
  padding: 0;
  border: 0;
  background: none;
  perspective: 900px;
  cursor: pointer;
}

.featured .slot {
  inline-size: calc(var(--height) * 0.8);
}

.slot.spine {
  inline-size: max(34px, calc(var(--height) * 0.18));
}

.volume {
  position: relative;
  display: block;
  block-size: 100%;
  inline-size: 88%;
  background: var(--paper);
  color: var(--ink);
  border-radius: 1px 2px 2px 1px;
  box-shadow:
    -2px 0 0 var(--paper),
    -6px 4px 10px rgba(10, 6, 3, 0.36),
    0 6px 10px rgba(10, 6, 3, 0.3);
  transform: rotateY(-6deg);
  transform-origin: center bottom;
  transition:
    transform 0.24s cubic-bezier(0.2, 0.72, 0.24, 1),
    box-shadow 0.24s ease;
}

/* 齐平微黄再生纸前口叠层，模拟平装单行本（无硬壳飘口）。 */
.volume::before {
  content: '';
  position: absolute;
  inset-block: 0;
  inset-inline-start: -4px;
  inline-size: 4px;
  background: repeating-linear-gradient(90deg, #d8cfc0 0 1px, #eee8da 1px 2px);
  border-radius: 1px 0 0 1px;
  pointer-events: none;
}

/* 护封压痕折线（スジ入れ）+ 半光泽 PP 加工护封反光 */
.volume::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  background:
    linear-gradient(
      90deg,
      rgba(16, 10, 4, 0.18),
      transparent 2.5%,
      rgba(255, 255, 255, 0.18) 3.6%,
      rgba(0, 0, 0, 0.14) 4.6%,
      transparent 6%
    ),
    linear-gradient(122deg, rgba(255, 255, 255, 0.16), transparent 48%, rgba(0, 0, 0, 0.06));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.26);
}

.volume > img,
.volume > canvas {
  position: absolute;
  inset: 0;
  block-size: 100%;
  inline-size: 100%;
  object-fit: cover;
  border-radius: inherit;
}

.spine .volume {
  inline-size: 96%;
  block-size: 96%;
  background: #faf9f5;
  color: #1c1917;
  transform: none;
  box-shadow: -2px 4px 8px rgba(14, 8, 4, 0.34);
  border-radius: 1px;
}

.spine .volume::before {
  display: none;
}

.spine:nth-child(3n) .volume {
  block-size: 93.5%;
}

.spine .volume::after {
  background: linear-gradient(90deg, rgba(16, 8, 2, 0.14), transparent 14%, transparent 86%, rgba(16, 8, 2, 0.16));
}

/* 白底五段式日漫方脊：名称 -> 序号徽章 -> 封面缩略图 -> 作者 -> 红底出版社标 */
.binding {
  position: absolute;
  inset: 0;
  padding-block: 4% 2%;
  display: flex;
  align-items: center;
  flex-direction: column;
  justify-content: space-between;
  gap: 2px;
  font-family: 'PingFang SC', 'Hiragino Sans GB', 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  color: #1c1917;
}

.binding-title {
  flex: 1 1 30%;
  min-block-size: 0;
  writing-mode: vertical-rl;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
  font-size: clamp(0.6875rem, calc(var(--height) * 0.06), 0.875rem);
  font-weight: 800;
  line-height: 1;
  letter-spacing: 0.02em;
}

.binding.latin .binding-title {
  writing-mode: horizontal-tb;
  transform: rotate(90deg);
  max-inline-size: calc(var(--height) * 0.28);
}

.binding-vol {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 66%;
  min-inline-size: 18px;
  aspect-ratio: 1;
  border-radius: 50%;
  color: #faf9f5;
  font-size: 0.6875rem;
  font-weight: 800;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.binding-thumb {
  position: relative;
  flex: 0 0 28%;
  inline-size: 100%;
  overflow: hidden;
  border-block: 1px solid rgba(20, 16, 12, 0.14);
}

.binding-thumb img {
  position: absolute;
  inset: 0;
  inline-size: 100%;
  block-size: 100%;
  object-fit: cover;
  object-position: center 38%;
}

.binding-author {
  flex: 0 1 12%;
  min-block-size: 0;
  writing-mode: vertical-rl;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 0.6875rem;
  font-weight: 500;
  line-height: 1;
  color: #2a2522;
}

.binding-pub {
  display: grid;
  place-items: center;
  flex: 0 0 9%;
  min-block-size: 20px;
  inline-size: 86%;
  border-radius: 3px;
  background: #c8322b;
  color: #ffffff;
  font-style: normal;
  font-size: 0.6875rem;
  font-weight: 800;
  line-height: 1;
}

.binding-pub span {
  display: grid;
  place-items: center;
  inline-size: 22px;
  block-size: 22px;
  border: 1.5px solid #ffffff;
  border-radius: 50%;
  white-space: nowrap;
  transform: scale(0.72);
}

/* 日本漫画未读新书底部环绕腰封（帯 / おび）：比护封略宽出 2px 呈现纸带包裹感 */
.obi {
  position: absolute;
  inset-inline: -2px;
  inset-block-end: 0;
  block-size: 19%;
  min-block-size: 24px;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 5px;
  padding-inline: 6px;
  background: var(--obi-bg);
  color: var(--obi-fg);
  border-radius: 0 0 1px 1px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.28),
    0 -2px 5px rgba(0, 0, 0, 0.22);
  font-family: 'PingFang SC', 'Hiragino Sans GB', 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  pointer-events: none;
  overflow: hidden;
}

.obi b {
  flex: none;
  padding: 2px 4px;
  border-radius: 2px;
  background: var(--obi-accent);
  color: var(--obi-badge-fg, #1c1814);
  font-size: 0.6875rem;
  font-weight: 800;
  line-height: 1;
}

.obi-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.6875rem;
  font-weight: 700;
  line-height: 1.1;
}

.obi.obi-spine {
  inset-inline: -1px;
  justify-content: center;
  padding-inline: 0;
  font-size: 0.6875rem;
  font-weight: 800;
  writing-mode: vertical-rl;
  letter-spacing: 0.08em;
}

/* 日本书店常见平裁夹页薄纸书签条（しおり） */
.ribbon {
  position: absolute;
  inset-block-start: -10px;
  inline-size: 8px;
  block-size: 24px;
  z-index: 2;
  background: linear-gradient(90deg, #9d322c, #c44a42 48%, #a2342e);
  border-radius: 1px 1px 0 0;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.28);
}

/* 哑光古铜已读完微徽章 */
.finished {
  position: absolute;
  inset-inline-end: 5px;
  inset-block-end: 6px;
  display: grid;
  place-items: center;
  inline-size: 18px;
  block-size: 18px;
  background: rgba(28, 23, 19, 0.82);
  color: #e6c68e;
  border: 1px solid rgba(230, 198, 142, 0.65);
  font: 600 0.6875rem/1 sans-serif;
  border-radius: 50%;
}

/* 精选展柜独立陈列质感：更立体倾角 + 极简美术馆展签 */
.featured .volume {
  inline-size: 78%;
  transform: rotateY(-11deg) rotateX(2deg);
  box-shadow:
    -4px 0 0 var(--paper),
    -12px 6px 18px rgba(10, 6, 2, 0.42),
    0 12px 22px rgba(10, 6, 2, 0.32);
}

.plaque {
  position: absolute;
  inset-block-end: -24px;
  inset-inline: 10%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: center;
  font-size: var(--mp-text-micro, 0.6875rem);
  font-weight: 500;
  color: var(--brass-muted);
  pointer-events: none;
  z-index: 2;
}

.high .layer {
  background-image:
    repeating-linear-gradient(90deg, rgba(255, 255, 255, 0.02) 0 1px, transparent 1px 128px),
    linear-gradient(180deg, rgba(16, 11, 7, 0.28) 0%, transparent 26%, transparent 78%, rgba(16, 11, 7, 0.22) 100%);
}

.low .volume {
  box-shadow: 0 4px 8px rgba(0, 0, 0, 0.34);
  transform: none;
}

.low .volume::before {
  display: none;
}

.slot.located .volume {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
  box-shadow:
    0 0 0 5px var(--focus-glow),
    -8px 6px 14px rgba(10, 6, 3, 0.44);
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
  transform: translateY(-8px) translateZ(24px);
  box-shadow:
    -3px 0 0 var(--paper),
    -10px 14px 22px rgba(10, 6, 2, 0.46);
}

.slot:is(:focus-visible, .picked, .drop) .volume {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
  box-shadow:
    0 0 0 5px var(--focus-glow),
    -10px 14px 22px rgba(10, 6, 2, 0.46);
}

.slot.drop .volume {
  outline-style: dashed;
}

@media (max-width: 600px) {
  .cabinet {
    --edge: 22px;
    --pillar: 9px;
  }

  .room-inner {
    padding-block: 6.2rem 7.5rem;
  }

  .ledge-lip {
    block-size: 9px;
  }

  .ledge-front {
    block-size: 16px;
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
