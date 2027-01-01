<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { mangaApi } from '@/api/manga'
import { mangaU115Api } from '@/api/mangaU115'
import { readerApi } from '@/api/mangaReader'
import { useUserStore } from '@/stores'
import { buildUserPermissionContext, hasItemPermission, PERMISSION_FEATURE } from '@/utils/permission'
import { cloudVolumes, localVolumes, readingRoute, resumeVolume, type PreviewVolume } from './bookPreview'
import { bookFlight } from './bookFlight'
import type { BookOrigin } from './sceneHandoff'
import type { CoverCache } from './coverCache'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateBackCoverCanvas,
  generateFrontCoverCanvas,
  generateObiBackCanvas,
  generateObiFrontCanvas,
  generateObiSpineCanvas,
  generateSpineCanvas,
  getObiPalette,
  isUnreadBook,
} from './coverArt'
import ShelfIcon from './ShelfIcon.vue'
import type { ShelfBookData, StageMood } from './types'

const props = defineProps<{
  book: ShelfBookData
  instant: boolean
  pinned: boolean
  mood: StageMood
  origin?: BookOrigin
  fromSpine?: boolean
  covers?: CoverCache
  still?: boolean
}>()
const emit = defineEmits<{ close: []; navigate: [to: RouteLocationRaw]; step: [dir: -1 | 1]; pin: [] }>()
const user = useUserStore()
const canSearch = computed(() =>
  hasItemPermission(
    { permission: 'search', feature: PERMISSION_FEATURE.SEARCH_RESOURCE },
    buildUserPermissionContext(user.superUser, user.permissions),
  ),
)
const volumes = shallowRef<PreviewVolume[]>([])
const latest = ref<number>()
const gaps = ref<string[]>([])
const loading = ref(false)
const problem = ref('')
const isLocal = computed(() => props.book.source === 'local')
const isUnread = computed(() => isUnreadBook(props.book))
const obiPalette = computed(() => getObiPalette(props.book))
const primary = computed(() => resumeVolume(volumes.value, latest.value))
const expanded = ref(false)
const list = ref<HTMLElement>()
const dialog = ref<HTMLElement>()
const model = ref<HTMLElement>()
let flight: ReturnType<typeof bookFlight>
const returning = ref(false)
let completeReturn: (() => void) | undefined
watch(
  () => props.still,
  still => {
    if (!still) return
    flight?.stop()
    completeReturn?.()
  },
)
function moveBook(origin?: BookOrigin, done?: () => void) {
  if (props.still || props.instant || !origin || !dialog.value || !model.value) return false
  // 先读取飞行中的实时矩阵，再取消上一段；快速按 Esc 时从当前位置反向。
  const next = bookFlight(dialog.value, model.value, origin, !!props.fromSpine)
  if (!next) return false
  flight?.stop()
  flight = next
  returning.value = !!done
  completeReturn = done
  flight.play(returning.value, done)
  return true
}
defineExpose({ putBack: (origin: BookOrigin, done: () => void) => moveBook(origin, done) })
onMounted(() => moveBook(props.origin))
const turn = ref(22)
const zoom = ref(1)
const dragging = ref(false)
const cloudKey = computed(() => `mp-3d-last:${user.userName}:${props.book.id}`)
// 随旋转角度与缩放比例实时驱动地面柔影和模拟窗光扫过位置。
const rad = computed(() => (turn.value * Math.PI) / 180)
const shadowScaleX = computed(() => (0.62 + Math.abs(Math.cos(rad.value)) * 0.42) * zoom.value)
const shadowOpacity = computed(() => Math.min(0.42, 0.24 + (zoom.value - 0.75) * 0.16))
const sheenPos = computed(() => `${50 - Math.sin(rad.value) * 65}%`)
let generation = 0
let dragOrigin = 0
let dragAngle = 0
function startTurn(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  flight?.stop()
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  dragging.value = true
  dragOrigin = event.clientX
  dragAngle = turn.value
}
function drag(event: PointerEvent) {
  if (dragging.value && event.isPrimary) turn.value = dragAngle + (event.clientX - dragOrigin) * 0.85
}
function scale(step: number) {
  flight?.stop()
  zoom.value = Math.min(1.5, Math.max(0.75, zoom.value + step))
}
function resetView() {
  turn.value = 22
  zoom.value = 1
}
const unsubscribe = new WeakMap<HTMLElement, () => void>()
const vJacket = {
  mounted(face: HTMLElement, { value }: { value: 'front' | 'back' | 'spine' }) {
    const draw = { front: generateFrontCoverCanvas, back: generateBackCoverCanvas, spine: generateSpineCanvas }[value]
    const canvas = draw(props.book)
    face.prepend(canvas)
    if (value !== 'back' && props.covers && props.book.coverUrl) {
      const paint = value === 'front' ? drawRealImageOnFrontCover : drawRealImageOnSpine
      unsubscribe.set(
        face,
        props.covers.request(props.book.coverUrl, -2, image => {
          if (image && canvas.isConnected) paint(canvas, image)
        }),
      )
    } else if (value === 'spine' && props.book.coverUrl) {
      const img = new Image()
      img.crossOrigin = 'anonymous'
      img.onload = () => {
        if (canvas.isConnected && img.naturalWidth) drawRealImageOnSpine(canvas, img)
      }
      img.src = props.book.coverUrl
      unsubscribe.set(face, () => {
        img.onload = null
        img.removeAttribute('src')
      })
    }
  },
  beforeUnmount(face: HTMLElement) {
    unsubscribe.get(face)?.()
  },
}
const vObi = {
  mounted(el: HTMLElement, { value }: { value: 'front' | 'back' | 'spine' }) {
    const draw = { front: generateObiFrontCanvas, back: generateObiBackCanvas, spine: generateObiSpineCanvas }[value]
    el.prepend(draw(props.book))
  },
}
function read(volume: PreviewVolume) {
  if (volume.disabled || !volume.id || loading.value) return
  if (props.book.source === '115') {
    if (!volume.cid) return
    try {
      sessionStorage.setItem(cloudKey.value, `${volume.cid}:${volume.id}`)
    } catch {
      /* 隐私模式不阻止阅读 */
    }
  }
  emit('navigate', readingRoute(props.book, volume))
}
async function selectVolumes() {
  expanded.value = !expanded.value
  if (!expanded.value) return
  await nextTick()
  const current = list.value?.querySelector<HTMLElement>('[aria-current=true]')
  current?.focus({ preventScroll: true })
  current?.scrollIntoView({ block: 'nearest' })
}
async function load() {
  // 切换作品或收起预览后，旧请求不能触发跳转、覆盖目录或影响新书的加载状态。
  const id = ++generation
  const book = props.book
  loading.value = true
  problem.value = ''
  latest.value = undefined
  gaps.value = []
  volumes.value = []
  try {
    if (book.source === 'doujin') {
      if (book.doujinId) {
        volumes.value = [
          { id: book.doujinId, title: book.title, note: book.volumeLabel, finished: book.progress === 1 },
        ]
        if (book.progress) latest.value = book.doujinId
      }
    } else if (book.source === '115') {
      let previous: string | null = null
      try {
        previous = sessionStorage.getItem(cloudKey.value)
      } catch {
        /* 使用首卷 */
      }
      const data = await mangaU115Api.getIndexSeriesDetail(book.seriesId)
      if (generation !== id) return
      volumes.value = cloudVolumes(data.items, previous)
      latest.value = volumes.value.find(v => `${v.cid}:${v.id}` === previous)?.id
    } else {
      const [detail, progress] = await Promise.all([
        mangaApi.getSeriesDetail(book.seriesId),
        readerApi.progress([book.seriesId]).catch(() => null),
      ])
      if (generation !== id) return
      const series = progress?.[book.seriesId]
      volumes.value = localVolumes(detail.items, series)
      latest.value = series?.latest.id
      gaps.value = [
        ...(detail.gaps?.volumes || []).map(v => `第${v}卷`),
        ...(detail.gaps?.chapters || []).map(v => `第${v}话`),
      ]
      if (!progress) problem.value = '读取进度失败，可重试或手动选卷。'
    }
  } catch {
    if (generation !== id) return
    problem.value = '暂时无法加载卷册。'
  } finally {
    if (generation === id) loading.value = false
  }
  if (props.instant && !problem.value && primary.value.volume) read(primary.value.volume)
}
watch(
  () => props.book.id,
  () => {
    resetView()
    dragging.value = false
    expanded.value = false
    void load()
    void nextTick(() => dialog.value?.focus({ preventScroll: true }))
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  flight?.stop()
  generation++
})
</script>

<template>
  <div
    ref="dialog"
    class="preview"
    :class="{ light: mood === 'alabaster', still }"
    :inert="returning"
    role="dialog"
    aria-modal="true"
    :aria-label="book.title"
    tabindex="-1"
    @click.self="emit('close')"
    @wheel.stop
  >
    <div class="scrim" aria-hidden="true" />
    <div v-if="instant && loading" class="instant-loading" role="status">
      <span>正在定位阅读进度…</span>
      <button @click="emit('close')">取消</button>
    </div>
    <div v-else :key="book.id" class="sheet">
      <div class="sheet-paper" aria-hidden="true" />
      <header>
        <button class="nav-btn" @click="emit('close')">
          <ShelfIcon name="back" :size="16" />
          <span>放回书架</span>
        </button>
        <button class="pin" :aria-pressed="pinned" @click="emit('pin')">
          <ShelfIcon :name="pinned ? 'starFilled' : 'star'" :size="15" />
          <span>{{ pinned ? '已精选' : '加入精选' }}</span>
        </button>
        <button class="icon-btn" aria-label="上一本" @click="emit('step', -1)">
          <ShelfIcon name="chevronLeft" :size="18" />
        </button>
        <button class="icon-btn" aria-label="下一本" @click="emit('step', 1)">
          <ShelfIcon name="chevronRight" :size="18" />
        </button>
      </header>

      <div class="content">
        <div class="display">
          <div
            class="stage"
            :class="{ dragging }"
            aria-hidden="true"
            @pointerdown="startTurn"
            @pointermove="drag"
            @lostpointercapture="dragging = false"
            @wheel.prevent="scale($event.deltaY < 0 ? 0.1 : -0.1)"
            @dblclick="resetView"
          >
            <!-- 随角度和缩放联动的椭圆接触柔影 -->
            <div class="floor-shadow" :style="{ transform: `scaleX(${shadowScaleX})`, opacity: shadowOpacity }" />
            <div
              ref="model"
              class="model"
              :style="{
                transform: `scale(${zoom}) rotateY(${turn}deg)`,
                '--sheen-pos': sheenPos,
                '--edge-color': book.bgPrimary,
              }"
            >
              <div v-jacket="'front'" class="face front">
                <img
                  v-if="book.coverUrl && !covers"
                  alt=""
                  :src="book.coverUrl"
                  draggable="false"
                  @error="($event.target as HTMLImageElement).hidden = true"
                />
                <span v-if="book.progress && book.progress < 1" class="preview-ribbon" />
              </div>
              <div v-jacket="'back'" class="face back" />
              <div v-jacket="'spine'" class="face spine" />
              <div class="face pages" />
              <div class="face pages-top" />
              <div class="face pages-bottom" />
              <!-- 未读新书底部立体环绕腰封（帯），浮于护封外 1.5px -->
              <template v-if="isUnread">
                <div v-obi="'front'" class="obi-band obi-front" />
                <div v-obi="'back'" class="obi-band obi-back" />
                <div v-obi="'spine'" class="obi-band obi-spine" />
                <div class="obi-band obi-pages" :style="{ background: obiPalette.bg }" />
              </template>
            </div>
          </div>

          <div class="controls">
            <button class="icon-btn sm" aria-label="缩小" @click="scale(-0.15)">
              <ShelfIcon name="minus" :size="15" />
            </button>
            <button class="ctrl-btn" @click="turn += 90">
              <ShelfIcon name="rotate" :size="14" />
              <span>旋转书籍</span>
            </button>
            <button class="icon-btn sm" aria-label="放大" @click="scale(0.15)">
              <ShelfIcon name="plus" :size="15" />
            </button>
          </div>
        </div>

        <section>
          <div class="kicker">
            <span>{{ book.publisher }}</span>
            <span v-if="book.rating" class="rating num">· ★ {{ book.rating }}</span>
          </div>
          <h2>{{ book.title }}</h2>
          <p class="muted">{{ book.author }} · {{ book.volumeLabel }}</p>
          <p v-if="book.summary && book.summary !== book.title && !expanded" class="summary">{{ book.summary }}</p>
          <p v-if="loading" class="status-note" role="status">正在加载卷册…</p>
          <template v-else>
            <p v-if="problem" class="problem-note" role="alert">
              <span>{{ problem }}</span>
              <button class="ghost-inline" @click="load">重试</button>
            </p>
            <p v-else-if="!primary.volume" class="status-note">暂无可读卷册</p>
            <div v-if="primary.volume && book.source !== 'doujin'" class="position">
              {{ primary.volume.title }} · {{ primary.volume.note }}
            </div>
            <div
              v-if="book.progress"
              class="progress-wrap"
              :aria-label="`阅读进度 ${Math.round(book.progress * 100)}%`"
            >
              <div class="progress-track">
                <span :style="{ width: `${Math.round(book.progress * 100)}%` }" />
              </div>
              <span class="progress-pct num">{{ Math.round(book.progress * 100) }}%</span>
            </div>
            <div class="actions">
              <button v-if="primary.volume" class="read" @click="read(primary.volume)">
                <ShelfIcon name="play" :size="13" />
                <span>{{ primary.label }}</span>
              </button>
              <button
                v-if="book.source !== 'doujin' && volumes.length"
                class="secondary"
                :aria-expanded="expanded"
                @click="selectVolumes"
              >
                {{ expanded ? '收起卷册' : `选卷 · ${volumes.length}` }}
              </button>
              <button
                v-if="isLocal"
                class="secondary"
                @click="emit('navigate', { path: '/manga/detail', query: { id: book.seriesId } })"
              >
                查看详情
              </button>
              <button
                v-if="book.source === '115' && !primary.volume"
                class="secondary"
                @click="emit('navigate', { path: '/manga/115' })"
              >
                打开云书架
              </button>
            </div>
            <div v-if="gaps.length" class="gaps">
              <span class="gaps-label">缺卷话：</span>
              <template v-if="canSearch">
                <button
                  v-for="gap in gaps"
                  :key="gap"
                  @click="emit('navigate', { path: '/resource', query: { keyword: `${book.title} ${gap}` } })"
                >
                  搜索{{ gap }}
                </button>
              </template>
              <span v-else>{{ gaps.join('、') }}</span>
            </div>
            <div v-if="expanded" ref="list" class="volumes">
              <button
                v-for="v in volumes"
                :key="`${v.cid}:${v.id}`"
                :aria-current="primary.volume === v"
                :disabled="v.disabled"
                @click="read(v)"
              >
                <span class="vol-title">{{ v.title }}</span>
                <small class="num">{{ v.note }}</small>
              </button>
            </div>
          </template>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.preview {
  --ink: #f4ece0;
  --muted: rgba(244, 236, 224, 0.64);
  --tone: #c9a675;
  --tone-ink: #1e1712;
  --sheet: #201c18;
  --stage-glow: rgba(255, 228, 190, 0.08);
  --soft: rgba(255, 246, 232, 0.07);
  --line: rgba(255, 244, 226, 0.14);

  position: absolute;
  inset: 0;
  z-index: 10;
  display: grid;
  place-items: center;
  overflow: auto;
  overscroll-behavior: contain;
  --veil: rgba(14, 11, 8, 0.68);
  color: var(--ink);
  outline: none;
  padding: max(0.875rem, env(safe-area-inset-top)) 0.875rem max(0.875rem, env(safe-area-inset-bottom));
}

.light {
  --ink: #2a221c;
  --muted: rgba(42, 34, 28, 0.62);
  --tone: #8f6b41;
  --tone-ink: #fcf8f2;
  --sheet: #f8f3eb;
  --stage-glow: rgba(143, 107, 65, 0.1);
  --soft: rgba(54, 38, 22, 0.055);
  --line: rgba(54, 38, 22, 0.13);
  --veil: rgba(40, 32, 24, 0.34);
}

.scrim {
  position: fixed;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background: var(--veil);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.instant-loading {
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1.25rem;
  border-radius: 999px;
  background: var(--sheet);
  border: 1px solid var(--line);
  font-size: var(--mp-text-body, 0.875rem);
}

.sheet {
  width: min(58rem, 100%);
  min-width: 0;
  position: relative;
  isolation: isolate;
  border-radius: 24px;
}

.sheet-paper {
  position: absolute;
  inset: 0;
  z-index: -1;
  border-radius: inherit;
  pointer-events: none;
  background: radial-gradient(ellipse at 23% 44%, var(--stage-glow), transparent 58%), var(--sheet);
  border: 1px solid var(--line);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.08),
    0 28px 80px rgba(0, 0, 0, 0.42);
}

.preview.in-flight .model {
  z-index: 1;
}
.preview.in-flight .stage {
  z-index: 1;
}
.preview.still .model,
.preview.still .floor-shadow {
  transition: none;
}

header,
.actions,
.controls {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

header {
  padding: 0.65rem 1rem;
  border-bottom: 1px solid var(--line);
}

button {
  appearance: none;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  font-size: var(--mp-text-subbody, 0.8125rem);
  min-block-size: 2.25rem;
  padding-inline: 0.75rem;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.375rem;
  cursor: pointer;
  transition:
    background-color 0.18s ease,
    border-color 0.18s ease;
}

.icon-btn {
  inline-size: 2.25rem;
  padding-inline: 0;
}

.icon-btn.sm {
  inline-size: 2rem;
  min-block-size: 2rem;
}

button:hover,
button:focus-visible {
  background: var(--soft);
}

button:focus-visible {
  outline: 2px solid var(--tone);
  outline-offset: 2px;
}

button:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

.pin {
  margin-inline-start: auto;
  color: var(--tone);
  border: 1px solid transparent;
}

.pin[aria-pressed='true'] {
  background: var(--soft);
  border-color: var(--line);
}

.content {
  display: grid;
  grid-template-columns: 46% minmax(0, 1fr);
  align-items: center;
}

.display {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding-block: 1.5rem 1rem;
}

.stage {
  position: relative;
  height: clamp(270px, 52vh, 430px);
  display: grid;
  place-items: center;
  perspective: 1300px;
  touch-action: pan-y;
  cursor: grab;
  user-select: none;
}

.dragging {
  cursor: grabbing;
}

.floor-shadow {
  position: absolute;
  inset-block-end: 10%;
  inline-size: min(46%, 15rem);
  block-size: 1.6rem;
  border-radius: 50%;
  background: radial-gradient(ellipse at center, rgba(0, 0, 0, 0.55) 0%, transparent 72%);
  filter: blur(4px);
  pointer-events: none;
  transition:
    transform 0.25s ease-out,
    opacity 0.25s ease-out;
}

.dragging .floor-shadow {
  transition: none;
}

/* 六面封闭日本漫画单行本 CSS 3D 模型：新書判比例、三边齐平零飘口、PP 覆膜护封。 */
.model {
  --depth: min(1.38vw, 1.85vh);
  --overhang: 0px;

  width: min(49%, 28.5vh);
  aspect-ratio: 112 / 176;
  position: relative;
  transform-style: preserve-3d;
  transition: transform 0.25s ease-out;
}

.dragging .model {
  transition: none;
}

.face {
  position: absolute;
  inset: 0;
  backface-visibility: hidden;
  pointer-events: none;
  background: var(--edge-color, #d8c3a4);
}

.face :deep(canvas),
.face img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.front {
  transform: translateZ(var(--depth));
  border-radius: 0 1px 1px 0;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.08);
  overflow: hidden;
}

/* 距书脊约 4% 的护封压痕折线（スジ入れ）+ 清透半光泽 PP 加工护封反光 */
.front::after {
  content: '';
  position: absolute;
  inset: 0;
  background:
    linear-gradient(
      90deg,
      rgba(0, 0, 0, 0.14),
      transparent 2.4%,
      rgba(255, 255, 255, 0.16) 3.4%,
      rgba(0, 0, 0, 0.16) 4.2%,
      transparent 5.6%
    ),
    linear-gradient(
      115deg,
      transparent calc(var(--sheen-pos, 40%) - 24%),
      rgba(255, 255, 255, 0.22) var(--sheen-pos, 40%),
      transparent calc(var(--sheen-pos, 40%) + 24%)
    );
}

/* 夹页薄纸质书签条（しおり） */
.preview-ribbon {
  position: absolute;
  inset-block-start: -1px;
  inset-inline-end: 20%;
  inline-size: 10px;
  block-size: 28px;
  background: linear-gradient(90deg, #9d322c, #c44a42 48%, #a2342e);
  border-radius: 0 0 1px 1px;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.3);
  z-index: 2;
}

.back {
  transform: rotateY(180deg) translateZ(var(--depth));
  border-radius: 1px 0 0 1px;
}

.spine {
  width: calc(var(--depth) * 2);
  transform-origin: left;
  transform: translateZ(calc(-1 * var(--depth))) rotateY(-90deg);
}

/* 齐平微黄再生纸前口（含极淡章节墨边灰带），无硬壳飘口 */
.pages {
  left: 100%;
  top: 0;
  bottom: 0;
  width: calc(var(--depth) * 2);
  transform-origin: left;
  transform: translateZ(var(--depth)) rotateY(90deg);
  background:
    linear-gradient(180deg, rgba(56, 44, 32, 0.16), transparent 8%, transparent 92%, rgba(56, 44, 32, 0.2)),
    linear-gradient(
      90deg,
      transparent 16%,
      rgba(48, 42, 36, 0.08) 18% 24%,
      transparent 26% 52%,
      rgba(48, 42, 36, 0.07) 54% 62%,
      transparent 64%
    ),
    repeating-linear-gradient(90deg, #d8cfc0 0 1px, #eee8da 1px 2.2px);
}

/* 顶/底书口：模拟真实漫画护封折口（そで）内折双层纸缝与热熔背胶线 */
.pages-top,
.pages-bottom {
  left: 0;
  right: 0;
  height: calc(var(--depth) * 2);
  background:
    linear-gradient(90deg, rgba(246, 240, 228, 0.92) 0 3px, rgba(56, 44, 32, 0.28) 3px 5px, transparent 14%),
    linear-gradient(
      180deg,
      var(--edge-color, #d8c3a4) 0 2px,
      rgba(56, 44, 32, 0.42) 2px 3.5px,
      transparent 3.5px calc(100% - 3.5px),
      rgba(56, 44, 32, 0.42) calc(100% - 3.5px) calc(100% - 2px),
      var(--edge-color, #d8c3a4) calc(100% - 2px) 100%
    ),
    repeating-linear-gradient(0deg, #d8cfc0 0 1px, #eee8da 1px 2.2px);
}

.pages-top {
  top: 0;
  bottom: auto;
  transform-origin: top;
  transform: translateZ(calc(-1 * var(--depth))) rotateX(90deg);
}

.pages-bottom {
  top: auto;
  bottom: 0;
  transform-origin: bottom;
  transform: translateZ(calc(-1 * var(--depth))) rotateX(-90deg);
}

/* 独立环绕书底 19% 的未读腰封纸带（帯），浮于护封外 1.5px */
.obi-band {
  position: absolute;
  inset-block-end: 0;
  height: 19%;
  pointer-events: none;
  backface-visibility: hidden;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.24);
}

.obi-band :deep(canvas) {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
}

.obi-front {
  inset-inline: -1.5px;
  transform: translateZ(calc(var(--depth) + 1.5px));
}

.obi-back {
  inset-inline: -1.5px;
  transform: rotateY(180deg) translateZ(calc(var(--depth) + 1.5px));
}

.obi-spine {
  left: -1.5px;
  width: calc(var(--depth) * 2 + 3px);
  transform-origin: left;
  transform: translateZ(calc(-1 * var(--depth) - 1.5px)) rotateY(-90deg);
}

.obi-pages {
  left: calc(100% + 1.5px);
  width: calc(var(--depth) * 2 + 3px);
  transform-origin: left;
  transform: translateZ(calc(var(--depth) + 1.5px)) rotateY(90deg);
  filter: brightness(0.95);
}

.controls {
  justify-content: center;
  color: var(--tone);
  margin-top: 0.25rem;
}

.ctrl-btn {
  min-block-size: 2rem;
  padding-inline: 0.875rem;
  border: 1px solid var(--line);
  font-size: var(--mp-text-caption, 0.75rem);
}

section {
  padding: 1.75rem 2.25rem 1.75rem 1rem;
  overflow-wrap: anywhere;
  font-size: var(--mp-text-body, 0.875rem);
  line-height: 1.65;
}

.kicker {
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--tone);
  letter-spacing: 0.04em;
}

h2 {
  font-family: Georgia, 'Songti SC', 'Noto Serif SC', serif;
  font-size: clamp(1.3rem, 2.2vw, 1.95rem);
  font-weight: 600;
  line-height: 1.32;
  margin: 0.4rem 0 0.35rem;
  color: inherit;
}

.muted,
.summary,
small,
.status-note {
  color: var(--muted);
}

.summary {
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 1rem 0;
  font-size: var(--mp-text-subbody, 0.8125rem);
}

.position {
  margin-top: 1rem;
  color: var(--tone);
  font-size: var(--mp-text-subbody, 0.8125rem);
  font-weight: 500;
}

.problem-note {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-top: 0.75rem;
  font-size: var(--mp-text-subbody, 0.8125rem);
  color: #d97b6c;
}

.ghost-inline {
  min-block-size: 1.75rem;
  padding-inline: 0.625rem;
  border: 1px solid var(--line);
}

.progress-wrap {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  margin-top: 0.5rem;
}

.progress-track {
  flex: 1;
  block-size: 4px;
  border-radius: 999px;
  background: var(--line);
  overflow: hidden;
}

.progress-track span {
  display: block;
  block-size: 100%;
  border-radius: inherit;
  background: var(--tone);
}

.progress-pct {
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--muted);
}

.actions {
  margin-top: 1.15rem;
}

.actions .read {
  background: var(--tone);
  color: var(--tone-ink);
  font-weight: 600;
  padding-inline: 1.25rem;
  min-block-size: 2.5rem;
}

.actions .read:hover {
  filter: brightness(1.06);
}

.actions .secondary,
.gaps button {
  border: 1px solid var(--line);
  min-block-size: 2.35rem;
  padding-inline: 1rem;
}

.gaps {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 1rem;
  max-height: 12vh;
  overflow: auto;
  font-size: var(--mp-text-caption, 0.75rem);
}

.gaps-label {
  color: var(--muted);
}

.gaps button {
  min-block-size: 1.85rem;
  padding-inline: 0.65rem;
  font-size: var(--mp-text-caption, 0.75rem);
}

.volumes {
  margin-top: 0.9rem;
  overflow: auto;
  max-height: 24vh;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding-inline-end: 0.25rem;
  scrollbar-width: thin;
}

.volumes button {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  text-align: left;
  border-radius: 10px;
  padding: 0.45rem 0.75rem;
  border-inline-start: 2px solid transparent;
}

.volumes button[aria-current='true'] {
  background: var(--soft);
  border-inline-start-color: var(--tone);
}

.vol-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

small {
  flex-shrink: 0;
  font-size: var(--mp-text-caption, 0.75rem);
}

.num {
  font-variant-numeric: tabular-nums;
}

@media (max-width: 680px) {
  .content {
    grid-template-columns: minmax(0, 1fr);
  }

  header {
    padding: 0.5rem 0.625rem;
    gap: 0.25rem;
  }

  button {
    padding-inline: 0.625rem;
    font-size: var(--mp-text-caption, 0.75rem);
  }

  .display {
    padding: 0.75rem 0 0;
  }

  .stage {
    height: clamp(175px, 31vh, 280px);
  }

  .model {
    width: min(34%, 17vh);
    --depth: 1.1vh;
  }

  .floor-shadow {
    inset-block-end: 6%;
  }

  section {
    padding: 0.875rem 1.15rem 1.25rem;
  }

  .summary {
    -webkit-line-clamp: 2;
    margin: 0.5rem 0;
  }

  .position {
    margin-top: 0.65rem;
  }

  .actions {
    gap: 0.4rem;
    margin-top: 0.75rem;
  }

  .sheet {
    border-radius: 18px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .model,
  .floor-shadow,
  section {
    animation: none;
    transition: none;
  }
}
</style>
