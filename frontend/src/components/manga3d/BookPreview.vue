<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import {
  exploreApi,
  formatBytes,
  mangaApi,
  MANGA_STATUS_LABELS,
  type ExploreComicDetail,
  type MangaSeries,
} from '@/api/manga'
import { mangaU115Api, type U115IndexSeries } from '@/api/mangaU115'
import { readerApi, type ReaderBook, type ReaderSource } from '@/api/mangaReader'
import { useUserStore } from '@/stores'
import { buildUserPermissionContext, hasItemPermission, PERMISSION_FEATURE } from '@/utils/permission'
import { bookAppearance } from './bookAppearance'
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
  'search-author': [author: string]
}>()
const user = useUserStore()
const canSearch = computed(() =>
  hasItemPermission(
    { permission: 'search', feature: PERMISSION_FEATURE.SEARCH_RESOURCE },
    buildUserPermissionContext(user.superUser, user.permissions),
  ),
)
const volumes = shallowRef<PreviewVolume[]>([])
const localSeries = shallowRef<MangaSeries | null>(null)
const cloudSeries = shallowRef<U115IndexSeries | null>(null)
const exploreDetail = shallowRef<ExploreComicDetail | null>(null)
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
const primary = computed(() => resumeVolume(volumes.value, latest.value))
const expanded = ref(false)
const summaryExpanded = ref(false)

function formatDate(ts?: number | null) {
  if (!ts || !Number.isFinite(ts)) return ''
  const date = new Date(ts > 1e12 ? ts : ts * 1000)
  if (Number.isNaN(date.getTime())) return ''
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

function formatLanguage(lang?: string | null) {
  const raw = (lang || '').trim()
  if (!raw) return ''
  const key = raw.toLowerCase()
  if (key === 'zh' || key === 'zh-cn' || key === 'zh-hans') return '简体中文'
  if (key === 'zh-tw' || key === 'zh-hk' || key === 'zh-hant') return '繁体中文'
  if (key === 'ja' || key === 'jp') return '日语'
  if (key === 'en') return '英语'
  return raw
}

const displayTitle = computed(
  () => exploreDetail.value?.title || localSeries.value?.title_zh || localSeries.value?.title || props.book.title,
)

const altTitles = computed(() => {
  const main = displayTitle.value.trim().toLowerCase()
  const pool = [
    localSeries.value?.title_ja,
    localSeries.value?.title_en,
    localSeries.value?.title,
    ...(localSeries.value?.aliases ?? []),
    cloudSeries.value?.raw_name,
    props.book.subtitle &&
    !props.book.subtitle.startsWith('115 · ') &&
    props.book.subtitle !== '115 云书架'
      ? props.book.subtitle
      : '',
  ]
  const seen = new Set<string>([main])
  const out: string[] = []
  for (const item of pool) {
    const val = (item || '').trim()
    if (!val) continue
    const key = val.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    out.push(val)
    if (out.length >= 4) break
  }
  return out
})

const displayAuthors = computed(() => {
  const raw = exploreDetail.value?.authors?.length
    ? exploreDetail.value.authors
    : localSeries.value?.authors?.length
      ? localSeries.value.authors
      : cloudSeries.value?.author
        ? [cloudSeries.value.author]
        : (props.book.author || '').split(' / ')
  return raw.map(a => a.trim()).filter(Boolean)
})

function canClickAuthor(author: string) {
  return !isExplore.value && author !== '未知作者' && author !== '115 云书架'
}

const displayRating = computed(() => {
  const raw = exploreDetail.value?.score ?? localSeries.value?.rating ?? props.book.rating
  if (raw == null || !Number.isFinite(Number(raw)) || Number(raw) <= 0) return null
  return Number(raw)
})

const formattedRating = computed(() => {
  if (displayRating.value == null) return ''
  const v = displayRating.value
  const rounded = Math.round(v * 100) / 100
  return Math.abs(rounded * 10 - Math.round(rounded * 10)) > 0.001 ? rounded.toFixed(2) : rounded.toFixed(1)
})

const starFillPct = computed(() =>
  displayRating.value == null ? 0 : Math.min(100, Math.max(0, (displayRating.value / 10) * 100)),
)

const primaryFacts = computed(() => {
  const rows: Array<{ label: string; value: string }> = []
  const statusRaw = localSeries.value?.status
  const status =
    statusRaw && statusRaw !== 'unknown'
      ? MANGA_STATUS_LABELS[statusRaw]?.label || statusRaw
      : exploreDetail.value?.status || ''
  if (status) rows.push({ label: '状态', value: status })
  if (exploreDetail.value?.region) rows.push({ label: '地区', value: exploreDetail.value.region })
  const lang = formatLanguage(localSeries.value?.language || exploreDetail.value?.language)
  if (lang) rows.push({ label: '语言', value: lang })
  const year = localSeries.value?.year || cloudSeries.value?.year
  if (year) rows.push({ label: '年份', value: String(year) })
  const updated =
    formatDate(localSeries.value?.updated_at || cloudSeries.value?.updated_at) ||
    (isExplore.value && props.book.publisher.startsWith('更新 ') ? props.book.publisher.slice(3).trim() : '')
  if (updated) rows.push({ label: '更新', value: updated })
  return rows
})

const secondaryFacts = computed(() => {
  const rows: Array<{ label: string; value: string }> = []
  const publisher =
    localSeries.value?.publisher ||
    (!isExplore.value &&
    props.book.source !== '115' &&
    props.book.source !== 'doujin' &&
    props.book.publisher !== 'MangaPilot Library'
      ? props.book.publisher
      : '')
  if (publisher) rows.push({ label: '出版社', value: publisher })
  if (localSeries.value?.circles?.length) rows.push({ label: '社团', value: localSeries.value.circles.join(' / ') })
  if (localSeries.value?.metadata_source && localSeries.value.metadata_source !== localSeries.value.publisher) {
    rows.push({ label: '来源', value: localSeries.value.metadata_source })
  }
  const volumeText = isExplore.value
    ? exploreDetail.value?.volumes?.length
      ? `${exploreDetail.value.volumes.length} 卷`
      : ''
    : localSeries.value
      ? !localSeries.value.item_count && localSeries.value.archived_count
        ? `已归档 ${localSeries.value.archived_count}`
        : `${localSeries.value.item_count} 卷/话`
      : cloudSeries.value
        ? cloudSeries.value.picture_count > 0 && cloudSeries.value.book_count === 1
          ? `${cloudSeries.value.picture_count} 页`
          : `${cloudSeries.value.book_count} 卷/话`
        : props.book.volumeLabel
  if (volumeText) rows.push({ label: '卷数', value: volumeText })
  const bytes = localSeries.value?.total_size || cloudSeries.value?.total_size || 0
  if (bytes > 0) rows.push({ label: '容量', value: formatBytes(bytes) })
  return rows
})

const displayCategories = computed(() => {
  const source = exploreDetail.value?.categories?.length
    ? exploreDetail.value.categories
    : localSeries.value?.tags?.length
      ? localSeries.value.tags
      : cloudSeries.value?.tags?.length
        ? cloudSeries.value.tags
        : props.book.tags ?? []
  const seen = new Set<string>()
  const out: string[] = []
  for (const tag of source) {
    const val = (tag || '').trim()
    if (!val || seen.has(val)) continue
    seen.add(val)
    out.push(val)
    if (out.length >= 16) break
  }
  return out
})

const cleanSummary = computed(() => {
  const raw = (
    exploreDetail.value?.description ||
    localSeries.value?.summary ||
    props.book.summary ||
    ''
  ).trim()
  if (!raw || raw === props.book.title || raw === displayTitle.value) return ''
  if (props.book.source === '115' && (raw === cloudSeries.value?.path || raw === '来自本地 115 索引，点击即可直接在线阅读。')) {
    return ''
  }
  return raw
})
const summaryIsLong = computed(() => cleanSummary.value.length > 210 || cleanSummary.value.split('\n').length > 6)
const ownedCount = computed(() => volumes.value.filter(v => !v.disabled).length)
const unavailableCount = computed(() => volumes.value.filter(v => v.disabled).length)
const missingCount = computed(() => gaps.value.length)
const totalCollectionCount = computed(() => ownedCount.value + unavailableCount.value + missingCount.value)
const collectionPct = computed(() =>
  totalCollectionCount.value > 0 ? Math.round((ownedCount.value / totalCollectionCount.value) * 100) : 0,
)
const showCollectionOverview = computed(
  () => !isExplore.value && props.book.source !== 'doujin' && totalCollectionCount.value > 0,
)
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

type InspectView = 'front' | 'back' | 'spine' | 'edges'
const REST_TURN = 18
const ENTRY_TURN = 34
const reducedMotion =
  typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
const activeView = ref<InspectView | null>('front')
const initialTurn = () => (props.still || props.instant || reducedMotion ? REST_TURN : ENTRY_TURN)
const turn = ref(initialTurn())
const tiltX = ref(0)
const tiltY = ref(0)
const zoom = ref(1)
const frontOpen = ref(false)
const dragging = ref(false)
let settleTimer: ReturnType<typeof setTimeout> | undefined
function clearSettle() {
  if (settleTimer !== undefined) {
    clearTimeout(settleTimer)
    settleTimer = undefined
  }
}
function scheduleEntrySettle(delay: number) {
  clearSettle()
  if (props.still || props.instant || reducedMotion) {
    turn.value = REST_TURN
    activeView.value = 'front'
    return
  }
  turn.value = ENTRY_TURN
  activeView.value = 'front'
  settleTimer = setTimeout(() => {
    settleTimer = undefined
    if (!dragging.value && !frontOpen.value) turn.value = REST_TURN
  }, delay)
}
onMounted(() => {
  const flew = moveBook(props.origin)
  scheduleEntrySettle(flew ? 310 : 80)
})

const cloudKey = computed(() => `mp-3d-last:${user.userName}:${props.book.id}`)
const rad = computed(() => ((turn.value + tiltY.value) * Math.PI) / 180)
const shadowScaleX = computed(() => (0.62 + Math.abs(Math.cos(rad.value)) * 0.42) * zoom.value)
const shadowOpacity = computed(() => Math.min(0.46, 0.28 + (zoom.value - 0.75) * 0.16))
const sheenPos = computed(() => `${50 - Math.sin(rad.value) * 65}%`)
const holoShift = computed(() => `${(((turn.value + tiltY.value) * 1.4) % 200) + 50}%`)
const isFloating = computed(() => !dragging.value && !frontOpen.value && !returning.value && !props.still && !reducedMotion)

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
    width: `min(${Math.round(Math.min(64, Math.max(48, (w / h) * 82)))}%, ${Math.round((w / h) * 58)}vh)`,
    aspectRatio: `${w.toFixed(3)} / ${h.toFixed(3)}`,
    transform: `scale(${zoom.value}) rotateX(${tiltX.value.toFixed(2)}deg) rotateY(${(turn.value + tiltY.value).toFixed(2)}deg)`,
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
  clearSettle()
  flight?.stop()
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  dragging.value = true
  tiltX.value = 0
  tiltY.value = 0
  activeView.value = null
  dragOrigin = event.clientX
  dragAngle = turn.value
}
function onStageMove(event: PointerEvent) {
  if (dragging.value && event.isPrimary) {
    turn.value = dragAngle + (event.clientX - dragOrigin) * 0.85
    return
  }
  if (event.pointerType !== 'mouse' || frontOpen.value || props.still || returning.value || reducedMotion) return
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  if (!rect.width || !rect.height) return
  const nx = (event.clientX - rect.left) / rect.width - 0.5
  const ny = (event.clientY - rect.top) / rect.height - 0.5
  tiltY.value = Math.max(-5.5, Math.min(5.5, nx * 11))
  tiltX.value = Math.max(-4.5, Math.min(4.5, -ny * 9))
}
function resetTilt() {
  tiltX.value = 0
  tiltY.value = 0
}
function scale(step: number) {
  flight?.stop()
  zoom.value = Math.min(1.5, Math.max(0.75, zoom.value + step))
}
function resetView() {
  clearSettle()
  frontOpen.value = false
  turn.value = REST_TURN
  zoom.value = 1
  tiltX.value = 0
  tiltY.value = 0
  activeView.value = 'front'
}
function inspectView(target: InspectView) {
  clearSettle()
  flight?.stop()
  frontOpen.value = false
  activeView.value = target
  if (target === 'front') turn.value = REST_TURN
  else if (target === 'back') turn.value = 180
  else if (target === 'spine') turn.value = 90
  else turn.value = -90
}
function toggleCover() {
  clearSettle()
  flight?.stop()
  frontOpen.value = !frontOpen.value
  if (frontOpen.value) {
    tiltX.value = 0
    tiltY.value = 0
    turn.value = 12
    activeView.value = null
  } else {
    turn.value = REST_TURN
    activeView.value = 'front'
  }
}

const unsubscribe = new WeakMap<HTMLElement, () => void>()
const vJacket = {
  mounted(face: HTMLElement, { value }: { value: 'front' | 'back' | 'spine' | 'endpaper' }) {
    let canvas: HTMLCanvasElement
    if (value === 'endpaper') {
      const note = props.book.author || ''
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
  localSeries.value = null
  cloudSeries.value = null
  exploreDetail.value = null
  try {
    if (book.exploreComicId) {
      const detail = await exploreApi.detail(book.exploreComicId).catch(() => null)
      if (generation !== id) return
      exploreDetail.value = detail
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
      cloudSeries.value = data.series ?? null
      volumes.value = cloudVolumes(data.items, previous)
      latest.value = volumes.value.find(v => `${v.cid}:${v.id}` === previous)?.id
    } else {
      const [detail, progress] = await Promise.all([
        mangaApi.getSeriesDetail(book.seriesId),
        readerApi.progress([book.seriesId]).catch(() => null),
      ])
      if (generation !== id) return
      localSeries.value = detail.series ?? null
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
    dragging.value = false
    expanded.value = false
    summaryExpanded.value = false
    if (dialog.value) {
      frontOpen.value = false
      zoom.value = 1
      tiltX.value = 0
      tiltY.value = 0
      scheduleEntrySettle(60)
    }
    void load()
    void nextTick(() => dialog.value?.focus({ preventScroll: true }))
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  clearSettle()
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
      <span>加载中…</span>
      <button @click="emit('close')">取消</button>
    </div>
    <div v-else :key="book.id" class="sheet">
      <div class="sheet-paper" aria-hidden="true" />
      <header>
        <button class="nav-btn" @click="emit('close')">
          <ShelfIcon name="back" :size="16" />
          <span>返回</span>
        </button>
        <button v-if="!isExplore" class="pin" :aria-pressed="pinned" @click="emit('pin')">
          <ShelfIcon :name="pinned ? 'starFilled' : 'star'" :size="15" />
          <span>{{ pinned ? '取消置顶' : '置顶精选' }}</span>
        </button>
        <button class="icon-btn" aria-label="上一本" @click="emit('step', -1)">
          <ShelfIcon name="chevronLeft" :size="18" />
        </button>
        <button class="icon-btn" aria-label="下一本" @click="emit('step', 1)">
          <ShelfIcon name="chevronRight" :size="18" />
        </button>
      </header>

      <!-- 试读前几页（平铺在弹窗内，不套内层重边框卡片） -->
      <div v-if="trialOpen" class="trial-panel">
        <div class="trial-bar">
          <button class="ctrl-btn" @click="trialOpen = false">
            <ShelfIcon name="back" :size="14" />
            <span>返回</span>
          </button>
          <span class="trial-hint">试读不记录进度</span>
          <button v-if="trialVolume" class="read compact-read" @click="read(trialVolume)">开始阅读</button>
        </div>
        <div class="trial-stage">
          <div v-if="trialLoading" class="trial-skeleton" role="status" aria-label="加载试读页" />
          <p v-else-if="trialError" class="problem-note" role="alert">
            <span class="state-badge error">异常</span>
            <span>{{ trialError }}</span>
          </p>
          <img
            v-else-if="trialUrl"
            :key="trialUrl"
            :src="trialUrl"
            :alt="`${book.title} 第 ${trialPage} 页试读`"
            class="trial-img"
            @error="trialError = '图片加载失败'"
          />
        </div>
        <div v-if="trialMax > 0" class="trial-pager">
          <button class="ctrl-btn" :disabled="trialPage <= 1" @click="trialPage--">上一页</button>
          <span class="num muted">{{ trialPage }} / {{ trialMax }}</span>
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
            @pointermove="onStageMove"
            @pointerleave="resetTilt"
            @lostpointercapture="dragging = false"
            @wheel.prevent="scale($event.deltaY < 0 ? 0.1 : -0.1)"
            @dblclick="resetView"
          >
            <div class="backlight-halo" />
            <div
              class="floor-shadow"
              :class="{ 'is-floating': isFloating }"
              :style="{ transform: `scaleX(${shadowScaleX})`, opacity: shadowOpacity }"
            />
            <div
              ref="model"
              class="model"
              :class="{
                'is-floating': isFloating,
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

          <!-- 3D 视角快捷控制（保留拖动旋转与滚轮缩放） -->
          <div class="controls" role="group" aria-label="视角控制">
            <button class="ctrl-btn" :aria-pressed="!frontOpen && activeView === 'front'" @click="inspectView('front')">
              封面
            </button>
            <button class="ctrl-btn" :aria-pressed="!frontOpen && activeView === 'spine'" @click="inspectView('spine')">
              书脊
            </button>
            <button class="ctrl-btn" :aria-pressed="!frontOpen && activeView === 'back'" @click="inspectView('back')">
              封底
            </button>
            <button class="ctrl-btn" :aria-pressed="!frontOpen && activeView === 'edges'" @click="inspectView('edges')">
              侧边
            </button>
            <span class="ctrl-sep" aria-hidden="true" />
            <button class="ctrl-btn" :aria-pressed="frontOpen" @click="toggleCover">
              {{ frontOpen ? '合上' : '翻阅' }}
            </button>
            <span class="ctrl-sep" aria-hidden="true" />
            <button class="icon-btn sm" aria-label="缩小" @click="scale(-0.15)">
              <ShelfIcon name="minus" :size="15" />
            </button>
            <button class="icon-btn sm" aria-label="放大" @click="scale(0.15)">
              <ShelfIcon name="plus" :size="15" />
            </button>
          </div>
        </div>

        <section>
          <!-- 头部：标题/别名/作者 + 右侧评分（参照成熟漫画详情页信息结构，仅展示真实字段） -->
          <div class="hero-row">
            <div class="hero-main">
              <h2>{{ displayTitle }}</h2>
              <p v-if="altTitles.length" class="alt-titles">{{ altTitles.join('　') }}</p>
              <div v-if="displayAuthors.length" class="author-row">
                <span class="fact-label">作者：</span>
                <template v-for="(author, idx) in displayAuthors" :key="`${author}-${idx}`">
                  <span v-if="idx > 0" class="author-sep" aria-hidden="true"> / </span>
                  <button
                    v-if="canClickAuthor(author)"
                    type="button"
                    class="author-link"
                    @click="emit('search-author', author)"
                  >
                    {{ author }}
                  </button>
                  <span v-else>{{ author }}</span>
                </template>
              </div>
            </div>
            <div v-if="displayRating != null" class="score-panel" :aria-label="`评分 ${formattedRating} / 10`">
              <div class="score-num num">
                <strong>{{ formattedRating }}</strong>
                <span>分</span>
              </div>
              <div class="score-stars" aria-hidden="true">
                <span class="stars-bg">★★★★★</span>
                <span class="stars-fg" :style="{ width: `${starFillPct}%` }">★★★★★</span>
              </div>
            </div>
          </div>

          <!-- 结构化详情字段：状态 / 地区 / 语言 / 年份 / 更新 / 出版社 / 社团 / 卷数 / 容量 / 分类 -->
          <div v-if="primaryFacts.length || secondaryFacts.length || displayCategories.length" class="detail-facts">
            <div v-if="primaryFacts.length" class="fact-row">
              <span v-for="fact in primaryFacts" :key="fact.label" class="fact-item">
                <span class="fact-label">{{ fact.label }}：</span>
                <span class="fact-val num">{{ fact.value }}</span>
              </span>
            </div>
            <div v-if="secondaryFacts.length" class="fact-row">
              <span v-for="fact in secondaryFacts" :key="fact.label" class="fact-item">
                <span class="fact-label">{{ fact.label }}：</span>
                <span class="fact-val num">{{ fact.value }}</span>
              </span>
            </div>
            <div v-if="displayCategories.length" class="category-row">
              <span class="fact-label">分类：</span>
              <span class="category-list">
                <span v-for="cat in displayCategories" :key="cat" class="category-item">{{ cat }}</span>
              </span>
            </div>
          </div>

          <!-- 作品详情介绍（核心着重展示区） -->
          <div class="intro-block">
            <span class="intro-label">作品简介</span>
            <div v-if="loading && isExplore && !cleanSummary" class="intro-skeleton" aria-hidden="true">
              <div class="sk-line full" />
              <div class="sk-line full" />
              <div class="sk-line med" />
            </div>
            <template v-else-if="cleanSummary">
              <p
                class="summary"
                :class="{ 'is-expanded': summaryExpanded && !expanded, 'is-compact': expanded }"
              >
                {{ cleanSummary }}
              </p>
              <button
                v-if="summaryIsLong && !expanded"
                type="button"
                class="summary-toggle"
                :aria-expanded="summaryExpanded"
                @click="summaryExpanded = !summaryExpanded"
              >
                {{ summaryExpanded ? '收起' : '展开全文' }}
              </button>
            </template>
            <p v-else class="summary-empty">暂无作品简介</p>
          </div>

          <div class="slot-area">
            <!-- 与真实收藏概览、主操作行、次操作行等高对齐的骨架屏，避免加载后跳动 -->
            <div v-if="loading" class="loading-skeleton" role="status" aria-label="加载中">
              <div v-if="!isExplore && book.source !== 'doujin'" class="sk-overview">
                <div class="sk-line short" />
                <div class="sk-bar" />
              </div>
              <div class="sk-actions">
                <div class="sk-btn primary" />
                <div class="sk-btn" />
              </div>
              <div class="sk-actions sm">
                <div class="sk-btn wide" />
                <div v-if="isLocal" class="sk-btn" />
              </div>
            </div>
            <template v-else>
              <p v-if="problem" class="problem-note" role="alert">
                <span class="state-badge error">失败</span>
                <span>{{ problem }}</span>
                <button class="ghost-inline" @click="load">重试</button>
              </p>
              <p v-else-if="!isExplore && !primary.volume" class="problem-note">
                <span class="state-badge warn">空</span>
                <span>没有可读文件</span>
              </p>

              <!-- 卷册收藏概览（100% 真实数据，无嵌套重边框，整行点击展开卷册列表） -->
              <button
                v-if="showCollectionOverview"
                type="button"
                class="collection-overview"
                :aria-expanded="expanded"
                @click="selectVolumes"
              >
                <div class="ov-top">
                  <span class="ov-label">卷册收藏</span>
                  <span class="ov-count num">
                    <strong>{{ ownedCount }}</strong>
                    <span class="ov-total"> / {{ totalCollectionCount }}</span>
                  </span>
                  <span v-if="missingCount" class="state-badge warn">缺 {{ missingCount }}</span>
                  <span v-else-if="unavailableCount" class="state-badge warn">异常 {{ unavailableCount }}</span>
                  <span class="ov-pct num">{{ collectionPct }}%</span>
                  <span class="ov-action">{{ expanded ? '收起' : '查看全部' }}</span>
                </div>
                <div class="ov-track" aria-hidden="true">
                  <span :style="{ width: `${collectionPct}%` }" />
                </div>
              </button>

              <!-- 阅读进度（仅在有真实阅读卷/进度时展示） -->
              <div v-if="!isExplore && primary.volume && (latest || book.progress)" class="reading-status">
                <span class="position">{{ primary.volume.title }} · {{ primary.volume.note }}</span>
                <div
                  v-if="book.progress"
                  class="progress-wrap"
                  :aria-label="`已读 ${Math.round(book.progress * 100)}%`"
                >
                  <div class="progress-track">
                    <span :style="{ width: `${Math.round(book.progress * 100)}%` }" />
                  </div>
                  <span class="progress-pct num">{{ Math.round(book.progress * 100) }}%</span>
                </div>
              </div>

              <!-- 主要操作：阅读 / 试读 / 探索推荐快捷搜索 -->
              <div class="actions actions-primary">
                <button
                  v-if="isExplore && book.exploreComicId"
                  class="read"
                  @click="emit('navigate', { path: '/explore/detail', query: { id: book.exploreComicId } })"
                >
                  <ShelfIcon name="external" :size="13" />
                  <span>打开探索页</span>
                </button>
                <button
                  v-if="isExplore && canSearch"
                  class="secondary"
                  @click="emit('navigate', { path: '/resource', query: { keyword: displayTitle } })"
                >
                  <ShelfIcon name="search" :size="13" />
                  <span>去搜索</span>
                </button>
                <button v-if="!isExplore && primary.volume" class="read" @click="read(primary.volume)">
                  <ShelfIcon name="play" :size="13" />
                  <span>{{ primary.label }}</span>
                </button>
                <button v-if="!isExplore && primary.volume" class="secondary" @click="openTrial">试读</button>
                <button
                  v-if="book.source === '115' && !primary.volume"
                  class="secondary"
                  @click="emit('navigate', { path: '/manga/115' })"
                >
                  打开云书架
                </button>
              </div>

              <!-- 内容浏览操作 -->
              <div
                v-if="(!isExplore && book.source !== 'doujin' && volumes.length) || isLocal"
                class="actions actions-secondary"
              >
                <button
                  v-if="!isExplore && book.source !== 'doujin' && volumes.length"
                  class="ghost-btn"
                  :aria-expanded="expanded"
                  @click="selectVolumes"
                >
                  {{ expanded ? '收起卷册' : `全部 ${volumes.length} 卷` }}
                </button>
                <button
                  v-if="isLocal"
                  class="ghost-btn"
                  @click="emit('navigate', { path: '/manga/detail', query: { id: book.seriesId } })"
                >
                  详情
                </button>
              </div>

              <!-- 书架操作（弱化与阅读操作分离） -->
              <div class="actions-shelf">
                <button class="shelf-btn" :disabled="posterBusy" @click="makePoster">
                  {{ posterBusy ? '处理中…' : '设为墙面海报' }}
                </button>
                <span v-if="actionNotice" class="action-notice" role="status">{{ actionNotice }}</span>
              </div>

              <!-- 内嵌卷册与缺卷展开区（不套弹窗、无彩色左边框、整行可点） -->
              <div v-if="expanded" ref="list" class="volume-drawer">
                <div v-if="gaps.length" class="gaps">
                  <span class="state-badge warn">缺 {{ gaps.length }}</span>
                  <template v-if="canSearch">
                    <button
                      v-for="gap in gaps"
                      :key="gap"
                      class="gap-row"
                      @click="emit('navigate', { path: '/resource', query: { keyword: `${book.title} ${gap}` } })"
                    >
                      <span>{{ gap }}</span>
                      <small>去搜索</small>
                    </button>
                  </template>
                  <span v-else class="muted">{{ gaps.join('、') }}</span>
                </div>
                <div v-if="volumes.length" class="volumes">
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
              </div>
            </template>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.preview {
  --ink: #f0f2f5;
  --muted: #9aa5b4;
  --tone: #f2bd27;
  --tone-soft: rgba(242, 189, 39, 0.14);
  --tone-ink: #111720;
  --sheet: rgba(27, 36, 48, 0.94);
  --sheet-top: rgba(36, 46, 59, 0.96);
  --stage-glow: rgba(242, 189, 39, 0.09);
  --stage-cool: rgba(74, 108, 158, 0.18);
  --soft: rgba(36, 46, 59, 0.85);
  --soft-hover: rgba(53, 64, 77, 0.92);
  --line: rgba(53, 64, 77, 0.85);
  --line-strong: #35404d;
  --veil: rgba(17, 23, 32, 0.78);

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
  width: min(92rem, 96vw);
  min-height: min(82vh, 52rem);
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-width: 0;
  position: relative;
  isolation: isolate;
  border-radius: 28px;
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
.preview.in-flight .model,
.preview.in-flight .floor-shadow {
  animation: none;
  translate: 0 0;
  scale: 1;
}
.preview.in-flight .backlight-halo {
  opacity: 0;
}
.preview.still .model,
.preview.still .front-leaf,
.preview.still .floor-shadow,
.preview.still .backlight-halo,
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
  border-color: rgba(242, 189, 39, 0.28);
  background: rgba(242, 189, 39, 0.06);
  padding-inline: 0.9rem;
}

.pin:hover:not(:disabled) {
  background: var(--tone-soft);
  border-color: var(--tone);
}

.pin[aria-pressed='true'],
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
  padding: 1.25rem 1rem 1.2rem;
  border-inline-end: 1px solid var(--line);
  background: radial-gradient(ellipse 78% 66% at 50% 48%, rgba(240, 242, 245, 0.03), transparent 74%);
}

.stage {
  position: relative;
  height: clamp(400px, 68vh, 660px);
  display: grid;
  place-items: center;
  perspective: 1600px;
  touch-action: pan-y;
  cursor: grab;
  user-select: none;
}

.dragging {
  cursor: grabbing;
}

/* 书后柔和环境光晕（仅用于把深色封面与深海军蓝背景分离，不加粒子特效） */
.backlight-halo {
  position: absolute;
  inline-size: min(74%, 29rem);
  block-size: min(78%, 34rem);
  border-radius: 50%;
  background: radial-gradient(
    circle at 50% 48%,
    rgba(240, 242, 245, 0.12) 0%,
    rgba(130, 162, 206, 0.08) 42%,
    rgba(242, 189, 39, 0.04) 60%,
    transparent 76%
  );
  filter: blur(28px);
  pointer-events: none;
  transition: opacity 0.25s ease;
}

.floor-shadow {
  position: absolute;
  inset-block-end: 7.5%;
  inline-size: min(54%, 17.5rem);
  block-size: 2.3rem;
  border-radius: 50%;
  background: radial-gradient(
    ellipse at center,
    rgba(5, 9, 15, 0.72) 0%,
    rgba(5, 9, 15, 0.28) 46%,
    transparent 76%
  );
  filter: blur(13px);
  pointer-events: none;
  transition:
    transform 0.3s ease-out,
    opacity 0.3s ease-out;
}

.floor-shadow.is-floating {
  animation: shadow-breathe 5.6s ease-in-out infinite;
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
  transition: transform 0.42s cubic-bezier(0.22, 1, 0.36, 1);
}

.model.is-floating {
  animation: book-float 5.6s ease-in-out infinite;
}

@keyframes book-float {
  0%,
  100% {
    translate: 0 0;
  }
  50% {
    translate: 0 -7px;
  }
}

@keyframes shadow-breathe {
  0%,
  100% {
    scale: 1;
    filter: blur(13px);
  }
  50% {
    scale: 0.92;
    filter: blur(17px);
  }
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
  margin-top: 0.55rem;
  padding: 0.25rem 0;
  gap: 0.18rem;
}

.ctrl-sep {
  inline-size: 1px;
  block-size: 1rem;
  margin-inline: 0.32rem;
  background: var(--line);
}

.ctrl-btn {
  position: relative;
  min-block-size: 2.05rem;
  padding-inline: 0.78rem;
  border-color: transparent;
  color: var(--muted);
  font-size: var(--mp-text-caption, 0.8rem);
  font-weight: 500;
}

.ctrl-btn:hover:not(:disabled) {
  color: var(--ink);
  background: var(--soft);
  border-color: transparent;
}

.ctrl-btn[aria-pressed='true'] {
  color: var(--tone);
  background: var(--tone-soft);
  border-color: transparent;
  font-weight: 600;
}

section {
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  padding: 2.35rem 3.35rem 2.35rem 2.75rem;
  overflow-wrap: anywhere;
  font-size: var(--mp-text-body, 1rem);
  line-height: 1.75;
}

.slot-area {
  min-height: 10.5rem;
  margin-top: 1.45rem;
  padding-top: 1.2rem;
  border-top: 1px solid var(--line);
}

.hero-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
  gap: 1.25rem;
}

.hero-main {
  min-width: 0;
}

h2 {
  font-family: Georgia, 'Songti SC', 'Noto Serif SC', serif;
  font-size: clamp(1.75rem, 2.65vw, 2.35rem);
  font-weight: 700;
  line-height: 1.22;
  letter-spacing: 0.01em;
  text-wrap: balance;
  margin: 0;
  color: var(--ink);
}

.alt-titles {
  margin: 0.42rem 0 0;
  font-size: 0.92rem;
  line-height: 1.5;
  color: var(--muted);
}

.author-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.1rem 0.25rem;
  margin-top: 0.55rem;
  font-size: 0.9375rem;
  color: var(--ink);
}

.author-sep {
  color: var(--muted);
}

.score-panel {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 0.2rem;
  padding-top: 0.1rem;
  flex-shrink: 0;
}

.score-num {
  display: inline-flex;
  align-items: baseline;
  gap: 0.22rem;
  line-height: 1;
}

.score-num strong {
  font-size: clamp(1.75rem, 2.5vw, 2.25rem);
  font-weight: 700;
  color: var(--ink);
  letter-spacing: -0.02em;
}

.score-num span {
  font-size: 0.85rem;
  color: var(--muted);
}

.score-stars {
  position: relative;
  display: inline-block;
  font-size: 0.88rem;
  line-height: 1;
  letter-spacing: 0.08em;
}

.stars-bg {
  color: rgba(154, 165, 180, 0.28);
}

.stars-fg {
  position: absolute;
  inset-block: 0;
  inset-inline-start: 0;
  overflow: hidden;
  white-space: nowrap;
  color: var(--tone);
}

.author-link {
  min-block-size: 0;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  text-decoration: underline;
  text-decoration-color: rgba(154, 165, 180, 0.42);
  text-underline-offset: 0.22em;
}

.author-link:hover:not(:disabled),
.author-link:focus-visible {
  background: transparent;
  border-color: transparent;
  color: var(--tone);
  text-decoration-color: var(--tone);
}

/* 漫画详情元数据区块（扁平排布、无重边框套框、无胶囊堆砌） */
.detail-facts {
  display: flex;
  flex-direction: column;
  gap: 0.42rem;
  margin-top: 1.05rem;
  font-size: 0.9rem;
  line-height: 1.55;
}

.fact-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.3rem 1.3rem;
}

.fact-item {
  display: inline-flex;
  align-items: baseline;
}

.fact-label {
  color: var(--muted);
  flex-shrink: 0;
}

.fact-val {
  color: var(--ink);
}

.category-row {
  display: flex;
  align-items: baseline;
  gap: 0.15rem;
  margin-top: 0.12rem;
}

.category-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.28rem 0.85rem;
}

.category-item {
  color: var(--ink);
  font-size: 0.88rem;
}

.muted,
.summary,
small,
.status-note {
  color: var(--muted);
}

/* 详情介绍核心展示区 */
.intro-block {
  margin-top: 1.35rem;
  padding-top: 1.15rem;
  border-top: 1px solid var(--line);
}

.intro-label {
  display: block;
  margin-bottom: 0.55rem;
  font-size: var(--mp-text-caption, 0.8rem);
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--muted);
}

.intro-skeleton {
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
  padding-block: 0.2rem;
}

.sk-line.full {
  width: 100%;
}

.sk-line.med {
  width: 72%;
}

.summary {
  display: -webkit-box;
  -webkit-line-clamp: 7;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0;
  white-space: pre-line;
  font-size: 0.985rem;
  line-height: 1.9;
  color: rgba(240, 242, 245, 0.92);
}

.light .summary {
  color: rgba(29, 36, 48, 0.9);
}

.summary.is-expanded {
  display: block;
  -webkit-line-clamp: unset;
  overflow: visible;
}

.summary.is-compact {
  -webkit-line-clamp: 3;
}

.summary-empty {
  margin: 0;
  font-size: 0.9rem;
  color: var(--muted);
}

.summary-toggle {
  min-block-size: 0;
  margin-top: 0.5rem;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: var(--tone);
  font-size: var(--mp-text-caption, 0.82rem);
  font-weight: 500;
}

.summary-toggle:hover:not(:disabled),
.summary-toggle:focus-visible {
  background: transparent;
  border-color: transparent;
  text-decoration: underline;
  text-underline-offset: 0.2em;
}

/* 与真实结构严格等高的骨架屏 */
.loading-skeleton {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.sk-overview {
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
  padding-bottom: 0.85rem;
  border-bottom: 1px solid var(--line);
}

.sk-line,
.sk-bar,
.sk-btn,
.trial-skeleton {
  border-radius: 8px;
  background: linear-gradient(90deg, rgba(255, 255, 255, 0.05) 25%, rgba(255, 255, 255, 0.11) 50%, rgba(255, 255, 255, 0.05) 75%);
  background-size: 200% 100%;
  animation: sk-shimmer 1.3s ease-in-out infinite;
}

.sk-line {
  width: 52%;
  height: 1.1rem;
}

.sk-line.short {
  width: 38%;
}

.sk-bar {
  width: 100%;
  height: 4px;
  border-radius: 999px;
}

.sk-actions {
  display: flex;
  gap: 0.55rem;
}

.sk-actions.sm {
  gap: 0.45rem;
}

.sk-btn {
  width: 5.5rem;
  height: 2.45rem;
  border-radius: 999px;
}

.sk-btn.primary {
  width: 8.6rem;
  height: 2.65rem;
  background: linear-gradient(90deg, rgba(242, 189, 39, 0.14) 25%, rgba(242, 189, 39, 0.24) 50%, rgba(242, 189, 39, 0.14) 75%);
  background-size: 200% 100%;
}

.sk-actions.sm .sk-btn {
  height: 2.15rem;
}

.sk-btn.wide {
  width: 6.8rem;
}

.trial-skeleton {
  width: min(460px, 78%);
  height: min(62vh, 520px);
  border-radius: 8px;
}

@keyframes sk-shimmer {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: -200% 0;
  }
}

/* 卷册收藏概览条（扁平细线、无边框套框、无彩色左边框、整行可点） */
.collection-overview {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0.55rem;
  margin-bottom: 1.05rem;
  padding: 0.55rem 0.5rem 0.85rem;
  border: 0;
  border-bottom: 1px solid var(--line);
  border-radius: 8px 8px 0 0;
  background: transparent;
  text-align: left;
}

.collection-overview:hover:not(:disabled),
.collection-overview:focus-visible {
  background: var(--soft);
  border-color: var(--line);
}

.ov-top {
  display: flex;
  align-items: baseline;
  gap: 0.65rem;
  flex-wrap: wrap;
}

.ov-label {
  font-size: var(--mp-text-caption, 0.8125rem);
  color: var(--muted);
}

.ov-count strong {
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--ink);
  line-height: 1;
}

.ov-total {
  font-size: var(--mp-text-caption, 0.85rem);
  color: var(--muted);
}

.ov-pct {
  font-size: var(--mp-text-caption, 0.8125rem);
  color: var(--muted);
}

.ov-action {
  margin-inline-start: auto;
  font-size: var(--mp-text-caption, 0.78rem);
  color: var(--muted);
}

.collection-overview:hover .ov-action {
  color: var(--ink);
}

.ov-track {
  inline-size: 100%;
  block-size: 4px;
  border-radius: 999px;
  background: rgba(240, 242, 245, 0.1);
  overflow: hidden;
}

.ov-track span {
  display: block;
  block-size: 100%;
  border-radius: inherit;
  background: var(--tone);
  transition: width 0.35s ease;
}

.reading-status {
  margin-bottom: 0.85rem;
}

.position {
  color: var(--ink);
  font-size: var(--mp-text-subbody, 0.875rem);
  font-weight: 500;
}

.action-notice {
  font-size: var(--mp-text-caption, 0.8rem);
  color: var(--tone);
}

/* 标签仅留给异常状态 */
.state-badge {
  display: inline-flex;
  align-items: center;
  padding: 0.08rem 0.46rem;
  border-radius: 6px;
  font-size: 0.72rem;
  font-weight: 600;
  line-height: 1.35;
  flex-shrink: 0;
}

.state-badge.error {
  color: #ffb4a9;
  background: rgba(217, 74, 62, 0.22);
}

.state-badge.warn {
  color: #f7d979;
  background: rgba(242, 189, 39, 0.18);
}

.problem-note {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 0 0.9rem;
  font-size: var(--mp-text-subbody, 0.875rem);
  color: var(--ink);
}

.ghost-inline {
  min-block-size: 1.85rem;
  padding-inline: 0.7rem;
  border: 1px solid var(--line);
}

.progress-wrap {
  display: flex;
  align-items: center;
  gap: 0.65rem;
  margin-top: 0.35rem;
}

.progress-track {
  flex: 1;
  block-size: 3px;
  border-radius: 999px;
  background: rgba(240, 242, 245, 0.1);
  overflow: hidden;
}

.progress-track span {
  display: block;
  block-size: 100%;
  border-radius: inherit;
  background: var(--tone);
}

.progress-pct {
  font-size: var(--mp-text-caption, 0.78rem);
  color: var(--muted);
}

.actions-primary {
  gap: 0.6rem;
}

.actions-secondary {
  margin-top: 0.7rem;
  gap: 0.45rem;
}

.actions .read,
.compact-read {
  background: var(--tone);
  color: var(--tone-ink);
  border-color: transparent;
  font-weight: 700;
  padding-inline: 1.5rem;
  min-block-size: 2.68rem;
  font-size: 0.92rem;
}

.actions .read:hover:not(:disabled),
.compact-read:hover:not(:disabled) {
  filter: brightness(1.06);
}

.actions .secondary {
  background: var(--soft);
  border: 1px solid var(--line);
  min-block-size: 2.62rem;
  padding-inline: 1.18rem;
  font-weight: 500;
}

.actions .secondary:hover:not(:disabled) {
  background: var(--soft-hover);
  border-color: var(--line-strong);
}

.actions .ghost-btn {
  background: transparent;
  border: 1px solid var(--line);
  color: var(--ink);
  min-block-size: 2.15rem;
  padding-inline: 0.92rem;
}

.actions .ghost-btn:hover:not(:disabled),
.actions .ghost-btn[aria-expanded='true'] {
  background: var(--soft);
  border-color: var(--line-strong);
}

.actions-shelf {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
  margin-top: 0.85rem;
}

.shelf-btn {
  min-block-size: 1.95rem;
  padding-inline: 0.25rem;
  border: 0;
  border-radius: 6px;
  color: var(--muted);
  font-size: var(--mp-text-caption, 0.8125rem);
}

.shelf-btn:hover:not(:disabled) {
  color: var(--ink);
  background: transparent;
  text-decoration: underline;
  text-underline-offset: 0.2em;
}

.volume-drawer {
  margin-top: 1rem;
  border-top: 1px solid var(--line);
}

/* 缺卷整行可点，无内嵌套娃小按钮 */
.gaps {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  padding: 0.75rem 0 0.4rem;
  border-bottom: 1px solid var(--line);
  max-height: 14vh;
  overflow: auto;
  font-size: var(--mp-text-caption, 0.82rem);
}

.gaps > .state-badge {
  align-self: flex-start;
  margin-bottom: 0.2rem;
}

.gap-row {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  border-radius: 8px;
  padding: 0.42rem 0.65rem;
  min-block-size: 2.1rem;
  text-align: left;
  border: 0;
}

/* 卷册列表：无外框套娃、无彩色左边框，整行可点 + 细分隔线 */
.volumes {
  overflow: auto;
  max-height: 30vh;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
  scrollbar-width: thin;
}

.volumes button {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  text-align: left;
  border: 0;
  border-bottom: 1px solid rgba(53, 64, 77, 0.52);
  border-radius: 0;
  padding: 0.62rem 0.7rem;
  min-block-size: 2.55rem;
}

.volumes button:hover:not(:disabled) {
  background: var(--soft);
  border-bottom-color: rgba(53, 64, 77, 0.52);
}

.volumes button[aria-current='true'] {
  background: var(--soft);
  font-weight: 600;
  color: var(--ink);
}

.vol-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 试读面板（平铺在主卡片内，无重边框套框） */
.trial-panel {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 0.85rem;
  padding: 1.25rem 1.5rem 1.4rem;
  min-height: min(84vh, 760px);
}

.trial-bar {
  justify-content: space-between;
}

.trial-hint {
  font-size: var(--mp-text-caption, 0.78rem);
  color: var(--muted);
}

.trial-stage {
  display: grid;
  place-items: center;
  min-height: 340px;
  max-height: 70vh;
  overflow: auto;
  padding: 0.5rem;
}

.trial-img {
  max-width: 100%;
  max-height: 67vh;
  object-fit: contain;
  border-radius: 6px;
  box-shadow: 0 14px 40px rgba(0, 0, 0, 0.45);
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
    padding: 1.15rem 1.25rem 1.45rem;
  }

  .slot-area {
    min-height: 0;
    margin-top: 1.1rem;
    padding-top: 0.95rem;
  }

  .hero-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.65rem;
  }

  .score-panel {
    align-items: center;
    flex-direction: row;
    gap: 0.7rem;
  }

  .intro-block {
    margin-top: 1rem;
    padding-top: 0.95rem;
  }

  .summary {
    -webkit-line-clamp: 5;
    font-size: 0.9375rem;
  }

  .sheet {
    border-radius: 20px;
    min-height: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .scrim,
  .sheet-paper,
  .model,
  .model.is-floating,
  .front-leaf,
  .floor-shadow,
  .floor-shadow.is-floating,
  .backlight-halo,
  .ov-track span,
  .sk-line,
  .sk-bar,
  .sk-btn,
  .trial-skeleton {
    animation: none;
    transition: none;
  }
}
</style>
