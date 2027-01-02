<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { mangaApi } from '@/api/manga'
import { mangaU115Api } from '@/api/mangaU115'
import { readerApi, type ReaderBook, type ReaderSource } from '@/api/mangaReader'
import { useUserStore } from '@/stores'
import { buildUserPermissionContext, hasItemPermission, PERMISSION_FEATURE } from '@/utils/permission'
import { appearanceTags, bookAppearance } from './bookAppearance'
import { cloudVolumes, localVolumes, readingRoute, resumeVolume, type PreviewVolume } from './bookPreview'
import { bookFlight } from './bookFlight'
import type { BookOrigin } from './sceneHandoff'
import type { CoverCache } from './coverCache'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateBackCoverCanvas,
  generateEndpaperCanvas,
  generateFrontCoverCanvas,
  generateObiBackCanvas,
  generateObiFrontCanvas,
  generateObiSpineCanvas,
  generateSpineCanvas,
  getObiPalette,
  isUnreadBook,
} from './coverArt'
import { addCoverPosterToWall } from './modernBookstore/wallStickers'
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
const emit = defineEmits<{
  close: []
  navigate: [to: RouteLocationRaw]
  step: [dir: -1 | 1]
  pin: []
  'wall-updated': []
}>()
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
const actionNotice = ref('')
const posterBusy = ref(false)
const isLocal = computed(() => props.book.source === 'local')
const isExplore = computed(() => Boolean(props.book.exploreComicId))
const isUnread = computed(() => isUnreadBook(props.book))
const obiPalette = computed(() => getObiPalette(props.book))
const app = computed(() => bookAppearance(props.book))
const craftTags = computed(() => appearanceTags(app.value))
const primary = computed(() => resumeVolume(volumes.value, latest.value))
const expanded = ref(false)
const list = ref<HTMLElement>()
const dialog = ref<HTMLElement>()
const model = ref<HTMLElement>()
const frontCanvas = shallowRef<HTMLCanvasElement>()

// 试读状态（不调用 readerApi.save，绝不篡改用户阅读进度）
const trialOpen = ref(false)
const trialLoading = ref(false)
const trialError = ref('')
const trialBook = shallowRef<ReaderBook>()
const trialSource = shallowRef<ReaderSource>()
const trialPage = ref(1)
const trialVolume = shallowRef<PreviewVolume>()
const trialMax = computed(() => Math.min(5, trialBook.value?.total ?? 0))
const trialUrl = computed(() =>
  trialBook.value ? readerApi.page(trialBook.value, trialPage.value, trialSource.value) : '',
)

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
const frontOpen = ref(false)
const dragging = ref(false)
const cloudKey = computed(() => `mp-3d-last:${user.userName}:${props.book.id}`)
const rad = computed(() => (turn.value * Math.PI) / 180)
const shadowScaleX = computed(() => (0.62 + Math.abs(Math.cos(rad.value)) * 0.42) * zoom.value)
const shadowOpacity = computed(() => Math.min(0.42, 0.24 + (zoom.value - 0.75) * 0.16))
const sheenPos = computed(() => `${50 - Math.sin(rad.value) * 65}%`)
const holoShift = computed(() => `${((turn.value * 1.4) % 200) + 50}%`)

// 书体比例、厚度与书口样式随装帧与纸张规格实时切换
const bookStyle = computed(() => {
  const { w, h, d, overhang, paperColor, foreEdgePrint, foreEdgePalette } = app.value
  const depthScale = Math.max(0.28, Math.min(2.3, d / 0.22))
  const edgeBg =
    foreEdgePrint === 'tinted'
      ? `repeating-linear-gradient(90deg, rgba(255,250,240,0.12) 0 1px, rgba(0,0,0,0.12) 1px 2.4px), ${foreEdgePalette.main}`
      : foreEdgePrint === 'striped'
        ? `repeating-linear-gradient(-24deg, ${foreEdgePalette.main} 0 10px, ${foreEdgePalette.accent} 10px 14px)`
        : foreEdgePrint === 'patterned'
          ? `repeating-linear-gradient(45deg, ${foreEdgePalette.main} 0 8px, ${foreEdgePalette.accent} 8px 10px, ${foreEdgePalette.main} 10px 18px)`
          : `repeating-linear-gradient(90deg, rgba(64,48,32,0.14) 0 1px, transparent 1px 2.2px), #${paperColor.toString(16).padStart(6, '0')}`
  return {
    width: `min(${Math.round(Math.min(54, Math.max(40, (w / h) * 70)))}%, ${Math.round((w / h) * 42)}vh)`,
    aspectRatio: `${w.toFixed(3)} / ${h.toFixed(3)}`,
    transform: `scale(${zoom.value}) rotateY(${turn.value}deg)`,
    '--depth': `calc(min(1.25vw, 1.65vh) * ${depthScale.toFixed(2)})`,
    '--overhang': `${Math.round(overhang * 130)}px`,
    '--sheen-pos': sheenPos.value,
    '--holo-shift': holoShift.value,
    '--edge-color': props.book.bgPrimary,
    '--paper-color': `#${paperColor.toString(16).padStart(6, '0')}`,
    '--fore-edge-bg': edgeBg,
  }
})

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
  frontOpen.value = false
  turn.value = 22
  zoom.value = 1
}
function inspectView(target: 'front' | 'back' | 'spine' | 'edges') {
  flight?.stop()
  frontOpen.value = false
  if (target === 'front') turn.value = 22
  else if (target === 'back') turn.value = 180
  else if (target === 'spine') turn.value = 90
  else turn.value = -90
}
function toggleCover() {
  flight?.stop()
  frontOpen.value = !frontOpen.value
  if (frontOpen.value) turn.value = 12
  else turn.value = 22
}

const unsubscribe = new WeakMap<HTMLElement, () => void>()
const vJacket = {
  mounted(face: HTMLElement, { value }: { value: 'front' | 'back' | 'spine' | 'endpaper' }) {
    let canvas: HTMLCanvasElement
    if (value === 'endpaper') {
      const note = craftTags.value.slice(1).join(' · ')
      canvas = generateEndpaperCanvas(props.book, app.value.bindingLabel, note)
    } else {
      const draw = { front: generateFrontCoverCanvas, back: generateBackCoverCanvas, spine: generateSpineCanvas }[
        value
      ]
      canvas = draw(props.book)
      if (value === 'front') frontCanvas.value = canvas
    }
    face.prepend(canvas)
    if (value !== 'back' && value !== 'endpaper' && props.covers && props.book.coverUrl) {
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

async function openTrial() {
  const volume = primary.value.volume
  if (!volume || volume.disabled || !volume.id) return
  trialVolume.value = volume
  trialOpen.value = true
  trialLoading.value = true
  trialError.value = ''
  trialPage.value = 1
  trialBook.value = undefined
  const source: ReaderSource | undefined =
    props.book.source === '115'
      ? { source: '115', cid: volume.cid }
      : props.book.source === 'doujin'
        ? { source: 'doujin' }
        : undefined
  trialSource.value = source
  const token = generation
  try {
    const data = await readerApi.book(volume.id, source)
    if (token !== generation || !trialOpen.value) return
    if (!data.total) trialError.value = '暂无可试读页面。'
    else trialBook.value = data
  } catch {
    if (token === generation) trialError.value = '试读加载失败，请直接进入完整阅读器重试。'
  } finally {
    if (token === generation) trialLoading.value = false
  }
}

function onTrialKey(event: KeyboardEvent) {
  if (!trialOpen.value) return
  if (event.key === 'ArrowLeft') {
    event.stopPropagation()
    if (trialPage.value > 1) trialPage.value--
  } else if (event.key === 'ArrowRight') {
    event.stopPropagation()
    if (trialPage.value < trialMax.value) trialPage.value++
  }
}

async function makePoster() {
  if (posterBusy.value) return
  posterBusy.value = true
  actionNotice.value = ''
  try {
    const source = frontCanvas.value ?? generateFrontCoverCanvas(props.book)
    const result = await addCoverPosterToWall(source)
    actionNotice.value = result.message
    if (result.ok) emit('wall-updated')
  } catch {
    try {
      const fallback = generateFrontCoverCanvas(props.book)
      const result = await addCoverPosterToWall(fallback)
      actionNotice.value = result.message
      if (result.ok) emit('wall-updated')
    } catch {
      actionNotice.value = '海报制作失败，请检查浏览器存储权限。'
    }
  } finally {
    posterBusy.value = false
  }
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
  const id = ++generation
  const book = props.book
  loading.value = true
  problem.value = ''
  actionNotice.value = ''
  trialOpen.value = false
  trialBook.value = undefined
  latest.value = undefined
  gaps.value = []
  volumes.value = []
  try {
    if (book.exploreComicId) {
      return
    }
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
    :class="{ light: mood !== 'obsidian', still }"
    :inert="returning"
    role="dialog"
    aria-modal="true"
    :aria-label="book.title"
    tabindex="-1"
    @click.self="emit('close')"
    @keydown="onTrialKey"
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
        <button v-if="!isExplore" class="pin" :aria-pressed="pinned" @click="emit('pin')">
          <ShelfIcon :name="pinned ? 'starFilled' : 'star'" :size="15" />
          <span>{{ pinned ? '已在精选台' : '摆到精选台' }}</span>
        </button>
        <button class="icon-btn" aria-label="上一本" @click="emit('step', -1)">
          <ShelfIcon name="chevronLeft" :size="18" />
        </button>
        <button class="icon-btn" aria-label="下一本" @click="emit('step', 1)">
          <ShelfIcon name="chevronRight" :size="18" />
        </button>
      </header>

      <!-- 试读前几页内嵌面板（不更新阅读进度） -->
      <div v-if="trialOpen" class="trial-panel">
        <div class="trial-bar">
          <button class="ctrl-btn" @click="trialOpen = false">
            <ShelfIcon name="back" :size="14" />
            <span>返回拿书</span>
          </button>
          <span class="trial-badge">试读模式 · 不更新阅读进度</span>
          <button v-if="trialVolume" class="read compact-read" @click="read(trialVolume)">进入完整阅读器</button>
        </div>
        <div class="trial-stage">
          <p v-if="trialLoading" class="status-note" role="status">正在打开试读页…</p>
          <p v-else-if="trialError" class="problem-note" role="alert">{{ trialError }}</p>
          <img
            v-else-if="trialUrl"
            :key="trialUrl"
            :src="trialUrl"
            :alt="`${book.title} 第 ${trialPage} 页试读`"
            class="trial-img"
            @error="trialError = '试读页加载失败。'"
          />
        </div>
        <div v-if="trialMax > 0" class="trial-pager">
          <button class="ctrl-btn" :disabled="trialPage <= 1" @click="trialPage--">上一页</button>
          <span class="num">第 {{ trialPage }} / {{ trialMax }} 页</span>
          <button class="ctrl-btn" :disabled="trialPage >= trialMax" @click="trialPage++">下一页</button>
        </div>
      </div>

      <div v-else class="content">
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
            <div class="floor-shadow" :style="{ transform: `scaleX(${shadowScaleX})`, opacity: shadowOpacity }" />
            <div
              ref="model"
              class="model"
              :class="{
                'is-open': frontOpen,
                'has-spot-uv': app.spotUv,
                'has-shrink-seam': app.shrinkSeam,
                'has-foil': app.foilTitle,
                'has-holo': app.holoFoil,
                'has-spine-crease': app.spineCrease,
                'has-flap-corner': app.jacketFlapCorner,
                'is-hardcover': app.overhang > 0,
                'is-boxset': app.bundleCount > 1,
                'is-slipcase': app.hasSlipcase,
              }"
              :style="bookStyle"
            >
              <!-- 翻开封面后露出的扉页与衬纸 -->
              <div v-jacket="'endpaper'" class="face endpaper" />
              <!-- 铰链式前封面与内折口（点击「翻开封面」绕书脊旋转） -->
              <div class="front-leaf">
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
                <div class="face inner-cover">
                  <div class="flap-card">
                    <strong>{{ app.bindingLabel }}</strong>
                    <span>{{ book.publisher }}</span>
                    <p>{{ book.summary || book.title }}</p>
                  </div>
                </div>
              </div>
              <div v-jacket="'back'" class="face back" />
              <div v-jacket="'spine'" class="face spine" />
              <div class="face pages" />
              <div class="face pages-top" :class="{ headband: app.hasHeadband }" />
              <div class="face pages-bottom" :class="{ headband: app.hasHeadband }" />
              <!-- 未读新书底部立体环绕腰封（帯），浮于护封外 1.5px -->
              <template v-if="isUnread && app.hasObi">
                <div v-obi="'front'" class="obi-band obi-front" />
                <div v-obi="'back'" class="obi-band obi-back" />
                <div v-obi="'spine'" class="obi-band obi-spine" />
                <div class="obi-band obi-pages" :style="{ background: obiPalette.bg }" />
              </template>
            </div>
          </div>

          <!-- 物理拿书观察操作栏 -->
          <div class="controls">
            <button class="ctrl-btn" @click="inspectView('back')">查看封底</button>
            <button class="ctrl-btn" @click="inspectView('spine')">查看书脊</button>
            <button class="ctrl-btn" @click="inspectView('edges')">侧面纸张</button>
            <button class="ctrl-btn" :aria-pressed="frontOpen" @click="toggleCover">
              {{ frontOpen ? '合上封面' : '翻开扉页' }}
            </button>
            <button class="icon-btn sm" aria-label="缩小" @click="scale(-0.15)">
              <ShelfIcon name="minus" :size="15" />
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
          <div class="craft-tags" aria-label="装帧与纸张工艺">
            <span v-for="tag in craftTags" :key="tag">{{ tag }}</span>
          </div>
          <p v-if="book.summary && book.summary !== book.title && !expanded" class="summary">{{ book.summary }}</p>
          <p v-if="loading" class="status-note" role="status">正在加载卷册…</p>
          <template v-else>
            <p v-if="problem" class="problem-note" role="alert">
              <span>{{ problem }}</span>
              <button class="ghost-inline" @click="load">重试</button>
            </p>
            <p v-else-if="!isExplore && !primary.volume" class="status-note">暂无可读卷册</p>
            <div v-if="!isExplore && primary.volume && book.source !== 'doujin'" class="position">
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
              <button
                v-if="isExplore && book.exploreComicId"
                class="read"
                @click="emit('navigate', { path: '/explore/detail', query: { id: book.exploreComicId } })"
              >
                <ShelfIcon name="external" :size="13" />
                <span>查看探索详情</span>
              </button>
              <button v-if="!isExplore && primary.volume" class="read" @click="read(primary.volume)">
                <ShelfIcon name="play" :size="13" />
                <span>{{ primary.label }}</span>
              </button>
              <button v-if="!isExplore && primary.volume" class="secondary" @click="openTrial">试读前几页</button>
              <button
                v-if="!isExplore && book.source !== 'doujin' && volumes.length"
                class="secondary"
                :aria-expanded="expanded"
                @click="selectVolumes"
              >
                {{ expanded ? '收起卷册' : `查看系列全部卷册 · ${volumes.length}` }}
              </button>
              <button class="secondary" :disabled="posterBusy" @click="makePoster">
                {{ posterBusy ? '制作海报中…' : '封面制海报' }}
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
            <p v-if="actionNotice" class="action-notice" role="status">{{ actionNotice }}</p>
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
  --ink: #f4f7fb;
  --muted: rgba(214, 222, 236, 0.68);
  --tone: #f5c216;
  --tone-soft: rgba(245, 194, 22, 0.14);
  --tone-ink: #11223e;
  --sheet: rgba(22, 27, 36, 0.9);
  --sheet-top: rgba(34, 42, 56, 0.94);
  --stage-glow: rgba(245, 194, 22, 0.1);
  --stage-cool: rgba(56, 84, 132, 0.2);
  --soft: rgba(255, 255, 255, 0.065);
  --soft-hover: rgba(255, 255, 255, 0.115);
  --line: rgba(255, 255, 255, 0.11);
  --line-strong: rgba(255, 255, 255, 0.18);
  --veil: rgba(8, 11, 16, 0.7);

  position: absolute;
  inset: 0;
  z-index: 10;
  display: grid;
  place-items: center;
  overflow: auto;
  overscroll-behavior: contain;
  color: var(--ink);
  outline: none;
  padding: max(1rem, env(safe-area-inset-top)) 1rem max(1rem, env(safe-area-inset-bottom));
}

.light {
  --ink: #1d2430;
  --muted: rgba(29, 36, 48, 0.62);
  --tone: #13479a;
  --tone-soft: rgba(19, 71, 154, 0.1);
  --tone-ink: #fcfdff;
  --sheet: rgba(247, 249, 252, 0.94);
  --sheet-top: rgba(255, 255, 255, 0.96);
  --stage-glow: rgba(245, 194, 22, 0.12);
  --stage-cool: rgba(19, 71, 154, 0.08);
  --soft: rgba(18, 28, 45, 0.055);
  --soft-hover: rgba(18, 28, 45, 0.1);
  --line: rgba(18, 28, 45, 0.11);
  --line-strong: rgba(18, 28, 45, 0.2);
  --veil: rgba(16, 22, 32, 0.38);
}

.scrim {
  position: fixed;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background: var(--veil);
  backdrop-filter: blur(16px) saturate(120%);
  -webkit-backdrop-filter: blur(16px) saturate(120%);
  animation: scrim-in 240ms ease both;
}

.instant-loading {
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1.35rem;
  border-radius: 999px;
  background: var(--sheet);
  backdrop-filter: blur(18px);
  border: 1px solid var(--line-strong);
  box-shadow: 0 18px 46px rgba(0, 0, 0, 0.42);
  font-size: var(--mp-text-body, 0.875rem);
}

.sheet {
  width: min(63rem, 100%);
  min-width: 0;
  position: relative;
  isolation: isolate;
  border-radius: 26px;
}

.sheet-paper {
  position: absolute;
  inset: 0;
  z-index: -1;
  border-radius: inherit;
  pointer-events: none;
  background:
    radial-gradient(ellipse 60% 70% at 22% 46%, var(--stage-cool), transparent 72%),
    radial-gradient(ellipse 46% 42% at 24% 38%, var(--stage-glow), transparent 68%),
    linear-gradient(160deg, var(--sheet-top), var(--sheet));
  backdrop-filter: blur(24px) saturate(135%);
  -webkit-backdrop-filter: blur(24px) saturate(135%);
  border: 1px solid var(--line-strong);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.14),
    inset 0 -1px 0 rgba(0, 0, 0, 0.18),
    0 32px 90px rgba(0, 0, 0, 0.52);
  animation: sheet-in 260ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

@keyframes scrim-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

@keyframes sheet-in {
  from {
    opacity: 0;
    transform: translateY(10px) scale(0.985);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

.preview.in-flight .model,
.preview.in-flight .stage {
  z-index: 1;
}
.preview.still .model,
.preview.still .front-leaf,
.preview.still .floor-shadow,
.preview.still .scrim,
.preview.still .sheet-paper,
.preview.still section {
  animation: none;
  transition: none;
}

header,
.actions,
.controls,
.trial-bar,
.trial-pager {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  flex-wrap: wrap;
}

header {
  padding: 0.78rem 1.15rem;
  border-bottom: 1px solid var(--line);
  background: rgba(255, 255, 255, 0.02);
}

button {
  appearance: none;
  border: 1px solid transparent;
  background: transparent;
  color: inherit;
  font: inherit;
  font-size: var(--mp-text-subbody, 0.8125rem);
  min-block-size: 2.2rem;
  padding-inline: 0.78rem;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.38rem;
  cursor: pointer;
  transition:
    background-color 0.18s ease,
    border-color 0.18s ease,
    transform 0.16s ease,
    box-shadow 0.18s ease,
    filter 0.18s ease;
}

.nav-btn {
  padding-inline: 0.78rem 0.9rem;
  background: var(--soft);
  border-color: var(--line);
}

.icon-btn {
  inline-size: 2.15rem;
  min-block-size: 2.15rem;
  padding-inline: 0;
  background: var(--soft);
  border-color: var(--line);
}

.icon-btn.sm {
  inline-size: 1.9rem;
  min-block-size: 1.9rem;
  background: transparent;
  border-color: transparent;
}

button:hover:not(:disabled),
button:focus-visible {
  background: var(--soft-hover);
  border-color: var(--line-strong);
}

button:active:not(:disabled) {
  transform: scale(0.97);
}

button:focus-visible {
  outline: 2px solid var(--tone);
  outline-offset: 2px;
}

button:disabled {
  opacity: 0.38;
  cursor: not-allowed;
}

.pin {
  margin-inline-start: auto;
  color: var(--tone);
  border-color: rgba(245, 194, 22, 0.25);
  background: rgba(245, 194, 22, 0.06);
  padding-inline: 0.9rem;
}

.pin:hover:not(:disabled) {
  background: var(--tone-soft);
  border-color: var(--tone);
}

.pin[aria-pressed='true'],
.ctrl-btn[aria-pressed='true'],
.secondary[aria-pressed='true'] {
  background: var(--tone-soft);
  border-color: var(--tone);
  color: var(--tone);
}

.content {
  display: grid;
  grid-template-columns: 48% minmax(0, 1fr);
  align-items: stretch;
}

.display {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 1.25rem 1rem 1.15rem;
  border-inline-end: 1px solid var(--line);
  background: radial-gradient(ellipse 72% 58% at 50% 48%, rgba(255, 255, 255, 0.035), transparent 72%);
}

.stage {
  position: relative;
  height: clamp(275px, 50vh, 430px);
  display: grid;
  place-items: center;
  perspective: 1450px;
  touch-action: pan-y;
  cursor: grab;
  user-select: none;
}

.dragging {
  cursor: grabbing;
}

.floor-shadow {
  position: absolute;
  inset-block-end: 8%;
  inline-size: min(50%, 16rem);
  block-size: 1.9rem;
  border-radius: 50%;
  background: radial-gradient(ellipse at center, rgba(0, 0, 0, 0.68) 0%, rgba(0, 0, 0, 0.22) 48%, transparent 74%);
  filter: blur(5px);
  pointer-events: none;
  transition:
    transform 0.25s ease-out,
    opacity 0.25s ease-out;
}

.dragging .floor-shadow,
.dragging .model {
  transition: none;
}

.model {
  --depth: min(1.38vw, 1.85vh);
  --overhang: 0px;
  position: relative;
  transform-style: preserve-3d;
  transition: transform 0.35s ease-out;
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

/* 可绕书脊翻开的前封面铰链 */
.front-leaf {
  position: absolute;
  inset: 0;
  transform-origin: left center;
  transform-style: preserve-3d;
  transform: translateZ(var(--depth)) rotateY(0deg);
  transition: transform 0.55s cubic-bezier(0.24, 0.78, 0.28, 1);
  pointer-events: none;
}

.model.is-open .front-leaf {
  transform: translateZ(var(--depth)) rotateY(-138deg);
}

.model.is-open .obi-front {
  opacity: 0;
  transition: opacity 0.2s ease;
}

.front {
  border-radius: 0 2px 2px 0;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.08);
  overflow: hidden;
}

/* 扉页位于前封面内侧 1px 处 */
.endpaper {
  transform: translateZ(calc(var(--depth) - 1px));
  background: var(--paper-color, #faf4e6);
  border-radius: 0 2px 2px 0;
}

/* 翻开的封面背面与护封内折口 */
.inner-cover {
  transform: rotateY(180deg);
  background: linear-gradient(90deg, #ede5d4 0 28%, #f8f2e4 28% 100%);
  display: grid;
  align-items: center;
  padding: 1rem 0.9rem;
  box-shadow: inset -12px 0 18px rgba(32, 22, 12, 0.14);
}

.flap-card {
  border: 1px solid rgba(120, 96, 68, 0.28);
  padding: 0.75rem;
  color: #3a3026;
  font-size: 0.72rem;
  line-height: 1.5;
  background: rgba(255, 252, 245, 0.85);
}

.flap-card strong {
  display: block;
  color: #8f6b41;
  font-size: 0.78rem;
}

.flap-card span {
  display: block;
  color: #776857;
  margin-bottom: 0.45rem;
}

.flap-card p {
  margin: 0;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* 护封压痕折线 + 动态窗光 + 局部 UV + 塑封接缝 + 烫金边框 + 镭射虹彩 */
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

.model.has-spot-uv .front::after {
  background:
    linear-gradient(128deg, transparent 26%, rgba(255, 255, 255, 0.42) 34%, transparent 40%),
    linear-gradient(
      115deg,
      transparent calc(var(--sheen-pos, 40%) - 18%),
      rgba(255, 255, 255, 0.28) var(--sheen-pos, 40%),
      transparent calc(var(--sheen-pos, 40%) + 18%)
    );
}

.model.has-holo .front::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 2;
  background: linear-gradient(
    125deg,
    rgba(255, 118, 210, 0.22),
    rgba(102, 240, 255, 0.26),
    rgba(255, 232, 118, 0.24),
    rgba(128, 255, 186, 0.22),
    rgba(176, 130, 255, 0.24)
  );
  background-size: 240% 240%;
  background-position: var(--holo-shift, 50%) 50%;
  mix-blend-mode: screen;
}

.model.has-foil .front {
  box-shadow:
    inset 0 0 0 2px rgba(232, 188, 92, 0.82),
    inset 0 0 0 5px rgba(255, 240, 178, 0.28);
}

.model.has-shrink-seam .front {
  outline: 1px solid rgba(255, 255, 255, 0.42);
  outline-offset: -4px;
}

.model.has-flap-corner .front {
  box-shadow:
    inset -8px 8px 10px -8px rgba(255, 252, 240, 0.55),
    inset -8px -8px 10px -8px rgba(32, 22, 12, 0.35);
}

.model.is-slipcase .front {
  box-shadow: inset 6px 0 0 0 var(--edge-color, #2b2420);
}

.preview-ribbon {
  position: absolute;
  inset-block-start: -1px;
  inset-inline-end: 20%;
  inline-size: 10px;
  block-size: 28px;
  background: linear-gradient(90deg, #9d322c, #c44a42 48%, #a2342e);
  border-radius: 0 0 1px 1px;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.3);
  z-index: 3;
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

.model.has-spine-crease .spine::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(
    90deg,
    transparent 16%,
    rgba(0, 0, 0, 0.22) 19%,
    rgba(255, 255, 255, 0.14) 21%,
    transparent 24%,
    transparent 78%,
    rgba(0, 0, 0, 0.2) 81%,
    transparent 85%
  );
}

.model.is-boxset .spine::after {
  content: '';
  position: absolute;
  inset: 0;
  background: repeating-linear-gradient(
    90deg,
    transparent 0 32%,
    rgba(0, 0, 0, 0.34) 32% 33.8%,
    rgba(255, 255, 255, 0.24) 33.8% 35%
  );
}

/* 书口（支持彩边印刷、纸张厚度、精装飘口与多卷套装分缝） */
.pages {
  left: calc(100% - var(--overhang));
  top: var(--overhang);
  bottom: var(--overhang);
  width: calc(var(--depth) * 2);
  transform-origin: left;
  transform: translateZ(var(--depth)) rotateY(90deg);
  background:
    linear-gradient(180deg, rgba(56, 44, 32, 0.18), transparent 8%, transparent 92%, rgba(56, 44, 32, 0.22)),
    var(--fore-edge-bg);
}

.pages-top,
.pages-bottom {
  left: 0;
  right: var(--overhang);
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
    repeating-linear-gradient(0deg, rgba(64, 48, 32, 0.14) 0 1px, transparent 1px 2.2px),
    var(--paper-color, #f4ebda);
}

.pages-top.headband::before,
.pages-bottom.headband::before {
  content: '';
  position: absolute;
  inset-block: 4px;
  inset-inline-start: 2px;
  inline-size: 6px;
  background: repeating-linear-gradient(0deg, #8b3a3a 0 4px, #dbd2c3 4px 8px);
}

.pages-top {
  top: var(--overhang);
  bottom: auto;
  transform-origin: top;
  transform: translateZ(calc(-1 * var(--depth))) rotateX(90deg);
}

.pages-bottom {
  top: auto;
  bottom: var(--overhang);
  transform-origin: bottom;
  transform: translateZ(calc(-1 * var(--depth))) rotateX(-90deg);
}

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
  align-self: center;
  justify-content: center;
  color: var(--ink);
  margin-top: 0.5rem;
  padding: 0.3rem 0.4rem;
  gap: 0.28rem;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid var(--line);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.06);
}

.ctrl-btn {
  min-block-size: 1.9rem;
  padding-inline: 0.68rem;
  border-color: transparent;
  color: var(--muted);
  font-size: var(--mp-text-caption, 0.75rem);
  font-weight: 500;
}

.ctrl-btn:hover:not(:disabled) {
  color: var(--ink);
  background: var(--soft-hover);
  border-color: transparent;
}

section {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 1.75rem 2.15rem 1.75rem 1.9rem;
  overflow-wrap: anywhere;
  font-size: var(--mp-text-body, 0.875rem);
  line-height: 1.65;
  animation: section-in 300ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

@keyframes section-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.kicker {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.45rem;
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--muted);
  letter-spacing: 0.03em;
}

.kicker > span:first-child {
  padding: 0.14rem 0.56rem;
  border-radius: 999px;
  background: var(--soft);
  border: 1px solid var(--line);
}

.rating {
  color: var(--tone);
  font-weight: 600;
}

h2 {
  font-family: Georgia, 'Songti SC', 'Noto Serif SC', serif;
  font-size: clamp(1.38rem, 2.3vw, 1.98rem);
  font-weight: 700;
  line-height: 1.28;
  letter-spacing: 0.01em;
  text-wrap: balance;
  margin: 0.55rem 0 0.25rem;
  color: inherit;
}

.craft-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.38rem;
  margin-top: 0.65rem;
}

.craft-tags span {
  font-size: 0.71rem;
  line-height: 1.3;
  padding: 0.2rem 0.58rem;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: rgba(255, 255, 255, 0.04);
  color: var(--muted);
}

.muted,
.summary,
small,
.status-note {
  color: var(--muted);
}

.summary {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0.85rem 0 0.35rem;
  font-size: var(--mp-text-subbody, 0.8125rem);
  line-height: 1.7;
}

.position {
  margin-top: 0.85rem;
  color: var(--tone);
  font-size: var(--mp-text-subbody, 0.8125rem);
  font-weight: 600;
}

.action-notice {
  align-self: flex-start;
  margin: 0.75rem 0 0;
  padding: 0.26rem 0.72rem;
  border-radius: 999px;
  background: var(--tone-soft);
  border: 1px solid rgba(245, 194, 22, 0.28);
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--tone);
}

.problem-note {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-top: 0.75rem;
  font-size: var(--mp-text-subbody, 0.8125rem);
  color: #f08e7e;
}

.ghost-inline {
  min-block-size: 1.75rem;
  padding-inline: 0.65rem;
  border: 1px solid var(--line);
}

.progress-wrap {
  display: flex;
  align-items: center;
  gap: 0.65rem;
  margin-top: 0.45rem;
}

.progress-track {
  flex: 1;
  block-size: 5px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.1);
  overflow: hidden;
}

.progress-track span {
  display: block;
  block-size: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #dba20e, var(--tone));
  box-shadow: 0 0 10px rgba(245, 194, 22, 0.35);
}

.progress-pct {
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--tone);
  font-weight: 600;
}

.actions {
  margin-top: 1.15rem;
  gap: 0.52rem;
}

.actions .read,
.compact-read {
  background: linear-gradient(135deg, #ffd13b, var(--tone));
  color: var(--tone-ink);
  border-color: rgba(255, 232, 148, 0.6);
  font-weight: 700;
  padding-inline: 1.35rem;
  min-block-size: 2.45rem;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.42),
    0 8px 22px rgba(245, 194, 22, 0.24);
}

.actions .read:hover:not(:disabled),
.compact-read:hover:not(:disabled) {
  background: linear-gradient(135deg, #ffd854, #f7ca2c);
  border-color: rgba(255, 240, 180, 0.85);
  transform: translateY(-1px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.55),
    0 10px 26px rgba(245, 194, 22, 0.32);
}

.actions .secondary,
.gaps button {
  background: var(--soft);
  border: 1px solid var(--line);
  min-block-size: 2.3rem;
  padding-inline: 0.92rem;
}

.actions .secondary:hover:not(:disabled) {
  background: var(--soft-hover);
  border-color: var(--line-strong);
  transform: translateY(-1px);
}

.gaps {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.95rem;
  max-height: 11vh;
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
  max-height: 22vh;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
  gap: 0.28rem;
  padding: 0.35rem;
  border-radius: 14px;
  border: 1px solid var(--line);
  background: rgba(0, 0, 0, 0.16);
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
  padding: 0.48rem 0.78rem;
  border: 1px solid transparent;
  border-inline-start: 3px solid transparent;
}

.volumes button[aria-current='true'] {
  background: var(--tone-soft);
  border-inline-start-color: var(--tone);
  color: var(--ink);
}

.vol-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 试读面板 */
.trial-panel {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 0.85rem;
  padding: 1.15rem;
  min-height: min(68vh, 560px);
}

.trial-bar {
  justify-content: space-between;
}

.trial-badge {
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--tone);
  background: var(--tone-soft);
  border: 1px solid rgba(245, 194, 22, 0.28);
  border-radius: 999px;
  padding: 0.24rem 0.78rem;
}

.trial-stage {
  display: grid;
  place-items: center;
  min-height: 260px;
  max-height: 54vh;
  overflow: auto;
  background: rgba(7, 10, 16, 0.65);
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 0.65rem;
}

.trial-img {
  max-width: 100%;
  max-height: 51vh;
  object-fit: contain;
  border-radius: 6px;
  box-shadow: 0 12px 34px rgba(0, 0, 0, 0.45);
}

.trial-pager {
  justify-content: center;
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
    padding: 0.55rem 0.7rem;
    gap: 0.3rem;
  }

  button {
    padding-inline: 0.65rem;
    font-size: var(--mp-text-caption, 0.75rem);
  }

  .display {
    padding: 0.85rem 0.5rem 0.65rem;
    border-inline-end: 0;
    border-bottom: 1px solid var(--line);
  }

  .stage {
    height: clamp(190px, 33vh, 295px);
  }

  .controls {
    border-radius: 16px;
  }

  .floor-shadow {
    inset-block-end: 6%;
  }

  section {
    padding: 1rem 1.2rem 1.35rem;
  }

  .summary {
    -webkit-line-clamp: 2;
    margin: 0.55rem 0 0.2rem;
  }

  .sheet {
    border-radius: 20px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .scrim,
  .sheet-paper,
  .model,
  .front-leaf,
  .floor-shadow,
  section {
    animation: none;
    transition: none;
  }
}
</style>
