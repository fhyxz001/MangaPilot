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
  type MetadataCandidate,
} from '@/api/manga'
import { mangaU115Api, type U115IndexSeries } from '@/api/mangaU115'
import { readerApi, type ReaderBook, type ReaderSource } from '@/api/mangaReader'
import { useUserStore } from '@/stores'
import { buildUserPermissionContext, hasItemPermission, PERMISSION_FEATURE } from '@/utils/permission'
import { bookAppearance } from './bookAppearance'
import {
  buildMatchedShelfBook,
  cloudVolumes,
  formatCollectionPosition,
  localVolumes,
  matchSelectedVolume,
  readingRoute,
  resumeVolume,
  selectedVolumeActionLabel,
  sortMetadataCandidates,
  type PreviewShelfBook,
  type PreviewShelfVolume,
  type PreviewVolume,
} from './bookPreview'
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
  collectionLabel?: string
  position?: number
  count?: number
  initialAction?: 'read' | 'volumes' | 'poster' | 'match' | 'trial'
  matchedBayLabel?: string
}>()
const emit = defineEmits<{
  close: []
  navigate: [to: RouteLocationRaw]
  step: [dir: -1 | 1]
  pin: []
  'wall-updated': []
  'search-author': [author: string]
  'metadata-changed': [book: ShelfBookData]
  'locate-category': [bayIndex: number]
}>()

const user = useUserStore()
const permContext = computed(() => buildUserPermissionContext(user.superUser, user.permissions))
const canSearch = computed(() =>
  hasItemPermission({ permission: 'search', feature: PERMISSION_FEATURE.SEARCH_RESOURCE }, permContext.value),
)
const canEditMetadata = computed(() => hasItemPermission({ permission: 'manage' }, permContext.value))

const rawBook = computed(() => props.book as PreviewShelfBook)
const isExplore = computed(() => Boolean(props.book.exploreComicId))
const localMatch = computed(() => (isExplore.value ? rawBook.value.localMatch ?? null : null))
const isMatchedExplore = computed(() => Boolean(isExplore.value && localMatch.value))
const targetBook = computed<PreviewShelfBook>(() => (localMatch.value as PreviewShelfBook | null) ?? rawBook.value)
const selectedVolumeProp = computed<PreviewShelfVolume | null>(() => rawBook.value.selectedVolume ?? null)
const targetIsLocal = computed(() => !targetBook.value.exploreComicId && (targetBook.value.source ?? 'local') === 'local')
const targetIsCloud = computed(() => targetBook.value.source === '115')
const targetIsDoujin = computed(() => targetBook.value.source === 'doujin')
const hasReadableSource = computed(() => !isExplore.value || isMatchedExplore.value)
const isLocal = computed(() => targetIsLocal.value)

const volumes = shallowRef<PreviewVolume[]>([])
const localSeries = shallowRef<MangaSeries | null>(null)
const cloudSeries = shallowRef<U115IndexSeries | null>(null)
const exploreDetail = shallowRef<ExploreComicDetail | null>(null)
const latest = ref<number>()
const gaps = ref<string[]>([])
const loading = ref(false)
const problem = ref('')
const actionNotice = ref('')
const matchNotice = ref('')
const matchedLocalFlag = ref(false)
const posterBusy = ref(false)
const expanded = ref(false)
const summaryExpanded = ref(false)
const moreOpen = ref(false)
const moreWrap = ref<HTMLElement>()

const isUnscrapedLocal = computed(
  () => targetIsLocal.value && targetBook.value.scraped === false && !matchedLocalFlag.value,
)
const isUnscrapedDoujin = computed(() => targetIsDoujin.value && targetBook.value.scraped === false)
const matchedByLabel = computed(() => rawBook.value.matchedBy?.trim() || '')
const bayIndex = computed(() => (typeof rawBook.value.bayIndex === 'number' ? rawBook.value.bayIndex : undefined))

const isUnread = computed(() => isUnreadBook(targetBook.value))
const obiPalette = computed(() => getObiPalette(props.book))
const app = computed(() => bookAppearance(props.book))
const primary = computed(() => resumeVolume(volumes.value, latest.value))

const matchedSelectedVolume = computed(() => matchSelectedVolume(volumes.value, selectedVolumeProp.value))
const selectedVolumeIsGap = computed(() => Boolean(selectedVolumeProp.value?.gap))
const selectedVolumeIsDisabled = computed(() =>
  Boolean(
    selectedVolumeProp.value &&
      !selectedVolumeIsGap.value &&
      (selectedVolumeProp.value.disabled || matchedSelectedVolume.value?.disabled),
  ),
)
const selectedVolumeIssue = computed(() => {
  if (!selectedVolumeProp.value) return ''
  return selectedVolumeProp.value.issue || matchedSelectedVolume.value?.issue || matchedSelectedVolume.value?.note || '暂不可读'
})
const hasReadableSelectedVolume = computed(
  () =>
    Boolean(
      selectedVolumeProp.value &&
        !selectedVolumeIsGap.value &&
        !selectedVolumeIsDisabled.value &&
        matchedSelectedVolume.value &&
        !matchedSelectedVolume.value.disabled,
    ),
)
const effectiveReadVolume = computed<PreviewVolume | undefined>(() =>
  hasReadableSelectedVolume.value ? matchedSelectedVolume.value : primary.value.volume,
)

const collectionPositionLabel = computed(() =>
  formatCollectionPosition(props.collectionLabel, props.position, props.count),
)
const canStep = computed(() => props.count === undefined || props.count > 1)
const stepDir = ref<-1 | 1>(1)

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
  return (!isExplore.value || isMatchedExplore.value) && author !== '未知作者' && author !== '115 云书架'
}
const firstClickableAuthor = computed(() => displayAuthors.value.find(canClickAuthor) ?? '')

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
    (isExplore.value && props.book.publisher?.startsWith('更新 ') ? props.book.publisher.slice(3).trim() : '')
  if (updated) rows.push({ label: '更新', value: updated })
  return rows
})

const secondaryFacts = computed(() => {
  const rows: Array<{ label: string; value: string }> = []
  const publisher =
    localSeries.value?.publisher ||
    (!isExplore.value &&
    targetBook.value.source !== '115' &&
    targetBook.value.source !== 'doujin' &&
    props.book.publisher !== 'MangaPilot Library'
      ? props.book.publisher
      : '')
  if (publisher) rows.push({ label: '出版社', value: publisher })
  if (localSeries.value?.circles?.length) rows.push({ label: '社团', value: localSeries.value.circles.join(' / ') })
  if (localSeries.value?.metadata_source && localSeries.value.metadata_source !== localSeries.value.publisher) {
    rows.push({ label: '来源', value: localSeries.value.metadata_source })
  }
  const volumeText =
    isExplore.value && !isMatchedExplore.value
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
          : targetBook.value.volumeLabel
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
  if (
    targetBook.value.source === '115' &&
    (raw === cloudSeries.value?.path || raw === '来自本地 115 索引，点击即可直接在线阅读。')
  ) {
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
  () => hasReadableSource.value && !targetIsDoujin.value && totalCollectionCount.value > 0,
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

// 内联元数据匹配状态（本地未刮削 / 重新刮削）
const matchOpen = ref(false)
const matchQuery = ref('')
const matchLoading = ref(false)
const matchError = ref('')
const matchSourceErrors = ref<Record<string, string>>({})
const matchCandidates = shallowRef<MetadataCandidate[]>([])
const matchingKey = ref('')
let matchGeneration = 0
let matchController: AbortController | undefined

const primaryReadLabel = computed(() => {
  const base = primary.value.label
  const vol = primary.value.volume
  if (isMatchedExplore.value && base === '继续阅读' && vol?.title) return `继续阅读 · ${vol.title}`
  return base
})

const selectedActionLabel = computed(() => {
  if (!matchedSelectedVolume.value) return ''
  return selectedVolumeActionLabel(
    matchedSelectedVolume.value,
    selectedVolumeProp.value?.label || matchedSelectedVolume.value.title,
  )
})

const primaryAction = computed<{
  kind: 'search-explore' | 'open-explore' | 'search-gap' | 'read-selected' | 'match' | 'read' | 'cloud-shelf' | 'none'
  label: string
  icon: 'search' | 'external' | 'play' | 'check' | 'cloud'
  volume?: PreviewVolume
  keyword?: string
}>(() => {
  if (isExplore.value && !isMatchedExplore.value) {
    if (canSearch.value) {
      return { kind: 'search-explore', label: '搜索资源', icon: 'search', keyword: displayTitle.value }
    }
    return { kind: 'open-explore', label: '打开探索页', icon: 'external' }
  }
  if (selectedVolumeIsGap.value && selectedVolumeProp.value) {
    if (canSearch.value) {
      return {
        kind: 'search-gap',
        label: `搜索 ${selectedVolumeProp.value.label}`,
        icon: 'search',
        keyword: `${displayTitle.value} ${selectedVolumeProp.value.label}`,
      }
    }
    if (primary.value.volume) {
      return { kind: 'read', label: primaryReadLabel.value, icon: 'play', volume: primary.value.volume }
    }
    return { kind: 'none', label: '', icon: 'search' }
  }
  if (hasReadableSelectedVolume.value && matchedSelectedVolume.value) {
    return {
      kind: 'read-selected',
      label: selectedActionLabel.value,
      icon: 'play',
      volume: matchedSelectedVolume.value,
    }
  }
  if (!isExplore.value && isUnscrapedLocal.value && canEditMetadata.value && !selectedVolumeIsDisabled.value) {
    return { kind: 'match', label: '匹配漫画信息', icon: 'search' }
  }
  if (primary.value.volume) {
    return { kind: 'read', label: primaryReadLabel.value, icon: 'play', volume: primary.value.volume }
  }
  if (selectedVolumeIsDisabled.value && selectedVolumeProp.value && canSearch.value) {
    return {
      kind: 'search-gap',
      label: `搜索 ${selectedVolumeProp.value.label}`,
      icon: 'search',
      keyword: `${displayTitle.value} ${selectedVolumeProp.value.label}`,
    }
  }
  if (targetIsCloud.value) {
    return { kind: 'cloud-shelf', label: '打开云书架', icon: 'cloud' }
  }
  return { kind: 'none', label: '', icon: 'play' }
})

function runPrimaryAction() {
  const action = primaryAction.value
  if (action.kind === 'search-explore' || action.kind === 'search-gap') {
    emit('navigate', { path: '/resource', query: { keyword: action.keyword || displayTitle.value } })
  } else if (action.kind === 'open-explore') {
    if (props.book.exploreComicId) {
      emit('navigate', { path: '/explore/detail', query: { id: props.book.exploreComicId } })
    }
  } else if (action.kind === 'match') {
    void openMatchPanel()
  } else if ((action.kind === 'read-selected' || action.kind === 'read') && action.volume) {
    read(action.volume)
  } else if (action.kind === 'cloud-shelf') {
    emit('navigate', { path: '/manga/115' })
  }
}

const hasSecondaryRow = computed(() => {
  if (isExplore.value && !isMatchedExplore.value) return true
  return (
    Boolean(effectiveReadVolume.value) ||
    (!targetIsDoujin.value && volumes.value.length > 0) ||
    isLocal.value ||
    isMatchedExplore.value ||
    hasOverflowItems.value
  )
})

const hasOverflowItems = computed(() => true)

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

function abortMatch() {
  matchGeneration++
  matchController?.abort()
  matchController = undefined
}

function back(): boolean {
  if (matchOpen.value) {
    matchOpen.value = false
    abortMatch()
    return true
  }
  if (moreOpen.value) {
    moreOpen.value = false
    return true
  }
  if (trialOpen.value) {
    trialOpen.value = false
    return true
  }
  if (expanded.value) {
    expanded.value = false
    return true
  }
  return false
}

function handleBack() {
  if (!back()) emit('close')
}

function stepBook(dir: -1 | 1) {
  if (!canStep.value) return
  stepDir.value = dir
  emit('step', dir)
}

function turnTrial(dir: -1 | 1): boolean {
  if (!trialOpen.value) return false
  const next = trialPage.value + dir
  if (next >= 1 && next <= trialMax.value) trialPage.value = next
  return true
}

defineExpose({
  putBack: (origin: BookOrigin, done: () => void) => moveBook(origin, done),
  back,
  turnTrial,
})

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
const transitionName = computed(() =>
  props.still || reducedMotion ? '' : stepDir.value > 0 ? 'book-swap-next' : 'book-swap-prev',
)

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

function onOutsidePointerDown(event: PointerEvent) {
  if (!moreOpen.value) return
  const target = event.target as Node | null
  if (target && moreWrap.value?.contains(target)) return
  moreOpen.value = false
}

watch(moreOpen, open => {
  if (typeof document === 'undefined') return
  if (open) document.addEventListener('pointerdown', onOutsidePointerDown, true)
  else document.removeEventListener('pointerdown', onOutsidePointerDown, true)
})

onMounted(() => {
  const flew = moveBook(props.origin)
  scheduleEntrySettle(flew ? 310 : 80)
})

const cloudKey = computed(() => `mp-3d-last:${user.userName}:${targetBook.value.id}`)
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
let consumedInitialActionFor = ''
let pointerActive = false
let pointerCaptured = false
let pointerDownId: number | null = null
let pointerDownZone: string | null = null
let dragOriginX = 0
let dragOriginY = 0
let dragAngle = 0
let didDrag = false

function startTurn(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  clearSettle()
  flight?.stop()
  pointerActive = true
  pointerCaptured = false
  pointerDownId = event.pointerId
  didDrag = false
  dragOriginX = event.clientX
  dragOriginY = event.clientY
  dragAngle = turn.value
  const target = event.target as HTMLElement | null
  pointerDownZone = target?.closest<HTMLElement>('[data-zone]')?.dataset.zone ?? null
}

function onStageMove(event: PointerEvent) {
  if (pointerActive && event.isPrimary && event.pointerId === pointerDownId) {
    const dx = event.clientX - dragOriginX
    const dy = event.clientY - dragOriginY
    if (!didDrag && Math.hypot(dx, dy) >= 5) {
      didDrag = true
      dragging.value = true
      tiltX.value = 0
      tiltY.value = 0
      activeView.value = null
      const stage = event.currentTarget as HTMLElement
      try {
        stage.setPointerCapture(event.pointerId)
        pointerCaptured = true
      } catch {
        pointerCaptured = false
      }
    }
    if (didDrag) {
      turn.value = dragAngle + dx * 0.85
    }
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

function endTurn(event: PointerEvent) {
  if (!pointerActive || event.pointerId !== pointerDownId) return
  const wasDrag = didDrag
  const zone = pointerDownZone
  pointerActive = false
  pointerDownId = null
  pointerDownZone = null
  dragging.value = false
  if (pointerCaptured) {
    try {
      ;(event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId)
    } catch {
      /* 忽略已释放指针 */
    }
    pointerCaptured = false
  }
  if (!wasDrag && zone) {
    handleZoneClick(zone)
  }
}

function cancelTurn() {
  pointerActive = false
  pointerCaptured = false
  pointerDownId = null
  pointerDownZone = null
  dragging.value = false
}

function handleZoneClick(zone: string) {
  if (zone === 'ribbon') {
    if (effectiveReadVolume.value && !effectiveReadVolume.value.disabled) {
      read(effectiveReadVolume.value)
    }
  } else if (zone === 'front') {
    toggleCover()
  } else if (zone === 'endpaper') {
    if (frontOpen.value && effectiveReadVolume.value && !effectiveReadVolume.value.disabled) {
      void openTrial()
    }
  } else if (zone === 'spine') {
    inspectView('spine')
  } else if (zone === 'back') {
    inspectView('back')
  }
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

// 触控手势：非 3D 舞台下拉关闭/收起，信息面板左右滑动切换书目
let touchStartX = 0
let touchStartY = 0
let touchInStage = false
let touchInScrollable = false
let touchInInfo = false
let touchActive = false

function onTouchStart(event: TouchEvent) {
  if (event.touches.length !== 1) {
    touchActive = false
    return
  }
  const target = event.target as HTMLElement | null
  touchStartX = event.touches[0].clientX
  touchStartY = event.touches[0].clientY
  touchInStage = Boolean(target?.closest('.stage'))
  touchInInfo = Boolean(target?.closest('section'))
  touchInScrollable = Boolean(target?.closest('.volumes, .gaps, .match-panel, .trial-stage, input, textarea'))
  touchActive = true
}

function onTouchEnd(event: TouchEvent) {
  if (!touchActive || !event.changedTouches.length) return
  touchActive = false
  const dx = event.changedTouches[0].clientX - touchStartX
  const dy = event.changedTouches[0].clientY - touchStartY
  if (touchInStage || touchInScrollable) return
  if (dy > 80 && Math.abs(dy) > Math.abs(dx) * 1.4) {
    const scroller = dialog.value
    if (!scroller || scroller.scrollTop <= 2) {
      handleBack()
    }
    return
  }
  if (touchInInfo && canStep.value && Math.abs(dx) > 72 && Math.abs(dx) > Math.abs(dy) * 1.6) {
    stepBook(dx < 0 ? 1 : -1)
  }
}

function onTouchCancel() {
  touchActive = false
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
  const target = targetBook.value
  if (target.source === '115') {
    if (!volume.cid) return
    try {
      sessionStorage.setItem(cloudKey.value, `${volume.cid}:${volume.id}`)
    } catch {
      /* 隐私模式不阻止阅读 */
    }
  }
  emit('navigate', readingRoute(target, volume))
}

async function openTrial() {
  const volume = effectiveReadVolume.value
  if (!volume || volume.disabled || !volume.id) return
  moreOpen.value = false
  matchOpen.value = false
  trialVolume.value = volume
  trialOpen.value = true
  trialLoading.value = true
  trialError.value = ''
  trialPage.value = 1
  trialBook.value = undefined
  const target = targetBook.value
  const source: ReaderSource | undefined =
    target.source === '115'
      ? { source: '115', cid: volume.cid }
      : target.source === 'doujin'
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
    if (token === generation && trialOpen.value) trialError.value = '试读加载失败，请直接进入完整阅读器重试。'
  } finally {
    if (token === generation) trialLoading.value = false
  }
}

function onTrialKey(event: KeyboardEvent) {
  if (!trialOpen.value) return
  if (event.key === 'ArrowLeft') {
    event.stopPropagation()
    turnTrial(-1)
  } else if (event.key === 'ArrowRight') {
    event.stopPropagation()
    turnTrial(1)
  }
}

async function openMatchPanel() {
  if (!targetIsLocal.value || !canEditMetadata.value) return
  moreOpen.value = false
  trialOpen.value = false
  matchOpen.value = true
  matchError.value = ''
  matchSourceErrors.value = {}
  matchQuery.value = (localSeries.value?.title || targetBook.value.title || props.book.title || '').trim()
  if (matchQuery.value) {
    await searchMetadataCandidates()
  }
}

async function searchMetadataCandidates() {
  if (!targetIsLocal.value || !canEditMetadata.value) return
  const q = matchQuery.value.trim()
  if (!q) {
    matchError.value = '请输入书名关键词'
    return
  }
  abortMatch()
  const bookToken = generation
  const reqToken = matchGeneration
  const controller = new AbortController()
  matchController = controller
  matchLoading.value = true
  matchError.value = ''
  matchSourceErrors.value = {}
  try {
    const res = await mangaApi.searchMetadata(q, 8, controller.signal)
    if (controller.signal.aborted || bookToken !== generation || reqToken !== matchGeneration || !matchOpen.value) {
      return
    }
    matchCandidates.value = sortMetadataCandidates(res.candidates ?? [])
    matchSourceErrors.value = res.errors ?? {}
    if (!matchCandidates.value.length) {
      matchError.value = '未找到匹配候选，可尝试缩短关键词重新搜索。'
    }
  } catch (error) {
    if (controller.signal.aborted || bookToken !== generation || reqToken !== matchGeneration || !matchOpen.value) {
      return
    }
    matchError.value = error instanceof Error ? error.message : '搜索元数据失败，请重试。'
  } finally {
    if (reqToken === matchGeneration) {
      matchLoading.value = false
      if (matchController === controller) matchController = undefined
    }
  }
}

async function applyMetadataCandidate(candidate: MetadataCandidate) {
  if (!targetIsLocal.value || !canEditMetadata.value || matchingKey.value) return
  const seriesId = targetBook.value.seriesId
  if (!seriesId) return
  abortMatch()
  const bookToken = generation
  const reqToken = matchGeneration
  const key = `${candidate.source}:${candidate.id}`
  matchingKey.value = key
  matchError.value = ''
  try {
    await mangaApi.matchSeriesMetadata(seriesId, { source: candidate.source, id: candidate.id }, true, true)
    if (bookToken !== generation || reqToken !== matchGeneration) return
    const [detail, progress] = await Promise.all([
      mangaApi.getSeriesDetail(seriesId),
      readerApi.progress([seriesId]).catch(() => null),
    ])
    if (bookToken !== generation) return
    if (detail.series) localSeries.value = detail.series
    const seriesProgress = progress?.[seriesId]
    volumes.value = localVolumes(detail.items ?? [], seriesProgress)
    latest.value = seriesProgress?.latest.id
    gaps.value = [
      ...(detail.gaps?.volumes || []).map(v => `第${v}卷`),
      ...(detail.gaps?.chapters || []).map(v => `第${v}话`),
    ]
    matchedLocalFlag.value = true
    const updatedBook = detail.series ? buildMatchedShelfBook(targetBook.value, detail.series) : targetBook.value
    emit('metadata-changed', updatedBook)
    matchOpen.value = false
    matchNotice.value = '已完成匹配'
  } catch (error) {
    if (bookToken !== generation) return
    matchError.value = error instanceof Error ? error.message : '匹配失败，请重试。'
  } finally {
    if (matchingKey.value === key) matchingKey.value = ''
  }
}

async function makePoster() {
  if (posterBusy.value) return
  moreOpen.value = false
  posterBusy.value = true
  actionNotice.value = ''
  const token = generation
  try {
    const source = frontCanvas.value ?? generateFrontCoverCanvas(props.book)
    const result = await addCoverPosterToWall(source)
    if (token !== generation) return
    actionNotice.value = result.message
    if (result.ok) emit('wall-updated')
  } catch {
    try {
      const fallback = generateFrontCoverCanvas(props.book)
      const result = await addCoverPosterToWall(fallback)
      if (token !== generation) return
      actionNotice.value = result.message
      if (result.ok) emit('wall-updated')
    } catch {
      if (token === generation) actionNotice.value = '海报制作失败，请检查浏览器存储权限。'
    }
  } finally {
    if (token === generation) posterBusy.value = false
  }
}

async function selectVolumes(forceOpen?: boolean) {
  moreOpen.value = false
  expanded.value = typeof forceOpen === 'boolean' ? forceOpen : !expanded.value
  if (!expanded.value) return
  await nextTick()
  const current = list.value?.querySelector<HTMLElement>('[aria-current=true]')
  current?.focus({ preventScroll: true })
  current?.scrollIntoView?.({ block: 'nearest' })
}

function searchGapsFromMenu() {
  moreOpen.value = false
  if (!gaps.value.length || !canSearch.value) return
  emit('navigate', { path: '/resource', query: { keyword: `${displayTitle.value} ${gaps.value[0]}` } })
}

function searchAuthorFromMenu() {
  moreOpen.value = false
  if (firstClickableAuthor.value) emit('search-author', firstClickableAuthor.value)
}

function togglePinFromMenu() {
  moreOpen.value = false
  emit('pin')
}

function openDetailFromMenu() {
  moreOpen.value = false
  if (isLocal.value) emit('navigate', { path: '/manga/detail', query: { id: targetBook.value.seriesId } })
}

function openDoujinEditFromMenu() {
  moreOpen.value = false
  emit('navigate', { path: '/manga/doujin' })
}

async function loadLocalLibrary(book: PreviewShelfBook, token: number) {
  if (book.source === 'doujin') {
    if (book.doujinId) {
      volumes.value = [{ id: book.doujinId, title: book.title, note: book.volumeLabel, finished: book.progress === 1 }]
      if (book.progress) latest.value = book.doujinId
    }
    return
  }
  if (book.source === '115') {
    let previous: string | null = null
    try {
      previous = sessionStorage.getItem(`mp-3d-last:${user.userName}:${book.id}`)
    } catch {
      /* 使用首卷 */
    }
    const data = await mangaU115Api.getIndexSeriesDetail(book.seriesId)
    if (generation !== token) return
    cloudSeries.value = data.series ?? null
    volumes.value = cloudVolumes(data.items, previous)
    latest.value = volumes.value.find(v => `${v.cid}:${v.id}` === previous)?.id
    return
  }
  const [detail, progress] = await Promise.all([
    mangaApi.getSeriesDetail(book.seriesId),
    readerApi.progress([book.seriesId]).catch(() => null),
  ])
  if (generation !== token) return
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

async function runInitialAction(bookId: string) {
  if (!props.initialAction || consumedInitialActionFor === bookId) return
  consumedInitialActionFor = bookId
  const action = props.initialAction
  if (action === 'volumes') {
    if (!targetIsDoujin.value && volumes.value.length) await selectVolumes(true)
  } else if (action === 'trial') {
    if (effectiveReadVolume.value) await openTrial()
  } else if (action === 'match') {
    if (targetIsLocal.value && canEditMetadata.value) await openMatchPanel()
  } else if (action === 'poster') {
    await makePoster()
  } else if (action === 'read' && !props.instant) {
    if (!problem.value && effectiveReadVolume.value) read(effectiveReadVolume.value)
  }
}

async function load() {
  const id = ++generation
  const book = rawBook.value
  const match = book.exploreComicId ? (book.localMatch as PreviewShelfBook | undefined) : undefined
  loading.value = true
  problem.value = ''
  actionNotice.value = ''
  trialOpen.value = false
  trialBook.value = undefined
  moreOpen.value = false
  latest.value = undefined
  gaps.value = []
  volumes.value = []
  localSeries.value = null
  cloudSeries.value = null
  exploreDetail.value = null
  try {
    if (book.exploreComicId && match) {
      const [detail] = await Promise.all([
        exploreApi.detail(book.exploreComicId).catch(() => null),
        loadLocalLibrary(match, id),
      ])
      if (generation !== id) return
      exploreDetail.value = detail
    } else if (book.exploreComicId) {
      const detail = await exploreApi.detail(book.exploreComicId).catch(() => null)
      if (generation !== id) return
      exploreDetail.value = detail
    } else {
      await loadLocalLibrary(book, id)
    }
  } catch {
    if (generation !== id) return
    problem.value = '暂时无法加载卷册。'
  } finally {
    if (generation === id) loading.value = false
  }
  if (generation !== id) return
  if (props.instant && !problem.value && hasReadableSource.value && effectiveReadVolume.value) {
    read(effectiveReadVolume.value)
    return
  }
  await runInitialAction(book.id)
}

watch(
  () => props.book.id,
  () => {
    abortMatch()
    dragging.value = false
    cancelTurn()
    expanded.value = false
    summaryExpanded.value = false
    moreOpen.value = false
    matchOpen.value = false
    matchError.value = ''
    matchSourceErrors.value = {}
    matchCandidates.value = []
    matchingKey.value = ''
    matchNotice.value = ''
    matchedLocalFlag.value = false
    posterBusy.value = false
    consumedInitialActionFor = ''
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
  abortMatch()
  flight?.stop()
  generation++
  if (typeof document !== 'undefined') {
    document.removeEventListener('pointerdown', onOutsidePointerDown, true)
  }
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
    @click.self="handleBack"
    @keydown="onTrialKey"
    @wheel.stop
  >
    <div class="scrim" aria-hidden="true" />
    <div v-if="instant && loading" class="instant-loading" role="status">
      <span>加载中…</span>
      <button @click="emit('close')">取消</button>
    </div>
    <div
      v-else
      class="sheet"
      @touchstart.passive="onTouchStart"
      @touchend.passive="onTouchEnd"
      @touchcancel.passive="onTouchCancel"
    >
      <div class="sheet-paper" aria-hidden="true" />
      <header>
        <button class="nav-btn" @click="handleBack">
          <ShelfIcon name="back" :size="16" />
          <span>放回书架</span>
        </button>

        <span v-if="collectionPositionLabel" class="header-pos num">{{ collectionPositionLabel }}</span>

        <div class="header-right">
          <button
            v-if="!isExplore"
            class="icon-btn pin-icon"
            :aria-label="pinned ? '取消置顶' : '置顶精选'"
            :aria-pressed="pinned"
            :title="pinned ? '取消置顶' : '置顶精选'"
            @click="emit('pin')"
          >
            <ShelfIcon :name="pinned ? 'starFilled' : 'star'" :size="16" />
          </button>
          <button class="icon-btn" aria-label="上一本" :disabled="!canStep" @click="stepBook(-1)">
            <ShelfIcon name="chevronLeft" :size="18" />
          </button>
          <button class="icon-btn" aria-label="下一本" :disabled="!canStep" @click="stepBook(1)">
            <ShelfIcon name="chevronRight" :size="18" />
          </button>
        </div>
      </header>

      <Transition :name="transitionName" mode="out-in">
        <div :key="book.id" class="sheet-body">
          <!-- 内联元数据匹配面板（保留书目预览上下文，匹配完成后原地刷新） -->
          <div v-if="matchOpen" class="match-panel">
            <div class="match-bar">
              <button class="ctrl-btn" @click="back()">
                <ShelfIcon name="back" :size="14" />
                <span>返回详情</span>
              </button>
              <span class="match-heading">匹配漫画信息 · {{ displayTitle }}</span>
            </div>
            <form class="match-search" @submit.prevent="searchMetadataCandidates">
              <input
                v-model="matchQuery"
                type="search"
                class="match-input"
                placeholder="输入漫画标题或别名搜索"
                aria-label="元数据搜索关键词"
              />
              <button type="submit" class="read compact-read" :disabled="matchLoading">
                <ShelfIcon name="search" :size="13" />
                <span>{{ matchLoading ? '搜索中…' : '搜索' }}</span>
              </button>
            </form>
            <p v-if="matchError" class="problem-note match-error" role="alert">
              <span class="state-badge warn">提示</span>
              <span>{{ matchError }}</span>
            </p>
            <p v-if="Object.keys(matchSourceErrors).length" class="match-source-errors">
              部分来源暂不可用：{{ Object.keys(matchSourceErrors).join('、') }}
            </p>
            <div v-if="matchLoading" class="match-skeleton" role="status" aria-label="搜索元数据候选中">
              <div v-for="idx in 3" :key="idx" class="sk-candidate" />
            </div>
            <div v-else-if="matchCandidates.length" class="match-list">
              <button
                v-for="cand in matchCandidates"
                :key="`${cand.source}:${cand.id}`"
                type="button"
                class="match-row"
                :disabled="Boolean(matchingKey)"
                @click="applyMetadataCandidate(cand)"
              >
                <div class="match-thumb">
                  <img
                    v-if="cand.cover_url || cand.remote_cover_url"
                    :src="cand.cover_url || cand.remote_cover_url || ''"
                    :alt="cand.title_zh || cand.title"
                    loading="lazy"
                  />
                  <span v-else class="match-thumb-empty">无图</span>
                </div>
                <div class="match-meta">
                  <div class="match-title-line">
                    <strong>{{ cand.title_zh || cand.title }}</strong>
                    <span class="state-badge neutral">{{ cand.source }}</span>
                    <span v-if="cand.year" class="muted num">{{ cand.year }}</span>
                  </div>
                  <p v-if="cand.authors?.length" class="muted match-sub">{{ cand.authors.join(' / ') }}</p>
                  <p v-else-if="cand.title_ja || cand.title_en" class="muted match-sub">
                    {{ cand.title_ja || cand.title_en }}
                  </p>
                </div>
                <span class="match-apply">{{ matchingKey === `${cand.source}:${cand.id}` ? '匹配中…' : '选择' }}</span>
              </button>
            </div>
          </div>

          <!-- 试读前几页（平铺在弹窗内，不套内层重边框卡片） -->
          <div v-else-if="trialOpen" class="trial-panel">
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
                :alt="`${displayTitle} 第 ${trialPage} 页试读`"
                class="trial-img"
                @error="trialError = '图片加载失败'"
              />
            </div>
            <div v-if="trialMax > 0" class="trial-pager">
              <button class="ctrl-btn" :disabled="trialPage <= 1" @click="turnTrial(-1)">上一页</button>
              <span class="num muted">{{ trialPage }} / {{ trialMax }}</span>
              <button class="ctrl-btn" :disabled="trialPage >= trialMax" @click="turnTrial(1)">下一页</button>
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
                @pointerup="endTurn"
                @pointercancel="cancelTurn"
                @pointerleave="resetTilt"
                @lostpointercapture="cancelTurn"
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
                  <!-- 翻开封面后露出的扉页与衬纸（点击进入试读） -->
                  <div v-jacket="'endpaper'" class="face endpaper" data-zone="endpaper" />
                  <!-- 铰链式前封面与内折口（点击绕书脊翻开，点击书签直接阅读） -->
                  <div class="front-leaf">
                    <div v-jacket="'front'" class="face front" data-zone="front">
                      <img
                        v-if="book.coverUrl && !covers"
                        alt=""
                        :src="book.coverUrl"
                        draggable="false"
                        @error="($event.target as HTMLImageElement).hidden = true"
                      />
                      <span v-if="targetBook.progress && targetBook.progress < 1" class="preview-ribbon" data-zone="ribbon" />
                    </div>
                    <div class="face inner-cover">
                      <div class="flap-card">
                        <strong>{{ app.bindingLabel }}</strong>
                        <span>{{ book.publisher }}</span>
                        <p>{{ book.summary || book.title }}</p>
                      </div>
                    </div>
                  </div>
                  <div v-jacket="'back'" class="face back" data-zone="back" />
                  <div v-jacket="'spine'" class="face spine" data-zone="spine" />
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

              <!-- 3D 视角快捷控制（保留拖动旋转、热区直击与滚轮缩放） -->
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
              <!-- 头部：标题/入库标识/别名/作者 + 右侧评分 -->
              <div class="hero-row">
                <div class="hero-main">
                  <div v-if="isMatchedExplore" class="match-state-row">
                    <span class="state-badge owned">已入库</span>
                    <span v-if="matchedByLabel" class="muted match-by">{{ matchedByLabel }}</span>
                  </div>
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
                <!-- 与真实结构等高的骨架屏，避免加载后跳动 -->
                <div v-if="loading" class="loading-skeleton" role="status" aria-label="加载中">
                  <div v-if="hasReadableSource && !targetIsDoujin" class="sk-overview">
                    <div class="sk-line short" />
                    <div class="sk-bar" />
                  </div>
                  <div class="sk-actions">
                    <div class="sk-btn primary" />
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
                  <p v-else-if="hasReadableSource && !primary.volume" class="problem-note">
                    <span class="state-badge warn">空</span>
                    <span>没有可读文件</span>
                  </p>

                  <!-- 书脊点击传入的缺卷或异常卷提示 -->
                  <p v-if="selectedVolumeIsGap && selectedVolumeProp" class="problem-note callout-note" role="status">
                    <span class="state-badge warn">缺卷</span>
                    <span>{{ selectedVolumeProp.label }} 尚未入库</span>
                  </p>
                  <p v-else-if="selectedVolumeIsDisabled && selectedVolumeProp" class="problem-note callout-note" role="alert">
                    <span class="state-badge error">异常</span>
                    <span>{{ selectedVolumeProp.label }} · {{ selectedVolumeIssue }}</span>
                  </p>

                  <!-- 未刮削提示 -->
                  <p v-if="!isExplore && (isUnscrapedLocal || isUnscrapedDoujin)" class="subtle-prompt" role="status">
                    尚未匹配漫画元数据
                  </p>

                  <!-- 匹配完成确认与可选定位 -->
                  <div v-if="matchNotice" class="match-notice" role="status">
                    <ShelfIcon name="check" :size="14" />
                    <span>{{ matchNotice }}</span>
                    <span v-if="matchedBayLabel" class="muted">· {{ matchedBayLabel }}</span>
                    <button
                      v-if="bayIndex !== undefined"
                      type="button"
                      class="ghost-inline"
                      @click="emit('locate-category', bayIndex)"
                    >
                      查看位置
                    </button>
                  </div>

                  <!-- 卷册收藏概览（100% 真实数据，无嵌套重边框，整行点击展开卷册列表） -->
                  <button
                    v-if="showCollectionOverview"
                    type="button"
                    class="collection-overview"
                    :aria-expanded="expanded"
                    @click="selectVolumes()"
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
                  <div v-if="hasReadableSource && effectiveReadVolume && (latest || targetBook.progress)" class="reading-status">
                    <span class="position">{{ effectiveReadVolume.title }} · {{ effectiveReadVolume.note }}</span>
                    <div
                      v-if="targetBook.progress"
                      class="progress-wrap"
                      :aria-label="`已读 ${Math.round(targetBook.progress * 100)}%`"
                    >
                      <div class="progress-track">
                        <span :style="{ width: `${Math.round(targetBook.progress * 100)}%` }" />
                      </div>
                      <span class="progress-pct num">{{ Math.round(targetBook.progress * 100) }}%</span>
                    </div>
                  </div>

                  <!-- 单一明确主操作 -->
                  <div v-if="primaryAction.kind !== 'none'" class="actions actions-primary">
                    <button class="read" @click="runPrimaryAction">
                      <ShelfIcon :name="primaryAction.icon" :size="13" />
                      <span>{{ primaryAction.label }}</span>
                    </button>
                  </div>

                  <!-- 次操作行 + 更多溢出菜单 -->
                  <div v-if="hasSecondaryRow" class="actions actions-secondary">
                    <button
                      v-if="primaryAction.kind === 'match' && primary.volume"
                      class="ghost-btn"
                      @click="read(primary.volume)"
                    >
                      直接阅读
                    </button>
                    <button
                      v-if="hasReadableSource && effectiveReadVolume"
                      class="ghost-btn"
                      @click="openTrial"
                    >
                      试读
                    </button>
                    <button
                      v-if="hasReadableSource && !targetIsDoujin && volumes.length"
                      class="ghost-btn"
                      :aria-expanded="expanded"
                      @click="selectVolumes()"
                    >
                      {{ expanded ? '收起卷册' : '全部卷册' }}
                    </button>
                    <button
                      v-if="isLocal"
                      class="ghost-btn"
                      @click="emit('navigate', { path: '/manga/detail', query: { id: targetBook.seriesId } })"
                    >
                      详情
                    </button>
                    <button
                      v-if="isExplore && book.exploreComicId && (isMatchedExplore || canSearch)"
                      class="ghost-btn"
                      @click="emit('navigate', { path: '/explore/detail', query: { id: book.exploreComicId } })"
                    >
                      探索详情
                    </button>
                    <button
                      v-if="isMatchedExplore && gaps.length && canSearch"
                      class="ghost-btn"
                      @click="searchGapsFromMenu"
                    >
                      搜索缺卷
                    </button>

                    <div v-if="hasOverflowItems" ref="moreWrap" class="more-wrap">
                      <button
                        type="button"
                        class="ghost-btn more-btn"
                        aria-label="更多操作"
                        aria-haspopup="menu"
                        :aria-expanded="moreOpen"
                        @click="moreOpen = !moreOpen"
                      >
                        <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
                          <circle cx="5.5" cy="12" r="1.75" />
                          <circle cx="12" cy="12" r="1.75" />
                          <circle cx="18.5" cy="12" r="1.75" />
                        </svg>
                      </button>
                      <div v-if="moreOpen" class="more-menu" role="menu">
                        <button v-if="!isExplore" type="button" role="menuitem" @click="togglePinFromMenu">
                          {{ pinned ? '取消置顶' : '置顶精选' }}
                        </button>
                        <button type="button" role="menuitem" :disabled="posterBusy" @click="makePoster">
                          {{ posterBusy ? '处理中…' : '设为墙面海报' }}
                        </button>
                        <button v-if="firstClickableAuthor" type="button" role="menuitem" @click="searchAuthorFromMenu">
                          查看作者其他作品
                        </button>
                        <button v-if="gaps.length && canSearch" type="button" role="menuitem" @click="searchGapsFromMenu">
                          搜索缺失卷册
                        </button>
                        <button
                          v-if="targetIsLocal && canEditMetadata"
                          type="button"
                          role="menuitem"
                          @click="openMatchPanel"
                        >
                          {{ targetBook.scraped === false && !matchedLocalFlag ? '匹配漫画信息' : '重新刮削' }}
                        </button>
                        <button
                          v-if="targetIsDoujin && canEditMetadata"
                          type="button"
                          role="menuitem"
                          @click="openDoujinEditFromMenu"
                        >
                          编辑同人志元数据
                        </button>
                        <button v-if="targetIsLocal" type="button" role="menuitem" @click="openDetailFromMenu">
                          打开完整详情页
                        </button>
                      </div>
                    </div>
                  </div>

                  <p v-if="actionNotice" class="action-notice" role="status">{{ actionNotice }}</p>

                  <!-- 内嵌卷册与缺卷展开区（不套弹窗、无彩色左边框、整行可点） -->
                  <div v-if="expanded" ref="list" class="volume-drawer">
                    <div v-if="gaps.length" class="gaps">
                      <span class="state-badge warn">缺 {{ gaps.length }}</span>
                      <template v-if="canSearch">
                        <button
                          v-for="gap in gaps"
                          :key="gap"
                          class="gap-row"
                          @click="emit('navigate', { path: '/resource', query: { keyword: `${targetBook.title} ${gap}` } })"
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
                        :aria-current="effectiveReadVolume === v"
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
      </Transition>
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
  --menu-bg: #1e2835;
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
  --menu-bg: #ffffff;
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

.sheet-body {
  min-width: 0;
  min-height: 0;
  display: grid;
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

.book-swap-next-enter-active,
.book-swap-next-leave-active,
.book-swap-prev-enter-active,
.book-swap-prev-leave-active {
  transition:
    opacity 0.18s ease,
    transform 0.22s cubic-bezier(0.22, 1, 0.36, 1);
}

.book-swap-next-enter-from,
.book-swap-prev-leave-to {
  opacity: 0;
  transform: translateX(18px);
}

.book-swap-next-leave-to,
.book-swap-prev-enter-from {
  opacity: 0;
  transform: translateX(-18px);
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
.trial-pager,
.match-bar,
.header-right {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  flex-wrap: wrap;
}

header {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  padding: 0.78rem 1.15rem;
  border-bottom: 1px solid var(--line);
  background: rgba(255, 255, 255, 0.02);
}

header > .nav-btn {
  justify-self: start;
}

.header-pos {
  grid-column: 2;
  justify-self: center;
  font-size: var(--mp-text-caption, 0.8125rem);
  color: var(--muted);
  letter-spacing: 0.03em;
  white-space: nowrap;
}

.header-right {
  grid-column: 3;
  justify-self: end;
  flex-wrap: nowrap;
  gap: 0.35rem;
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
  padding-inline: 0.72rem 0.92rem;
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

.pin-icon {
  color: var(--muted);
}

.pin-icon[aria-pressed='true'] {
  background: var(--tone-soft);
  border-color: var(--tone);
  color: var(--tone);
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

.face.front,
.face.spine,
.face.back {
  pointer-events: auto;
  cursor: pointer;
}

.model.is-open .face.front {
  pointer-events: none;
}

.model.is-open .face.endpaper {
  pointer-events: auto;
  cursor: pointer;
}

.dragging .face {
  cursor: grabbing;
}

.face :deep(canvas),
.face img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  pointer-events: none;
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
  font-size: var(--mp-text-caption);
  line-height: 1.5;
  background: rgba(255, 252, 245, 0.85);
}

.flap-card strong {
  display: block;
  color: #8f6b41;
  font-size: var(--mp-text-caption);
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
  pointer-events: none;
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
  pointer-events: none;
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
  inline-size: 12px;
  block-size: 32px;
  background: linear-gradient(90deg, #9d322c, #c44a42 48%, #a2342e);
  border-radius: 0 0 1px 1px;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.3);
  z-index: 4;
  pointer-events: auto;
  cursor: pointer;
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
  pointer-events: none;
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
  pointer-events: none;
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

.match-state-row {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  margin-bottom: 0.45rem;
}

.match-by {
  font-size: var(--mp-text-caption, 0.78rem);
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
  font-size: var(--mp-text-body);
  line-height: 1.5;
  color: var(--muted);
}

.author-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.1rem 0.25rem;
  margin-top: 0.55rem;
  font-size: var(--mp-text-body);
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
  font-size: var(--mp-text-body);
  color: var(--muted);
}

.score-stars {
  position: relative;
  display: inline-block;
  font-size: var(--mp-text-body);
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
  font-size: var(--mp-text-body);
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
  font-size: var(--mp-text-body);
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
  font-size: var(--mp-text-title);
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
  font-size: var(--mp-text-body);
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
.trial-skeleton,
.sk-candidate {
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

.sk-candidate {
  width: 100%;
  height: 4.5rem;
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
  font-size: var(--mp-text-page-title);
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

.subtle-prompt {
  margin: 0 0 0.75rem;
  font-size: var(--mp-text-caption, 0.82rem);
  color: var(--muted);
}

.match-notice {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.45rem;
  margin-bottom: 0.85rem;
  font-size: var(--mp-text-caption, 0.84rem);
  color: var(--tone);
}

.action-notice {
  margin: 0.6rem 0 0;
  font-size: var(--mp-text-caption, 0.8rem);
  color: var(--tone);
}

/* 状态徽章 */
.state-badge {
  display: inline-flex;
  align-items: center;
  padding: 0.08rem 0.46rem;
  border-radius: 6px;
  font-size: var(--mp-text-caption);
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

.state-badge.owned {
  color: #9be4b7;
  background: rgba(56, 161, 105, 0.22);
}

.light .state-badge.owned {
  color: #166534;
  background: rgba(22, 101, 52, 0.12);
}

.state-badge.neutral {
  color: var(--muted);
  background: var(--soft);
}

.problem-note {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 0 0.85rem;
  font-size: var(--mp-text-subbody, 0.875rem);
  color: var(--ink);
}

.callout-note {
  font-weight: 500;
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
  font-size: var(--mp-text-body);
}

.actions .read:hover:not(:disabled),
.compact-read:hover:not(:disabled) {
  filter: brightness(1.06);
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

.more-wrap {
  position: relative;
}

.actions .more-btn {
  padding-inline: 0.62rem;
  min-inline-size: 2.25rem;
}

.more-menu {
  position: absolute;
  inset-block-start: calc(100% + 0.4rem);
  inset-inline-start: 0;
  z-index: 20;
  min-inline-size: 11.5rem;
  display: flex;
  flex-direction: column;
  padding: 0.35rem;
  border-radius: 14px;
  background: var(--menu-bg);
  border: 1px solid var(--line-strong);
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.42);
}

.more-menu button {
  width: 100%;
  justify-content: flex-start;
  border-radius: 9px;
  min-block-size: 2.2rem;
  padding-inline: 0.72rem;
  font-size: var(--mp-text-caption, 0.82rem);
  white-space: nowrap;
}

.more-menu button:hover:not(:disabled) {
  background: var(--soft);
  border-color: transparent;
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

/* 内联元数据匹配面板 */
.match-panel {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  padding: 1.35rem 2rem 1.7rem;
  min-height: min(76vh, 640px);
}

.match-bar {
  justify-content: space-between;
  gap: 0.75rem;
}

.match-heading {
  font-size: var(--mp-text-subbody, 0.9rem);
  font-weight: 600;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.match-search {
  display: flex;
  gap: 0.6rem;
  align-items: center;
}

.match-input {
  flex: 1;
  min-width: 0;
  min-block-size: 2.5rem;
  padding: 0.45rem 0.95rem;
  border-radius: 999px;
  border: 1px solid var(--line-strong);
  background: var(--soft);
  color: var(--ink);
  font: inherit;
  font-size: var(--mp-text-subbody, 0.88rem);
}

.match-input:focus-visible {
  outline: 2px solid var(--tone);
  outline-offset: 2px;
}

.match-error {
  margin: 0;
}

.match-source-errors {
  margin: -0.35rem 0 0;
  font-size: var(--mp-text-caption, 0.78rem);
  color: var(--muted);
}

.match-skeleton {
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
}

.match-list {
  display: flex;
  flex-direction: column;
  overflow: auto;
  max-height: 58vh;
  border-top: 1px solid var(--line);
}

.match-row {
  display: grid;
  grid-template-columns: 3.1rem minmax(0, 1fr) auto;
  align-items: center;
  gap: 0.9rem;
  width: 100%;
  padding: 0.7rem 0.55rem;
  border: 0;
  border-bottom: 1px solid var(--line);
  border-radius: 0;
  text-align: left;
}

.match-row:hover:not(:disabled),
.match-row:focus-visible {
  background: var(--soft);
  border-bottom-color: var(--line);
}

.match-thumb {
  width: 3.1rem;
  height: 4.3rem;
  border-radius: 6px;
  overflow: hidden;
  background: var(--soft);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.match-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.match-thumb-empty {
  font-size: var(--mp-text-micro);
  color: var(--muted);
}

.match-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.match-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.45rem;
}

.match-title-line strong {
  font-size: var(--mp-text-title);
  color: var(--ink);
}

.match-sub {
  margin: 0;
  font-size: var(--mp-text-caption, 0.8rem);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.match-apply {
  font-size: var(--mp-text-caption, 0.8rem);
  font-weight: 600;
  color: var(--tone);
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

  .header-pos {
    font-size: var(--mp-text-caption);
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
    font-size: var(--mp-text-body);
  }

  .sheet {
    border-radius: 20px;
    min-height: 0;
  }

  .match-panel {
    padding: 1rem 1rem 1.2rem;
  }

  .more-menu {
    inset-inline-start: auto;
    inset-inline-end: 0;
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
  .sk-candidate,
  .trial-skeleton,
  .book-swap-next-enter-active,
  .book-swap-next-leave-active,
  .book-swap-prev-enter-active,
  .book-swap-prev-leave-active {
    animation: none;
    transition: none;
  }
}
</style>
