<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  shallowRef,
  watch,
} from 'vue'
import { useRouter, type RouteLocationRaw } from 'vue-router'
import { useGlobalSettingsStore } from '@/stores'
import {
  clearShelfCatalogCache,
  hydrateShelfVolumes,
  loadAuthors,
  loadContinueBooks,
  loadExploreRecommendations,
  loadPinnedBooks,
  loadShelfPage,
  peekExploreRecommendations,
  peekShelfPage,
  prefetchShelfPage,
  SHELF_PAGE_SIZE,
} from './catalog'
import { classifyLeftBay, DEFAULT_BAY_CONFIG } from './classification'
import {
  EXPLORE_SORT_OPTIONS,
  loadExploreSort,
  persist,
  positions,
  preferences,
  rememberReader,
  resolveQuality,
  saveExploreSort,
  startAt,
  takeReturn,
  type ExploreSort,
  type FeaturedMode,
  type MotionMode,
  type Quality,
  type ShelfMode,
} from './shelfState'
import type { StoreView } from './modernBookstore/interaction'
import { provideShelfRuntime } from './useShelfRuntime'
import { requestShelfFrame } from './shelfMetrics'
import { useSceneHandoff, type BookOrigin } from './sceneHandoff'
import ShelfIcon, { type ShelfIconName } from './ShelfIcon.vue'
import type {
  ShelfBookData,
  ShelfCollection,
  ShelfFacets,
  ShelfFilter,
  ShelfLayoutMode,
  ShelfSort,
  ShelfSource,
} from './types'

const MangaShelf3D = defineAsyncComponent(() => import('./MangaShelf3D.vue'))
const ModernBookstoreScene = defineAsyncComponent(() => import('./ModernBookstoreScene.vue'))
const BookPreview = defineAsyncComponent(() => import('./BookPreview.vue'))

const props = defineProps<{ initialSource?: ShelfSource; initialMode?: ShelfMode }>()
const emit = defineEmits<{ close: [] }>()
const router = useRouter()
const getRuntime = provideShelfRuntime()
const { still: handoffStill, pending: destination, cancel: cancelHandoff, begin: handoff } = useSceneHandoff(getRuntime)
const globalSettingsStore = useGlobalSettingsStore()
const doujinEnabled = computed(() => globalSettingsStore.get('DOUJIN_GLOBAL_ENABLED') !== false)

const allSources = { local: '本地', '115': '115 云', doujin: '同人志' } as const
const sources = computed<Partial<Record<ShelfSource, string>>>(() =>
  doujinEnabled.value ? allSources : { local: allSources.local, '115': allSources['115'] },
)
const sourceIcons: Record<ShelfSource, ShelfIconName> = { local: 'local', '115': 'cloud', doujin: 'doujin' }
const modes = {
  'modern-bookstore': '现代书店',
  spine: '书脊',
  gallery: '展廊',
  arc: '弧形',
} as const
const modeOrder = Object.keys(modes) as ShelfMode[]
const modeHistory = reactive<ShelfMode[]>([])

const qualityOptions: Array<{ value: Quality; label: string }> = [
  { value: 'auto', label: '自动' },
  { value: 'low', label: '节能' },
  { value: 'standard', label: '标准' },
  { value: 'high', label: '高画质' },
]
const motionOptions: Array<{ value: MotionMode; label: string }> = [
  { value: 'full', label: '完整' },
  { value: 'reduced', label: '简化' },
  { value: 'off', label: '关闭' },
]
const shortcutRows: Array<[string, string]> = [
  ['1 – 4', '切换书店 / 书脊 / 展廊 / 弧形'],
  ['← / →', '上一本 / 下一本（试读时翻页）'],
  ['Enter', '打开当前焦点漫画'],
  ['Space', '快速预览 / 放回书架'],
  ['/', '打开搜索与筛选'],
  ['F', '加入或取消个人精选'],
  ['R', '恢复默认视角'],
  ['H', '隐藏或显示界面控件'],
  ['PageUp / PageDown', '上一页 / 下一页'],
  ['Esc', '逐级返回 / 关闭'],
  ['?', '快捷键说明'],
]

const filterLabels: Record<ShelfFilter, string> = {
  all: '全部',
  unread: '未读',
  reading: '阅读中',
  completed: '已读完',
  favorite: '已收藏',
  has_updates: '有更新',
  has_gaps: '缺卷',
  unscraped: '未刮削',
}

const restoredReturn = takeReturn()
const prefs = reactive(preferences())
if (restoredReturn) {
  prefs.source = restoredReturn.source
  prefs.mode = restoredReturn.mode
}
if (props.initialSource) prefs.source = props.initialSource
if (!doujinEnabled.value && prefs.source === 'doujin') prefs.source = 'local'
if (props.initialMode) prefs.mode = props.initialMode
if (import.meta.env.DEV) requestShelfFrame(prefs.mode, true)

const state = reactive({ ...(positions.get(prefs.source) ?? startAt(prefs.source)) })
if (!state.filter) state.filter = 'all'
if (state.category === undefined) state.category = null
if (!state.collection) state.collection = 'library'
const featuredMode = ref<FeaturedMode>(state.featuredMode ?? prefs.featuredMode ?? 'continue')

const root = ref<HTMLElement>()
const search = ref<HTMLInputElement>()
const query = ref(state.query)
const composing = ref(false)
const notice = ref('')
const noticeAction = shallowRef<{
  label: string
  run: () => void
  secondaryLabel?: string
  secondaryRun?: () => void
} | null>(null)
const panel = ref<'search' | 'settings' | null>(null)
const showBayEditor = ref(false)
const showHelp = ref(false)
const uiHidden = ref(false)
const hoverHint = ref('')

const modern = computed(() => prefs.mode === 'modern-bookstore')
const walking = ref(false)
const storeReady = ref(false)
const storeRegion = ref<StoreView['region']>('overview')
const editorEditing = ref(false)
const editorPreviewing = ref(false)
const storeRef = ref<InstanceType<typeof ModernBookstoreScene>>()
const shelfRef = ref<InstanceType<typeof MangaShelf3D>>()
const preview = ref<InstanceType<typeof BookPreview>>()
const arriveFrom = ref<ShelfLayoutMode>()
const origin = shallowRef<BookOrigin>()
const closing = ref(false)
const initialPreviewAction = ref<'read' | 'volumes' | 'poster' | 'match' | 'trial' | undefined>()

const motionPreference = window.matchMedia?.('(prefers-reduced-motion: reduce)')
const reduced = ref(!!motionPreference?.matches)
const resolvedQuality = computed(() => resolveQuality(prefs.quality))
const instantMotion = computed(
  () => prefs.motion === 'off' || prefs.motion === 'reduced' || (prefs.motion === 'full' && reduced.value),
)
const sceneStill = computed(() => prefs.motion === 'off' || (prefs.motion === 'full' && reduced.value))
function syncMotion() {
  reduced.value = !!motionPreference?.matches
}

const touring = ref(false)
const controlsAwake = ref(true)
let hideTimer: ReturnType<typeof setTimeout> | undefined
const quiet = computed(
  () =>
    uiHidden.value ||
    (prefs.autoHide &&
      !controlsAwake.value &&
      !panel.value &&
      !failed.value &&
      !quickMenu.value &&
      !showHelp.value &&
      !walking.value &&
      !touring.value &&
      storeRegion.value === 'overview' &&
      (modern.value || books.value.length > 0)),
)
function revealControls() {
  uiHidden.value = false
  controlsAwake.value = true
  clearTimeout(hideTimer)
  if (!prefs.autoHide) return
  hideTimer = setTimeout(() => {
    controlsAwake.value = false
  }, 2600)
}
watch(() => prefs.autoHide, revealControls)

function onEdge(event: PointerEvent) {
  if (event.pointerType !== 'mouse' || event.buttons || selected.value || touring.value || editorEditing.value) return
  if (event.clientY < 72 || window.innerHeight - event.clientY < 86) revealControls()
}

const hovered = shallowRef<ShelfBookData | null>(null)
const selected = shallowRef<ShelfBookData | null>(null)
const focusId = ref(state.focusId)
const pinIds = computed(() => new Set(prefs.pins.filter(book => book.source === prefs.source).map(book => book.id)))
const pinned = computed(() => prefs.pins.some(book => book.id === selected.value?.id))

const books = shallowRef<ShelfBookData[]>([])
const facets = shallowRef<ShelfFacets | undefined>()
const continueBooks = shallowRef<ShelfBookData[]>([])
const pinnedBooks = shallowRef<ShelfBookData[]>([])
const exploreSort = ref<ExploreSort>(loadExploreSort())
const exploreBooks = shallowRef<ShelfBookData[]>(peekExploreRecommendations(24, exploreSort.value) ?? [])
const exploreLoading = ref(false)
const authors = shallowRef<Awaited<ReturnType<typeof loadAuthors>>>([])
const total = ref(0)
const pages = computed(() => Math.max(1, Math.ceil(total.value / SHELF_PAGE_SIZE)))
const page = computed(() => state.page)
const loading = ref(false)
const failed = ref(false)
const pendingPage = computed(() => loading.value || failed.value)

// 搜索候选下拉（独立于主书架，输入时只更新候选不立即重建书店）
const candidates = shallowRef<ShelfBookData[]>([])
const candidateLoading = ref(false)
let candidateSeq = 0
let candidateTimer: ReturnType<typeof setTimeout> | undefined
interface PreSearchSnapshot {
  page: number
  query: string
  author: string
  filter: ShelfFilter
  category: number | null
  collection: ShelfCollection
  focusId: string
  modernView?: { id: string; view: StoreView }
}
let preSearch: PreSearchSnapshot | undefined

// 快捷菜单（桌面右键 / 手机长按）
const quickMenu = shallowRef<{ book: ShelfBookData; x: number; y: number } | null>(null)
const quickMenuStyle = computed(() => {
  if (!quickMenu.value) return {}
  const maxW = Math.max(16, window.innerWidth - 236)
  const maxH = Math.max(16, window.innerHeight - 320)
  return {
    left: `${Math.max(12, Math.min(maxW, quickMenu.value.x))}px`,
    top: `${Math.max(12, Math.min(maxH, quickMenu.value.y))}px`,
  }
})

// 按来源动态提供可用筛选和排序
const availableFilters = computed<ShelfFilter[]>(() => {
  if (prefs.source === 'local') {
    return ['all', 'unread', 'reading', 'completed', 'favorite', 'has_updates', 'has_gaps', 'unscraped']
  }
  if (prefs.source === 'doujin') {
    return ['all', 'unread', 'reading', 'completed', 'favorite']
  }
  return ['all', 'unread', 'reading', 'completed', 'unscraped']
})
const availableSorts = computed<Array<{ value: ShelfSort; label: string }>>(() => {
  if (prefs.source === 'local') {
    return [
      { value: 'updated', label: '最近更新' },
      { value: 'created', label: '最近入库' },
      { value: 'last_read', label: '最近阅读' },
      { value: 'title', label: '作品名称' },
      { value: 'favorite_at', label: '收藏时间' },
      { value: 'random', label: '随机排序' },
    ]
  }
  if (prefs.source === 'doujin') {
    return [
      { value: 'updated', label: '最近入库' },
      { value: 'last_read', label: '最近阅读' },
      { value: 'title', label: '作品名称' },
    ]
  }
  return [
    { value: 'updated', label: '最近更新' },
    { value: 'last_read', label: '最近阅读' },
    { value: 'title', label: '作品名称' },
    { value: 'random', label: '随机排序' },
  ]
})

function filterCount(key: ShelfFilter): number | undefined {
  const f = facets.value
  if (!f) return undefined
  if (key === 'unread') return f.unread
  if (key === 'reading') return f.reading
  if (key === 'completed') return f.completed
  if (key === 'favorite') return f.favorite
  if (key === 'has_updates') return f.has_updates
  if (key === 'has_gaps') return f.has_gaps
  if (key === 'unscraped') return f.unscraped
  return undefined
}

const activeFilter = computed<ShelfFilter>(() => state.filter ?? 'all')
const hasActiveFilters = computed(
  () => Boolean(state.query || state.author || activeFilter.value !== 'all' || state.category != null),
)

// 为书目附带真实 bayIndex（遵循用户自定义规则与默认分区）
function withBayIndex(items: ShelfBookData[]): ShelfBookData[] {
  return items.map(book => ({
    ...book,
    bayIndex: classifyLeftBay(book, prefs.bayConfig.rules, prefs.bayConfig.defaultBay),
  }))
}
const shelfBooks = computed(() => withBayIndex(books.value))

// 02 展台独立数据源：继续阅读（自动） / 个人精选（手动），无在读记录时自动展示个人精选
const resolvedFeaturedMode = computed<FeaturedMode>(() => {
  if (featuredMode.value === 'pins') return 'pins'
  if (continueBooks.value.length > 0) return 'continue'
  return 'pins'
})
const featuredBooks = computed<ShelfBookData[]>(() => {
  const list = resolvedFeaturedMode.value === 'continue' ? continueBooks.value : pinnedBooks.value
  return list.slice(0, 6)
})
const featuredTitle = computed(() => {
  if (resolvedFeaturedMode.value === 'continue') return '继续阅读'
  return pinnedBooks.value.length > 0 ? '个人精选' : '精选馆藏'
})

// 内容集合与展示模式解耦
const activeCollection = ref<ShelfCollection>(state.collection ?? 'library')
const collectionLabel = computed(() => {
  switch (activeCollection.value) {
    case 'explore':
      return '漫画推荐'
    case 'continue':
      return '继续阅读'
    case 'pins':
      return '个人精选'
    case 'category':
      return state.category != null ? prefs.bayConfig.labels[state.category] : '分类作品'
    case 'unscraped':
      return '待刮削'
    case 'search':
      return '搜索结果'
    default:
      return allSources[prefs.source]
  }
})
const displayBooks = computed<ShelfBookData[]>(() => {
  if (activeCollection.value === 'explore') return exploreBooks.value
  if (activeCollection.value === 'continue') return continueBooks.value
  if (activeCollection.value === 'pins') return pinnedBooks.value
  return shelfBooks.value
})

// 预览上下本严格跟随打开时所属的集合
const previewCollection = shallowRef<{ label: string; books: ShelfBookData[] } | null>(null)
const previewList = computed(() => previewCollection.value?.books ?? displayBooks.value)
const previewLabel = computed(() => previewCollection.value?.label ?? collectionLabel.value)
const previewPosition = computed(() => {
  if (!selected.value) return undefined
  const idx = previewList.value.findIndex(item => item.id === selected.value?.id)
  return idx >= 0 ? idx + 1 : undefined
})
const previewMatchedBayLabel = computed(() => {
  const book = selected.value
  if (!book || book.scraped === false) return undefined
  const bay = book.bayIndex ?? classifyLeftBay(book, prefs.bayConfig.rules, prefs.bayConfig.defaultBay)
  return prefs.bayConfig.labels[bay]
})

const focused = computed(() => {
  const pool = modern.value
    ? [...displayBooks.value, ...exploreBooks.value, ...featuredBooks.value, ...shelfBooks.value]
    : displayBooks.value
  return pool.find(book => book.id === state.focusId)
})
const caption = computed(() => (prefs.mode === 'spine' && hovered.value ? null : (hovered.value ?? focused.value)))
const visibleMode = computed(() => {
  const mode = prefs.mode
  return mode === 'gallery' || mode === 'spine' || mode === 'arc' ? mode : null
})

const activeCategoryIndex = computed(() => (state.category != null ? state.category : null))
const activeCategoryCount = computed(() => {
  if (activeCategoryIndex.value == null) return undefined
  return facets.value?.bays[activeCategoryIndex.value] ?? (activeCollection.value === 'category' ? total.value : undefined)
})

function setNotice(
  text: string,
  action?: { label: string; run: () => void; secondaryLabel?: string; secondaryRun?: () => void },
  autoMs = 0,
) {
  clearTimeout(noticeTimer)
  notice.value = text
  noticeAction.value = action ?? null
  if (autoMs > 0) {
    noticeTimer = setTimeout(() => {
      if (notice.value === text) {
        notice.value = ''
        noticeAction.value = null
      }
    }, autoMs)
  }
}

let sequence = 0
let continueSeq = 0
let pinsSeq = 0
let hydrateSeq = 0
let exploreSeq = 0
let timer: ReturnType<typeof setInterval> | undefined
let searchTimer: ReturnType<typeof setTimeout> | undefined
let noticeTimer: ReturnType<typeof setTimeout> | undefined
let oldOverflow = ''
let previousFocus: HTMLElement | null = null

function captureView(id = state.focusId) {
  const view = storeRef.value?.snapshot?.()
  if (view) state.modernView = { id, view }
}
function remember() {
  captureView()
  state.collection = activeCollection.value
  state.featuredMode = featuredMode.value
  positions.set(prefs.source, { ...state })
}
function save() {
  if (!persist(prefs, !!props.initialSource)) setNotice('当前浏览器无法保存偏好，本次会话仍可使用。')
}
watch(prefs, save, { deep: true })
watch([panel, touring, () => prefs.mode, books], revealControls)

function resetFocus() {
  cancelHandoff()
  closing.value = false
  arriveFrom.value = undefined
  hovered.value = null
  hoverHint.value = ''
  selected.value = null
  previewCollection.value = null
  initialPreviewAction.value = undefined
  quickMenu.value = null
  focusId.value = ''
}
function center(book: ShelfBookData) {
  if (!selected.value) state.focusId = book.id
}
function focus(book: ShelfBookData) {
  focusId.value = book.id
  state.focusId = book.id
}

function pageInput(pageNum = state.page) {
  const useCategory = activeCollection.value === 'category' && state.category != null
  const useUnscraped = activeCollection.value === 'unscraped'
  return {
    source: prefs.source,
    page: pageNum,
    query: state.query,
    author: state.author,
    sort: state.sort,
    filter: useUnscraped ? ('unscraped' as ShelfFilter) : state.filter,
    category: useCategory ? state.category : null,
    rules: prefs.bayConfig.rules,
    defaultBay: prefs.bayConfig.defaultBay,
    withFacets: prefs.source !== 'doujin',
  }
}

function schedulePrefetch() {
  if (typeof prefetchShelfPage !== 'function' || pages.value <= 1) return
  if (state.page < pages.value) prefetchShelfPage(pageInput(state.page + 1))
  if (state.page > 1) prefetchShelfPage(pageInput(state.page - 1))
}

function runHydrateVolumes(targetBooks: ShelfBookData[], token: number) {
  if (typeof hydrateShelfVolumes !== 'function' || !targetBooks.length) return
  void hydrateShelfVolumes(targetBooks)
    .then(hydrated => {
      if (token !== hydrateSeq || !hydrated.length) return
      const byId = new Map(hydrated.map(b => [b.id, b]))
      books.value = books.value.map(b => byId.get(b.id) ?? b)
    })
    .catch(() => {
      /* 卷册增强失败不影响基础书架浏览 */
    })
}

async function load() {
  const token = ++sequence
  failed.value = false
  const input = pageInput()
  const cached = peekShelfPage(input)
  if (cached) {
    total.value = cached.total
    facets.value = cached.facets
    if (state.page > pages.value) {
      state.page = pages.value
      return
    }
    books.value = cached.books
    const found = books.value.find(book => book.id === state.focusId)
    if (found) focus(found)
    else if (state.query && books.value[0]) focus(books.value[0])
    else if (books.value.every(b => b.id !== state.focusId)) {
      state.focusId = ''
      if (state.modernView?.id) state.modernView = undefined
    }
    loading.value = false
    schedulePrefetch()
    runHydrateVolumes(cached.books, ++hydrateSeq)
    return
  }
  loading.value = true
  try {
    const result = await loadShelfPage(input)
    if (token !== sequence) return
    total.value = result.total
    facets.value = result.facets
    if (state.page > pages.value) {
      state.page = pages.value
      return
    }
    books.value = result.books
    const found = books.value.find(book => book.id === state.focusId)
    if (found) focus(found)
    else if (state.query && books.value[0]) focus(books.value[0])
    else if (books.value.every(b => b.id !== state.focusId)) {
      state.focusId = ''
      if (state.modernView?.id) state.modernView = undefined
    }
    schedulePrefetch()
    runHydrateVolumes(result.books, ++hydrateSeq)
  } catch {
    if (token === sequence) failed.value = true
  } finally {
    if (token === sequence) loading.value = false
  }
}

function fetchContinue() {
  if (typeof loadContinueBooks !== 'function') return
  const token = ++continueSeq
  void loadContinueBooks(prefs.source)
    .then(items => {
      if (token === continueSeq) continueBooks.value = items
    })
    .catch(() => {
      if (token === continueSeq) continueBooks.value = []
    })
}

function fetchPins() {
  if (typeof loadPinnedBooks !== 'function') return
  const scoped = prefs.pins.filter(book => book.source === prefs.source)
  if (!scoped.length) {
    pinnedBooks.value = []
    return
  }
  const token = ++pinsSeq
  void loadPinnedBooks(prefs.source, scoped)
    .then(items => {
      if (token === pinsSeq) pinnedBooks.value = items.length ? items : scoped
    })
    .catch(() => {
      if (token === pinsSeq) pinnedBooks.value = scoped
    })
}
watch(() => prefs.pins, fetchPins, { deep: true })

function fetchExplore(sort = exploreSort.value, announce = false, previousSort?: ExploreSort) {
  const token = ++exploreSeq
  if (!announce) {
    const cached = peekExploreRecommendations(24, sort)
    if (cached?.length) {
      exploreBooks.value = cached
      return
    }
  }
  exploreLoading.value = true
  const label = EXPLORE_SORT_OPTIONS.find(opt => opt.value === sort)?.label ?? ''
  if (announce && label) setNotice(`正在切换至「${label}」…`)
  void loadExploreRecommendations(24, sort)
    .then(items => {
      if (token !== exploreSeq) return
      exploreBooks.value = items
      if (announce) setNotice('')
    })
    .catch(() => {
      if (token !== exploreSeq) return
      if (previousSort) {
        exploreSort.value = previousSort
        saveExploreSort(previousSort)
      }
      setNotice('推荐列表切换失败，已保留原有内容。', {
        label: '重试',
        run: () => switchExploreSort(sort, true),
      })
    })
    .finally(() => {
      if (token === exploreSeq) exploreLoading.value = false
    })
}

function switchExploreSort(sort: ExploreSort, force = false) {
  if (!force && sort === exploreSort.value && sort !== 'random') return
  const previous = exploreSort.value
  exploreSort.value = sort
  saveExploreSort(sort)
  fetchExplore(sort, true, previous)
}

function requestAuthors() {
  if (typeof loadAuthors !== 'function') return
  if (doujinEnabled.value && prefs.source === 'doujin' && !authors.value.length)
    void loadAuthors()
      .then(data => {
        authors.value = data
      })
      .catch(() => {
        setNotice('作者列表暂不可用，仍可按书名搜索。')
      })
}

watch(
  [() => prefs.source, () => state.page, () => state.query, () => state.author, () => state.sort, () => state.filter, () => state.category],
  ([source], [previous]) => {
    if (source === previous) state.modernView = undefined
    resetFocus()
    void load()
    requestAuthors()
  },
)
watch(
  () => prefs.bayConfig,
  () => {
    clearShelfCatalogCache?.()
    if (activeCollection.value === 'category' || prefs.source !== 'doujin') void load()
  },
  { deep: true },
)

function switchSource(source: ShelfSource) {
  if (source === 'doujin' && !doujinEnabled.value) return
  if (prefs.source === source) return
  clearTimeout(searchTimer)
  clearTimeout(candidateTimer)
  remember()
  modeHistory.length = 0
  books.value = []
  facets.value = undefined
  continueBooks.value = []
  pinnedBooks.value = []
  candidates.value = []
  preSearch = undefined
  stopTour()
  walking.value = false
  storeRegion.value = 'overview'
  prefs.source = source
  state.modernView = undefined
  Object.assign(state, positions.get(source) ?? startAt(source))
  if (!state.filter) state.filter = 'all'
  if (state.category === undefined) state.category = null
  activeCollection.value = state.collection ?? 'library'
  featuredMode.value = state.featuredMode ?? prefs.featuredMode ?? 'continue'
  query.value = state.query
  total.value = 0
  panel.value = null
  setNotice('')
  fetchContinue()
  fetchPins()
}
watch(doujinEnabled, enabled => {
  if (!enabled && prefs.source === 'doujin') switchSource('local')
})
const sourceChoice = computed({ get: () => prefs.source, set: switchSource })

function setMode(mode: ShelfMode, book?: ShelfBookData, back = false, targetCollection?: ShelfCollection) {
  cancelHandoff()
  if (mode === prefs.mode && !targetCollection) {
    if (import.meta.env.DEV) requestShelfFrame()
    return
  }
  if (import.meta.env.DEV) requestShelfFrame(mode)
  const previous = prefs.mode
  const crossing = modern.value !== (mode === 'modern-bookstore')
  const anchor = book?.id ?? shelfRef.value?.currentBook?.()?.id ?? state.focusId
  const view = storeRef.value?.snapshot?.()
  if (panel.value === 'search') applySearch()
  prepareSceneSwitch()
  walking.value = false
  hovered.value = null
  hoverHint.value = ''
  quickMenu.value = null
  function commit(id: string) {
    if (crossing) getRuntime()?.covers.bridge()
    if (back) modeHistory.pop()
    else if (mode !== previous) {
      modeHistory.push(previous)
      if (modeHistory.length > 32) modeHistory.shift()
    }
    if (targetCollection) {
      activeCollection.value = targetCollection
      state.collection = targetCollection
    } else if (mode === 'modern-bookstore' && (activeCollection.value === 'explore' || activeCollection.value === 'continue' || activeCollection.value === 'pins')) {
      activeCollection.value = 'library'
      state.collection = 'library'
    }
    if (view && previous === 'modern-bookstore') state.modernView = { id, view }
    state.focusId = focusId.value = id
    arriveFrom.value =
      mode === 'modern-bookstore' && previous !== 'modern-bookstore' && !instantMotion.value ? previous : undefined
    prefs.mode = mode
    if (mode !== 'modern-bookstore') storeRegion.value = 'overview'
  }
  if (!crossing || instantMotion.value || (pendingPage.value && !modern.value)) return commit(anchor)
  if (mode === 'modern-bookstore') void import('./ModernBookstoreScene.vue').catch(() => {})
  else void import('./MangaShelf3D.vue').catch(() => {})
  handoff(mode, anchor, storeRef.value?.approach, commit)
}

function previousMode() {
  if (destination.value) {
    if (import.meta.env.DEV) requestShelfFrame()
    return cancelHandoff()
  }
  const mode = modeHistory.at(-1)
  if (mode) setMode(mode, undefined, true)
}
function prepareSceneSwitch() {
  stopTour()
  panel.value = null
  quickMenu.value = null
}
function toggleWalking() {
  prepareSceneSwitch()
  walking.value = !walking.value
}
function openEditorFromBar() {
  prepareSceneSwitch()
  const place = storeRegion.value === 'standee' ? 'standee' : 'wall'
  storeRef.value?.openEditor?.(place)
}
function toggleFeaturedMode() {
  const next: FeaturedMode = resolvedFeaturedMode.value === 'continue' ? 'pins' : 'continue'
  featuredMode.value = next
  prefs.featuredMode = next
  state.featuredMode = next
  setNotice(next === 'continue' ? '02 展台已切换为「继续阅读」' : '02 展台已切换为「个人精选」', undefined, 2200)
}
function selectCategory(index: number) {
  if (index < 0 || index > 3) return
  state.category = index
  activeCollection.value = 'category'
  state.collection = 'category'
  state.page = 1
  if (modern.value) storeRef.value?.goCategory?.(index)
  setNotice(`已定位至「${prefs.bayConfig.labels[index]}」`, undefined, 1800)
}
function stepCategory(dir: -1 | 1) {
  const current = state.category ?? 0
  const next = (current + dir + 4) % 4
  selectCategory(next)
}
function clearCategory() {
  state.category = null
  if (activeCollection.value === 'category') {
    activeCollection.value = 'library'
    state.collection = 'library'
  }
  state.page = 1
}
function openShelfFromRegion() {
  const region = storeRegion.value
  if (region === 'island') {
    setMode('gallery', exploreBooks.value[0], false, 'explore')
  } else if (region === 'featured') {
    const col: ShelfCollection = resolvedFeaturedMode.value === 'continue' ? 'continue' : 'pins'
    setMode('arc', featuredBooks.value[0], false, col)
  } else if (region === 'rightShelf') {
    state.filter = 'unscraped'
    state.category = null
    activeCollection.value = 'unscraped'
    state.collection = 'unscraped'
    state.page = 1
    setMode('spine', books.value[0], false, 'unscraped')
  } else if (region === 'leftShelf') {
    const col: ShelfCollection = state.category != null ? 'category' : 'library'
    setMode('spine', books.value[0], false, col)
  }
}
function returnToOverview() {
  if (walking.value) {
    walking.value = false
    return
  }
  if (storeRef.value?.back?.()) return
  storeRef.value?.go?.('overview')
}

function go(target: number) {
  const next = Math.min(pages.value, Math.max(1, target))
  if (next === page.value) return
  resetFocus()
  state.focusId = ''
  state.page = next
}

function snapshotPreSearch() {
  if (preSearch) return
  preSearch = {
    page: state.page,
    query: state.query,
    author: state.author,
    filter: activeFilter.value,
    category: state.category ?? null,
    collection: activeCollection.value,
    focusId: state.focusId,
    modernView: state.modernView,
  }
}

function runCandidateSearch() {
  const term = query.value.trim()
  if (!term) {
    candidates.value = []
    candidateLoading.value = false
    return
  }
  const token = ++candidateSeq
  candidateLoading.value = true
  void loadShelfPage({
    source: prefs.source,
    page: 1,
    query: term,
    author: state.author,
    sort: state.sort,
    filter: state.filter,
    category: null,
  })
    .then(result => {
      if (token === candidateSeq) candidates.value = result.books.slice(0, 6)
    })
    .catch(() => {
      if (token === candidateSeq) candidates.value = []
    })
    .finally(() => {
      if (token === candidateSeq) candidateLoading.value = false
    })
}

function applySearch() {
  clearTimeout(searchTimer)
  clearTimeout(candidateTimer)
  const term = query.value.trim()
  if (state.query === term) return
  if (term) {
    snapshotPreSearch()
    activeCollection.value = 'search'
    state.collection = 'search'
    state.category = null
  } else if (activeCollection.value === 'search') {
    activeCollection.value = 'library'
    state.collection = 'library'
  }
  state.query = term
  state.focusId = ''
  state.page = 1
}
function scheduleSearch() {
  if (composing.value) return
  clearTimeout(candidateTimer)
  candidateTimer = setTimeout(runCandidateSearch, 300)
}
function onCompositionEnd() {
  composing.value = false
  scheduleSearch()
}
function pickCandidate(book: ShelfBookData) {
  clearTimeout(candidateTimer)
  candidates.value = []
  panel.value = null
  focus(book)
  if (books.value.some(item => item.id === book.id)) {
    if (modern.value) storeRef.value?.focus?.(book.id)
    else shelfRef.value?.focus?.(book.id)
    setNotice(`已定位至「${book.title}」`, undefined, 2000)
    return
  }
  snapshotPreSearch()
  query.value = book.title
  state.query = book.title
  activeCollection.value = 'search'
  state.collection = 'search'
  state.focusId = book.id
  state.page = 1
}
function commitSearchAll() {
  clearTimeout(candidateTimer)
  candidates.value = []
  applySearch()
  panel.value = null
}
function setFilter(next: ShelfFilter) {
  if (activeFilter.value === next) return
  state.filter = next
  state.category = null
  activeCollection.value =
    next === 'unscraped' ? 'unscraped' : state.query ? 'search' : 'library'
  state.collection = activeCollection.value
  state.page = 1
}
function clearFilters() {
  clearTimeout(searchTimer)
  clearTimeout(candidateTimer)
  candidates.value = []
  query.value = ''
  if (preSearch) {
    const snap = preSearch
    preSearch = undefined
    state.page = snap.page
    state.query = snap.query
    state.author = snap.author
    state.filter = snap.filter
    state.category = snap.category
    activeCollection.value = snap.collection
    state.collection = snap.collection
    state.focusId = snap.focusId
    state.modernView = snap.modernView
    return
  }
  const base = startAt(prefs.source)
  Object.assign(state, base, { filter: 'all', category: null, collection: 'library' })
  activeCollection.value = 'library'
}
function resetQuery() {
  query.value = ''
  if (preSearch) {
    clearFilters()
    return
  }
  applySearch()
}

function togglePanel(value: 'search' | 'settings') {
  cancelHandoff()
  quickMenu.value = null
  if (panel.value === value) {
    panel.value = null
    return
  }
  panel.value = value
  if (value === 'search') {
    void nextTick(() => {
      search.value?.focus()
      if (query.value.trim()) runCandidateSearch()
    })
  }
}

function bookOrigin(id: string) {
  return (modern.value ? storeRef.value : shelfRef.value)?.bookOrigin?.(id)
}
function collectionForBook(book: ShelfBookData): { label: string; books: ShelfBookData[] } {
  if (book.exploreComicId) return { label: '漫画推荐', books: exploreBooks.value }
  if (modern.value && featuredBooks.value.some(item => item.id === book.id)) {
    return { label: featuredTitle.value, books: featuredBooks.value }
  }
  return { label: collectionLabel.value, books: displayBooks.value }
}
function select(
  book: ShelfBookData,
  action?: 'read' | 'volumes' | 'poster' | 'match' | 'trial',
  customCollection?: { label: string; books: ShelfBookData[] },
) {
  if (closing.value) return
  cancelHandoff()
  stopTour()
  panel.value = null
  quickMenu.value = null
  hovered.value = null
  hoverHint.value = ''
  initialPreviewAction.value = action
  previewCollection.value = customCollection ?? collectionForBook(book)
  origin.value = instantMotion.value || prefs.instant ? undefined : bookOrigin(book.id)
  focus(book)
  selected.value = book
}
function putBack() {
  const held = selected.value
  if (!held || closing.value) return
  if (preview.value?.back?.()) return
  const finish = () => {
    if (held !== selected.value) return
    selected.value = null
    previewCollection.value = null
    initialPreviewAction.value = undefined
    closing.value = false
    origin.value = undefined
    void nextTick(() => root.value?.focus({ preventScroll: true }))
  }
  const target = bookOrigin(held.id) ?? origin.value
  if (!instantMotion.value && target && preview.value?.putBack?.(target, finish)) closing.value = true
  else finish()
}
function step(dir: -1 | 1) {
  const list = previewList.value
  if (!list.length) return
  const index = list.findIndex(b => b.id === (selected.value?.id ?? focusId.value))
  const book = list[(index + dir + list.length) % list.length]
  if (book) select(book, undefined, previewCollection.value ?? undefined)
}
function searchAuthor(author: string) {
  const term = author.trim()
  if (!term) return
  snapshotPreSearch()
  if (prefs.source === 'doujin') {
    state.author = term
    state.focusId = ''
    state.page = 1
  } else {
    clearTimeout(searchTimer)
    query.value = term
    state.query = term
    state.focusId = ''
    state.page = 1
  }
  activeCollection.value = 'search'
  state.collection = 'search'
  setNotice(`已按作者筛选：${term}`, undefined, 2400)
  if (selected.value) {
    selected.value = null
    previewCollection.value = null
    origin.value = undefined
  }
}

function togglePin(book = selected.value) {
  if (!book || book.exploreComicId) return
  const exists = prefs.pins.some(b => b.id === book.id)
  if (exists) {
    prefs.pins = prefs.pins.filter(b => b.id !== book.id)
    setNotice('已移出个人精选', undefined, 2200)
  } else {
    prefs.pins.push(book)
    setNotice(
      '已加入个人精选',
      {
        label: '查看精选',
        run: () => {
          featuredMode.value = 'pins'
          prefs.featuredMode = 'pins'
          if (selected.value) {
            selected.value = null
            previewCollection.value = null
          }
          if (!modern.value) setMode('modern-bookstore')
          void nextTick(() => storeRef.value?.go?.('featured'))
        },
        secondaryLabel: '撤销',
        secondaryRun: () => {
          prefs.pins = prefs.pins.filter(b => b.id !== book.id)
          setNotice('已撤销置顶', undefined, 1600)
        },
      },
      5500,
    )
  }
  state.modernView = undefined
}

function onMetadataChanged(updated: ShelfBookData) {
  clearShelfCatalogCache?.()
  const bay = updated.bayIndex ?? classifyLeftBay(updated, prefs.bayConfig.rules, prefs.bayConfig.defaultBay)
  const enriched = { ...updated, bayIndex: bay }
  books.value = books.value.map(item => (item.id === updated.id ? enriched : item))
  if (selected.value?.id === updated.id) selected.value = enriched
  const label = prefs.bayConfig.labels[bay]
  setNotice(`已完成匹配，已归入「${label}」`, {
    label: '查看位置',
    run: () => {
      if (selected.value) {
        selected.value = null
        previewCollection.value = null
      }
      selectCategory(bay)
    },
  })
}
function onLocateCategory(bayIndex: number) {
  if (selected.value) {
    selected.value = null
    previewCollection.value = null
  }
  selectCategory(bayIndex)
}

function openQuickMenu(book: ShelfBookData, coords: { x: number; y: number }) {
  if (editorEditing.value || selected.value) return
  revealControls()
  quickMenu.value = { book, x: coords.x, y: coords.y }
}
function searchExternal(book: ShelfBookData) {
  const kw = book.title
  quickMenu.value = null
  void navigate({ path: '/resource', query: { keyword: kw } })
}
function runQuickRead(book: ShelfBookData) {
  quickMenu.value = null
  if (book.exploreComicId && !book.localMatch) {
    void navigate({ path: '/resource', query: { keyword: book.title } })
    return
  }
  if (book.nextVolumeId) {
    const query: Record<string, string> = { id: String(book.nextVolumeId) }
    if (book.source === '115' && book.nextVolumeCid) {
      query.source = '115'
      query.cid = book.nextVolumeCid
    } else if (book.source === 'doujin') {
      query.source = 'doujin'
    }
    void navigate({ path: '/manga/reader', query })
    return
  }
  select(book, 'read')
}

function resetView() {
  if (modern.value) {
    walking.value = false
    storeRef.value?.go?.('overview')
  } else {
    shelfRef.value?.resetView?.()
  }
  setNotice('已恢复默认视角', undefined, 1600)
}

function stopTour() {
  clearInterval(timer)
  touring.value = false
}
function tour() {
  cancelHandoff()
  walking.value = false
  panel.value = null
  touring.value = true
  function advance() {
    if (document.hidden || loading.value) return
    const list = displayBooks.value
    if (!list.length) return
    const index = list.findIndex(b => b.id === focusId.value)
    if (index === list.length - 1 && pages.value > 1 && activeCollection.value === 'library') {
      go((page.value % pages.value) + 1)
      return
    }
    const target = list[(index + 1) % list.length]
    if (target) focus(target)
  }
  advance()
  timer = setInterval(advance, 5000)
}

async function navigate(to: RouteLocationRaw) {
  const reader = typeof to !== 'string' && 'path' in to && to.path === '/manga/reader'
  const release = reader ? rememberReader(router, prefs.source, prefs.mode) : undefined
  remember()
  try {
    if (await router.push(to)) {
      release?.()
      return
    }
    emit('close')
  } catch {
    release?.()
    setNotice('无法打开，请稍后重试。')
    selected.value = null
  }
}

function onKey(e: KeyboardEvent) {
  if (e.isComposing || e.defaultPrevented) return
  if (e.key === 'Escape') {
    if (editorEditing.value) {
      if (storeRef.value?.back?.()) {
        e.preventDefault()
        e.stopImmediatePropagation()
      }
      return
    }
    if (root.value?.querySelector('dialog[open]')) return
    e.preventDefault()
    e.stopImmediatePropagation()
    if (e.repeat) return
    if (showHelp.value) showHelp.value = false
    else if (quickMenu.value) quickMenu.value = null
    else if (touring.value) stopTour()
    else if (selected.value) putBack()
    else if (destination.value) cancelHandoff()
    else if (panel.value) togglePanel(panel.value)
    else if (modern.value && storeRef.value?.back?.()) return
    else if (modeHistory.length) previousMode()
    else emit('close')
    return
  }
  if (editorEditing.value || root.value?.querySelector('dialog[open]')) return
  if (e.key === 'Tab') {
    revealControls()
    const scope = selected.value ? root.value?.querySelector('.preview-host') : root.value
    const controls = Array.from(
      scope?.querySelectorAll<HTMLElement>(
        'button:not(:disabled),input:not(:disabled),select,a[href],[tabindex="0"]',
      ) ?? [],
    ).filter(el => el.getClientRects().length)
    if (
      controls.length &&
      (!scope?.contains(document.activeElement) ||
        document.activeElement === controls[e.shiftKey ? 0 : controls.length - 1])
    ) {
      e.preventDefault()
      controls[e.shiftKey ? controls.length - 1 : 0].focus()
    }
    return
  }
  if (
    e.ctrlKey ||
    e.altKey ||
    e.metaKey ||
    (e.target instanceof HTMLElement &&
      (e.target.isContentEditable || e.target.closest('input,select,textarea,[role="textbox"],[role="slider"]')))
  )
    return

  if (e.key === '?') {
    e.preventDefault()
    showHelp.value = !showHelp.value
    return
  }
  if (e.shiftKey) return
  if (selected.value) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      const dir = e.key === 'ArrowLeft' ? -1 : 1
      if (preview.value?.turnTrial?.(dir)) {
        e.preventDefault()
        return
      }
      e.preventDefault()
      step(dir)
    } else if (e.key.toLowerCase() === 'f') {
      e.preventDefault()
      togglePin(selected.value)
    } else if (e.key === ' ') {
      e.preventDefault()
      putBack()
    }
    return
  }
  if (!panel.value && /^[1-4]$/.test(e.key)) {
    e.preventDefault()
    if (!e.repeat) setMode(modeOrder[Number(e.key) - 1])
    return
  }
  if (e.key === '/') {
    e.preventDefault()
    stopTour()
    togglePanel('search')
  } else if (e.key === 'PageDown' || e.key === 'PageUp') {
    e.preventDefault()
    go(page.value + (e.key === 'PageDown' ? 1 : -1))
  } else if (!panel.value && e.key === 'Enter' && focused.value) {
    e.preventDefault()
    select(focused.value)
  } else if (!panel.value && e.key === ' ' && focused.value) {
    e.preventDefault()
    select(focused.value)
  } else if (!panel.value && e.key.toLowerCase() === 'f' && focused.value) {
    e.preventDefault()
    togglePin(focused.value)
  } else if (!panel.value && e.key.toLowerCase() === 'r') {
    e.preventDefault()
    resetView()
  } else if (!panel.value && e.key.toLowerCase() === 'h') {
    e.preventDefault()
    uiHidden.value = !uiHidden.value
    if (!uiHidden.value) revealControls()
  }
}

function resetBayConfig() {
  prefs.bayConfig = {
    labels: [...DEFAULT_BAY_CONFIG.labels],
    rules: [...DEFAULT_BAY_CONFIG.rules],
    defaultBay: DEFAULT_BAY_CONFIG.defaultBay,
  }
}

onMounted(() => {
  motionPreference?.addEventListener?.('change', syncMotion)
  if (restoredReturn) clearShelfCatalogCache?.()
  revealControls()
  previousFocus = document.activeElement as HTMLElement
  oldOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  root.value?.focus()
  window.addEventListener('keydown', onKey, true)
  void load()
  requestAuthors()
  fetchExplore()
  fetchContinue()
  fetchPins()
})
onBeforeUnmount(() => {
  if (import.meta.env.DEV) requestShelfFrame()
  motionPreference?.removeEventListener?.('change', syncMotion)
  clearTimeout(hideTimer)
  clearTimeout(noticeTimer)
  clearTimeout(searchTimer)
  clearTimeout(candidateTimer)
  sequence++
  continueSeq++
  pinsSeq++
  hydrateSeq++
  candidateSeq++
  stopTour()
  remember()
  window.removeEventListener('keydown', onKey, true)
  document.body.style.overflow = oldOverflow
  previousFocus?.focus({ preventScroll: true })
})
</script>

<template>
  <Teleport to="body">
    <div
      ref="root"
      class="global-shelf-overlay"
      :class="{
        light: false,
        touring,
        'modern-scene': modern,
        'editor-preview': editorPreviewing,
      }"
      role="dialog"
      aria-modal="true"
      aria-label="全屏 3D 书架"
      tabindex="-1"
      @pointerdown="quickMenu = null"
    >
      <div class="shelf-shell" :class="{ quiet }" :inert="!!selected" @pointermove="onEdge" @focusin="revealControls">
        <!-- 沉浸式全屏舞台：现代书店空馆藏与翻页时均保留建筑、海报、立牌与推荐展台 -->
        <div class="stage">
          <ModernBookstoreScene
            v-if="modern"
            ref="storeRef"
            v-model:walking="walking"
            :paused="editorEditing && !editorPreviewing"
            :held-id="selected?.id"
            :arrive-from="arriveFrom"
            :finish="prefs.finish"
            :books="shelfBooks"
            :pin-ids="pinIds"
            :explore-books="exploreBooks"
            :explore-sort="exploreSort"
            :explore-loading="exploreLoading"
            :featured-books="featuredBooks"
            :featured-title="featuredTitle"
            :category-labels="prefs.bayConfig.labels"
            :category-rules="prefs.bayConfig.rules"
            :default-bay="prefs.bayConfig.defaultBay"
            :mood="prefs.mood"
            :quality="resolvedQuality"
            :still="sceneStill"
            :sensitivity="prefs.sensitivity"
            :focus-id="focusId"
            :initial-view="state.modernView?.id === focusId ? state.modernView.view : undefined"
            :touring="touring"
            @available="storeReady = $event"
            @region-change="storeRegion = $event"
            @hint="hoverHint = $event"
            @quick="openQuickMenu"
            @category="selectCategory"
            @toggle-featured="toggleFeaturedMode"
            @editing="editorEditing = $event"
            @preview="editorPreviewing = $event"
            @remember-view="state.modernView = $event"
            @open-spine="setMode('spine', $event, false, state.category != null ? 'category' : 'library')"
            @open-layout="setMode"
            @open-explore="navigate('/explore')"
            @change-explore-sort="switchExploreSort"
            @open-wall="prepareSceneSwitch"
            @hover-change="hovered = $event"
            @select="select($event)"
          />
          <MangaShelf3D
            v-else-if="displayBooks.length && visibleMode"
            v-show="!failed"
            ref="shelfRef"
            :held-id="selected?.id"
            :layout-mode="visibleMode"
            :stage-mood="prefs.mood"
            :finish="prefs.finish"
            :quality="resolvedQuality"
            :still="sceneStill"
            :sensitivity="prefs.sensitivity"
            :focus-id="focusId"
            :books="displayBooks"
            :paused="!!panel || !!quickMenu || showHelp"
            @hover-change="hovered = $event"
            @center-change="center"
            @quick="openQuickMenu"
            @select="select($event)"
          />

          <!-- 非阻塞空状态 / 失败提示：翻页加载中保留原场景，现代书店无馆藏仍保留建筑与推荐展台 -->
          <div v-if="failed || (!loading && !displayBooks.length)" class="empty" :class="{ 'non-blocking': modern }" role="status">
            <div class="empty-card">
              <strong class="empty-title">{{
                failed
                  ? '书架加载失败'
                  : state.query || state.author || activeFilter !== 'all' || state.category != null
                    ? '没有匹配的作品'
                    : total
                      ? '本页暂无可阅读文件'
                      : '书架暂无漫画'
              }}</strong>
              <div class="empty-actions">
                <button v-if="failed" class="primary-btn" @click="load">重试</button>
                <template v-else>
                  <button v-if="hasActiveFilters" class="primary-btn" @click="clearFilters">清空筛选</button>
                  <button
                    class="ghost-btn compact"
                    @click="
                      navigate(
                        prefs.source === 'doujin' ? '/manga/doujin' : prefs.source === '115' ? '/manga/115' : '/manga',
                      )
                    "
                  >
                    打开普通书架
                  </button>
                </template>
              </div>
            </div>
          </div>
          <canvas ref="handoffStill" class="handoff-still" width="0" height="0" hidden aria-hidden="true" />
        </div>

        <div class="stage-vignette" aria-hidden="true" />

        <!-- 顶部工具栏：[ ← | 来源 ▾ | 数量 ]   [ 搜索 | 逛店 | 布置 | 设置 ] -->
        <div v-show="!touring && !editorEditing" class="chrome-top">
          <header class="floating-row">
            <div class="pill-group">
              <button class="icon-btn" aria-label="退出书架" @click="emit('close')">
                <ShelfIcon name="back" :size="18" />
              </button>
              <span class="divider" aria-hidden="true" />
              <label class="choice">
                <ShelfIcon :name="sourceIcons[prefs.source]" :size="15" />
                <select v-model="sourceChoice" aria-label="书架来源">
                  <option v-for="(label, key) in sources" :key="key" :value="key">{{ label }}</option>
                </select>
              </label>
              <span class="meta-count num">{{ total }} {{ prefs.source === 'doujin' ? '本' : '部' }}</span>
            </div>

            <div class="pill-group">
              <button
                class="ghost-btn"
                title="搜索书架 (/)"
                aria-label="搜索与筛选"
                :aria-expanded="panel === 'search'"
                :aria-pressed="panel === 'search' || hasActiveFilters"
                @click="togglePanel('search')"
              >
                <ShelfIcon name="search" :size="15" />
                <span class="btn-label">搜索</span>
              </button>
              <button
                v-if="modern && storeReady"
                class="ghost-btn"
                :aria-pressed="walking"
                :aria-label="walking ? '退出逛店，返回全景' : '第一人称逛店'"
                :title="walking ? '退出逛店，返回进入前视角' : '第一人称逛店'"
                @click="toggleWalking"
              >
                <ShelfIcon :name="walking ? 'back' : 'walk'" :size="16" />
                <span class="btn-label">{{ walking ? '退出' : '逛店' }}</span>
              </button>
              <button
                v-if="modern && storeReady"
                class="ghost-btn"
                aria-label="布置书店"
                title="编辑后墙贴纸与等身立牌"
                @click="openEditorFromBar"
              >
                <ShelfIcon name="palette" :size="15" />
                <span class="btn-label">布置</span>
              </button>
              <button
                class="ghost-btn"
                aria-label="书架设置"
                :aria-expanded="panel === 'settings'"
                :aria-pressed="panel === 'settings'"
                @click="togglePanel('settings')"
              >
                <ShelfIcon name="settings" :size="15" />
                <span class="btn-label">设置</span>
              </button>
            </div>
          </header>

          <!-- 按需展开的搜索 / 筛选 / 设置悬浮面板 -->
          <Transition name="panel-fade">
            <section v-if="panel === 'search'" class="tools-panel search-panel">
              <form @submit.prevent="commitSearchAll">
                <ShelfIcon name="search" :size="15" class="search-prefix" />
                <input
                  ref="search"
                  v-model="query"
                  type="search"
                  :placeholder="`在${allSources[prefs.source]}书架搜索并定位`"
                  aria-label="在书架内搜索"
                  @compositionstart="composing = true"
                  @compositionend="onCompositionEnd"
                  @input="scheduleSearch"
                />
                <button v-if="query" type="button" class="icon-btn sm" aria-label="清空输入" @click="resetQuery">
                  <ShelfIcon name="close" :size="13" />
                </button>
                <button class="primary-btn compact">全部结果</button>
              </form>

              <!-- 实时候选结果（点击直接定位拉出，不重建整个书店） -->
              <div v-if="query.trim() && (candidateLoading || candidates.length)" class="candidate-list" role="listbox">
                <div v-if="candidateLoading && !candidates.length" class="candidate-empty">正在检索…</div>
                <button
                  v-for="item in candidates"
                  :key="item.id"
                  type="button"
                  class="candidate-row"
                  role="option"
                  @click="pickCandidate(item)"
                >
                  <img v-if="item.coverUrl" :src="item.coverUrl" alt="" class="candidate-thumb" />
                  <span v-else class="candidate-thumb placeholder" />
                  <span class="candidate-meta">
                    <strong>{{ item.title }}</strong>
                    <small>{{ item.author }} · {{ item.volumeLabel }}</small>
                  </span>
                </button>
                <div class="candidate-foot">
                  <button type="button" class="ghost-btn compact" @click="commitSearchAll">显示全部结果</button>
                  <button
                    type="button"
                    class="ghost-btn compact"
                    @click="navigate({ path: '/resource', query: { keyword: query.trim() || undefined } })"
                  >
                    <span>搜外部资源</span>
                    <ShelfIcon name="external" :size="12" />
                  </button>
                </div>
              </div>

              <div class="filter-chips" role="group" aria-label="状态筛选">
                <button
                  v-for="f in availableFilters"
                  :key="f"
                  type="button"
                  class="chip-btn"
                  :aria-pressed="activeFilter === f"
                  @click="setFilter(f)"
                >
                  <span>{{ filterLabels[f] }}</span>
                  <small v-if="filterCount(f) != null" class="num">{{ filterCount(f) }}</small>
                </button>
              </div>

              <div class="search-controls">
                <select
                  v-if="prefs.source === 'doujin'"
                  v-model="state.author"
                  aria-label="筛选同人志作者"
                  @change="state.page = 1"
                >
                  <option value="">全部作者</option>
                  <option v-for="group in authors" :key="group.author" :value="group.author">
                    {{ group.author }} · {{ group.count }}
                  </option>
                </select>
                <select v-model="state.sort" aria-label="排序" @change="state.page = 1">
                  <option v-for="opt in availableSorts" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                </select>
                <button v-if="hasActiveFilters" type="button" class="ghost-btn compact" @click="clearFilters">
                  清空筛选
                </button>
                <button
                  type="button"
                  class="ghost-btn compact"
                  @click="navigate({ path: '/resource', query: { keyword: query.trim() || undefined } })"
                >
                  <span>搜外部资源</span>
                  <ShelfIcon name="external" :size="13" />
                </button>
              </div>
            </section>

            <section v-else-if="panel === 'settings'" class="tools-panel settings-panel">
              <div class="settings-head">
                <strong>书架设置</strong>
                <button class="icon-btn sm" aria-label="关闭设置" @click="panel = null">
                  <ShelfIcon name="close" :size="15" />
                </button>
              </div>
              <div class="settings-group">
                <span class="group-title">显示</span>
                <label class="field-row">
                  <span>画质</span>
                  <select v-model="prefs.quality" aria-label="画质">
                    <option v-for="opt in qualityOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                  </select>
                </label>
                <label class="field-row">
                  <span>动态效果</span>
                  <select v-model="prefs.motion" aria-label="动态效果">
                    <option v-for="opt in motionOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                  </select>
                </label>
                <button
                  type="button"
                  class="row-action"
                  :aria-expanded="showBayEditor"
                  @click="showBayEditor = !showBayEditor"
                >
                  <span>左侧书架分类配置</span>
                  <span>{{ showBayEditor ? '收起' : '编辑 ›' }}</span>
                </button>
                <div v-if="showBayEditor" class="bay-editor">
                  <div v-for="i in 4" :key="i" class="bay-row">
                    <span class="num">0{{ i }}</span>
                    <input v-model="prefs.bayConfig.labels[i - 1]" type="text" :aria-label="`分类${i}名称`" placeholder="名称" />
                    <input
                      v-model="prefs.bayConfig.rules[i - 1]"
                      type="text"
                      :aria-label="`分类${i}关键词`"
                      placeholder="留空用默认关键词，逗号分隔"
                    />
                  </div>
                  <div class="bay-foot">
                    <label class="field-item">
                      <span>未匹配默认分区</span>
                      <select v-model.number="prefs.bayConfig.defaultBay" aria-label="默认分区">
                        <option v-for="(label, idx) in prefs.bayConfig.labels" :key="idx" :value="idx">
                          0{{ idx + 1 }} {{ label }}
                        </option>
                      </select>
                    </label>
                    <button type="button" class="ghost-btn compact" @click="resetBayConfig">恢复默认</button>
                  </div>
                </div>
              </div>
              <div class="settings-group">
                <span class="group-title">交互</span>
                <label class="toggle-item row-toggle">
                  <span>单击直接阅读</span>
                  <input v-model="prefs.instant" type="checkbox" />
                </label>
                <label class="field-row">
                  <span>镜头灵敏度 <em class="num">{{ prefs.sensitivity.toFixed(1) }}×</em></span>
                  <input
                    v-model.number="prefs.sensitivity"
                    type="range"
                    min="0.5"
                    max="2"
                    step="0.1"
                    aria-label="镜头灵敏度"
                  />
                </label>
                <label class="toggle-item row-toggle">
                  <span>自动隐藏控件</span>
                  <input v-model="prefs.autoHide" type="checkbox" />
                </label>
              </div>
              <div class="settings-group">
                <span class="group-title">其他</span>
                <div class="other-actions">
                  <button v-if="displayBooks.length && !failed" class="ghost-btn compact" @click="tour">
                    <ShelfIcon name="play" :size="12" />
                    <span>自动展示</span>
                  </button>
                  <button class="ghost-btn compact" @click="panel = null; showHelp = true">
                    <ShelfIcon name="help" :size="13" />
                    <span>快捷键说明</span>
                  </button>
                  <button class="ghost-btn compact" @click="panel = null; resetView()">
                    <ShelfIcon name="rotate" :size="13" />
                    <span>恢复默认视角</span>
                  </button>
                </div>
              </div>
            </section>
          </Transition>
        </div>

        <!-- 自动展示模式退出胶囊 -->
        <button v-if="touring" class="stop-pill" @click="stopTour">
          <ShelfIcon name="stop" :size="12" />
          <span>结束展示</span>
        </button>

        <!-- 底部悬浮铭牌、区域操作入口与模式/分页坞 -->
        <div v-show="!editorEditing" class="chrome-bottom">
          <div
            v-if="notice || loading || hoverHint || (caption && (hovered || !quiet)) || (walking && modern)"
            class="caption-pill"
            :class="{ interactive: !!noticeAction || (modern && caption && (caption.nextVolumeId || caption.progress)) }"
            aria-live="polite"
          >
            <template v-if="notice">
              <span>{{ notice }}</span>
              <button v-if="noticeAction" type="button" class="inline-act" @click="noticeAction.run()">
                {{ noticeAction.label }}
              </button>
              <button
                v-if="noticeAction?.secondaryLabel && noticeAction.secondaryRun"
                type="button"
                class="inline-act muted"
                @click="noticeAction.secondaryRun()"
              >
                {{ noticeAction.secondaryLabel }}
              </button>
            </template>
            <span v-else-if="loading && displayBooks.length">正在加载…</span>
            <span v-else-if="hoverHint">{{ hoverHint }}</span>
            <span v-else-if="walking && modern && !hovered">点地面移动 · 拖动环顾 · WASD 移动 · 点书架靠近</span>
            <template v-else-if="caption">
              <span class="cap-title">{{ caption.title }}</span>
              <span class="cap-vol num">{{ caption.volumeLabel }}</span>
              <span v-if="caption.author" class="cap-author">{{ caption.author }}</span>
              <span v-if="modern && caption.progress != null" class="num">
                {{ Math.round(caption.progress * 100) }}%
              </span>
              <button
                v-if="modern && !caption.exploreComicId && (caption.nextVolumeId || (caption.progress != null && caption.progress > 0 && caption.progress < 1))"
                type="button"
                class="inline-act"
                @click="runQuickRead(caption)"
              >
                继续阅读
              </button>
              <span
                v-if="caption.progress"
                class="cap-progress"
                :title="`阅读进度 ${Math.round(caption.progress * 100)}%`"
              >
                <i :style="{ width: `${Math.round(caption.progress * 100)}%` }" />
              </span>
            </template>
          </div>

          <button v-if="quiet" class="wake-handle" tabindex="-1" aria-label="显示书架控件" @click="revealControls">
            <span v-if="hasActiveFilters">筛选中</span>
          </button>

          <footer v-show="!touring" class="dock-pill" @pointerdown="revealControls">
            <!-- 区域上下文操作（替代不可预期的二次点击跳转） -->
            <template v-if="modern && storeRegion !== 'overview' && !walking">
              <button class="term" aria-label="返回全景" @click="returnToOverview">
                <ShelfIcon name="back" :size="13" />
                <span>返回全景</span>
              </button>
              <template v-if="storeRegion === 'island'">
                <button class="term accent" @click="openShelfFromRegion">展开浏览</button>
                <button class="term" @click="navigate('/explore')">进入探索 ↗</button>
              </template>
              <template v-else-if="storeRegion === 'featured'">
                <button class="term" @click="toggleFeaturedMode">
                  {{ resolvedFeaturedMode === 'continue' ? '切换个人精选' : '切换继续阅读' }}
                </button>
                <button class="term accent" @click="openShelfFromRegion">弧形浏览</button>
              </template>
              <template v-else-if="storeRegion === 'leftShelf'">
                <template v-if="activeCategoryIndex != null">
                  <button class="icon-btn sm" aria-label="上一分类" @click="stepCategory(-1)">
                    <ShelfIcon name="chevronLeft" :size="14" />
                  </button>
                  <span class="cat-badge num">
                    {{ prefs.bayConfig.labels[activeCategoryIndex] }}
                    <template v-if="activeCategoryCount != null"> · {{ activeCategoryCount }}</template>
                  </span>
                  <button class="icon-btn sm" aria-label="下一分类" @click="stepCategory(1)">
                    <ShelfIcon name="chevronRight" :size="14" />
                  </button>
                  <button class="icon-btn sm" aria-label="清除分类筛选" @click="clearCategory">
                    <ShelfIcon name="close" :size="12" />
                  </button>
                </template>
                <button class="term accent" @click="openShelfFromRegion">书脊浏览</button>
              </template>
              <template v-else-if="storeRegion === 'rightShelf'">
                <button class="term accent" @click="openShelfFromRegion">书脊浏览</button>
              </template>
              <template v-else-if="storeRegion === 'wall'">
                <button class="term accent" @click="storeRef?.openEditor?.('wall')">编辑墙面</button>
              </template>
              <template v-else-if="storeRegion === 'standee'">
                <button class="term accent" @click="storeRef?.openEditor?.('standee')">编辑立牌</button>
              </template>
              <span class="divider" aria-hidden="true" />
            </template>

            <button
              v-if="walking && modern"
              class="term accent"
              aria-label="退出逛店"
              @click="toggleWalking"
            >
              <ShelfIcon name="back" :size="13" />
              <span>退出逛店</span>
            </button>

            <button v-if="state.query" class="term" :aria-label="`清除搜索：${state.query}`" @click="resetQuery">
              <span>{{ state.query }}</span>
              <ShelfIcon name="close" :size="12" />
            </button>
            <button
              v-if="!modern && activeCollection !== 'library'"
              class="term"
              @click="setMode('modern-bookstore')"
            >
              <span>{{ collectionLabel }}</span>
            </button>
            <button
              v-if="modeHistory.length || destination"
              class="icon-btn sm"
              aria-label="返回上一模式"
              title="返回上一模式 (Esc)"
              @click="previousMode"
            >
              <ShelfIcon name="back" :size="16" />
            </button>

            <div class="mode-switch" role="group" aria-label="书架模式">
              <button
                v-for="(key, index) in modeOrder"
                :key="key"
                type="button"
                class="mode-btn"
                :title="`${modes[key]} (${index + 1})`"
                :aria-label="modes[key]"
                :aria-keyshortcuts="String(index + 1)"
                :aria-pressed="(destination ?? prefs.mode) === key"
                @click="setMode(key)"
              >
                <ShelfIcon :name="key" :size="18" />
                <span v-if="(destination ?? prefs.mode) === key" class="mode-label">{{ modes[key] }}</span>
              </button>
            </div>

            <template v-if="pages > 1 && (activeCollection === 'library' || activeCollection === 'category' || activeCollection === 'unscraped' || activeCollection === 'search')">
              <span class="divider" aria-hidden="true" />
              <div class="pager">
                <button class="icon-btn sm" aria-label="上一页" :disabled="page === 1" @click="go(page - 1)">
                  <ShelfIcon name="chevronLeft" :size="16" />
                </button>
                <input
                  type="range"
                  min="1"
                  :max="pages"
                  :value="page"
                  aria-label="跳转页码"
                  @change="go(Number(($event.target as HTMLInputElement).value))"
                />
                <span class="page-num num">{{ page }}/{{ pages }}</span>
                <button class="icon-btn sm" aria-label="下一页" :disabled="page === pages" @click="go(page + 1)">
                  <ShelfIcon name="chevronRight" :size="16" />
                </button>
              </div>
            </template>
          </footer>
        </div>
      </div>

      <!-- 快捷操作菜单（桌面右键 / 手机长按） -->
      <div
        v-if="quickMenu"
        class="quick-menu"
        :style="quickMenuStyle"
        role="menu"
        @pointerdown.stop
      >
        <div class="quick-head">
          <strong>{{ quickMenu.book.title }}</strong>
          <small>{{ quickMenu.book.volumeLabel }}</small>
        </div>
        <button role="menuitem" @click="runQuickRead(quickMenu.book)">
          {{ quickMenu.book.exploreComicId && !quickMenu.book.localMatch ? '搜索资源' : '继续 / 开始阅读' }}
        </button>
        <button v-if="!quickMenu.book.exploreComicId && quickMenu.book.source !== 'doujin'" role="menuitem" @click="select(quickMenu.book, 'volumes')">
          查看全部卷册
        </button>
        <button v-if="!quickMenu.book.exploreComicId" role="menuitem" @click="togglePin(quickMenu.book); quickMenu = null">
          {{ prefs.pins.some(b => b.id === quickMenu?.book.id) ? '取消个人精选' : '加入个人精选' }}
        </button>
        <button role="menuitem" @click="select(quickMenu.book, 'poster')">设为墙面海报</button>
        <button v-if="quickMenu.book.source === 'local' && !quickMenu.book.exploreComicId" role="menuitem" @click="select(quickMenu.book, 'match')">
          匹配漫画信息
        </button>
        <button
          v-if="!quickMenu.book.exploreComicId && quickMenu.book.author && quickMenu.book.author !== '未知作者' && quickMenu.book.author !== '115 云书架'"
          role="menuitem"
          @click="searchAuthor(quickMenu.book.author)"
        >
          查看作者其他作品
        </button>
        <button role="menuitem" @click="searchExternal(quickMenu.book)">
          搜索外部资源
        </button>
      </div>

      <!-- 快捷键说明弹层 -->
      <div v-if="showHelp" class="help-backdrop" role="dialog" aria-modal="true" aria-label="快捷键说明" @click.self="showHelp = false">
        <div class="help-card">
          <div class="settings-head">
            <strong>快捷键说明</strong>
            <button class="icon-btn sm" aria-label="关闭说明" @click="showHelp = false">
              <ShelfIcon name="close" :size="15" />
            </button>
          </div>
          <dl class="shortcut-list">
            <template v-for="[k, desc] in shortcutRows" :key="k">
              <dt><kbd>{{ k }}</kbd></dt>
              <dd>{{ desc }}</dd>
            </template>
          </dl>
        </div>
      </div>

      <div v-if="selected" class="preview-host">
        <BookPreview
          ref="preview"
          :origin="origin"
          :from-spine="prefs.mode === 'spine'"
          :covers="getRuntime()?.covers"
          :still="instantMotion"
          :book="selected"
          :mood="prefs.mood"
          :pinned="pinned"
          :instant="prefs.instant"
          :collection-label="previewLabel"
          :position="previewPosition"
          :count="previewList.length"
          :initial-action="initialPreviewAction"
          :matched-bay-label="previewMatchedBayLabel"
          @pin="togglePin()"
          @wall-updated="storeRef?.reloadWall()"
          @metadata-changed="onMetadataChanged"
          @locate-category="onLocateCategory"
          @navigate="navigate"
          @close="putBack"
          @step="step"
          @search-author="searchAuthor"
        />
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.global-shelf-overlay {
  /* 与店内钢架、亮黄灯箱及书籍预览面板同一套石墨灰 + 亮黄配色 */
  --paper: #1e232c;
  --glass: rgba(24, 30, 40, 0.74);
  --glass-strong: rgba(24, 30, 40, 0.92);
  --ink: #f0f2f5;
  --ink-muted: rgba(224, 231, 241, 0.68);
  --brass: #f2bd27;
  --brass-ink: #111720;
  --brass-soft: rgba(242, 189, 39, 0.16);
  --soft: rgba(222, 231, 244, 0.08);
  --soft-hover: rgba(222, 231, 244, 0.15);
  --line: rgba(222, 231, 244, 0.14);
  --sheen: inset 0 1px 0 rgba(255, 255, 255, 0.07);
  --shadow: 0 14px 36px rgba(4, 7, 12, 0.42);
  --vignette-top: rgba(11, 14, 20, 0.5);
  --vignette-bottom: rgba(11, 14, 20, 0.58);

  position: fixed;
  inset: 0;
  z-index: 2600;
  isolation: isolate;
  outline: none;
  background: var(--paper);
  color: var(--ink);
  color-scheme: dark;
  font-size: var(--mp-text-body, 0.875rem);
}

.shelf-shell {
  position: relative;
  block-size: 100%;
  inline-size: 100%;
  overflow: hidden;
}

.stage {
  position: absolute;
  inset: 0;
  isolation: isolate;
}

.handoff-still {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  width: 100%;
  height: 100%;
}

.stage-vignette {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  background:
    linear-gradient(180deg, var(--vignette-top) 0%, transparent 18%, transparent 78%, var(--vignette-bottom) 100%),
    radial-gradient(ellipse at center, transparent 58%, rgba(0, 0, 0, 0.18) 100%);
}

.chrome-top,
.chrome-bottom {
  position: absolute;
  inset-inline: clamp(0.625rem, 2.2vw, 2rem);
  z-index: 3;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  pointer-events: none;
}

.chrome-top {
  inset-block-start: max(0.75rem, env(safe-area-inset-top));
}

.chrome-bottom {
  inset-block-end: max(0.75rem, env(safe-area-inset-bottom));
  align-items: center;
}

.floating-row,
.dock-pill {
  transition: opacity 180ms ease;
}
.quiet .floating-row:not(:has(:focus-visible)),
.quiet .dock-pill:not(:has(:focus-visible)) {
  opacity: 0;
  pointer-events: none;
}
.quiet .floating-row:not(:has(:focus-visible)) .pill-group {
  pointer-events: none;
}
.quiet .dock-pill:not(:has(:focus-visible)) {
  position: absolute;
  inset-block-end: 0;
}
.quiet .chrome-bottom:has(.dock-pill :focus-visible) .wake-handle {
  display: none;
}
.wake-handle {
  pointer-events: auto;
  display: grid;
  justify-items: center;
  align-content: center;
  min-inline-size: 5rem;
  min-block-size: 2.75rem;
  color: var(--ink);
  font-size: var(--mp-text-caption);
}
.wake-handle::after {
  content: '';
  inline-size: 2.75rem;
  block-size: 4px;
  border-radius: 2px;
  background: var(--glass-strong);
  box-shadow: 0 1px 4px #0006;
}

.floating-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.625rem;
  flex-wrap: wrap;
}

.tools-panel,
.stop-pill,
.quick-menu,
.help-card {
  pointer-events: auto;
  background: var(--glass-strong);
  border: 1px solid var(--line);
  box-shadow: var(--sheen), var(--shadow);
  backdrop-filter: blur(18px) saturate(1.18);
  -webkit-backdrop-filter: blur(18px) saturate(1.18);
}

.pill-group,
.caption-pill,
.dock-pill {
  pointer-events: auto;
  background: var(--glass);
  border: 1px solid var(--line);
  box-shadow:
    var(--sheen),
    0 6px 20px rgba(4, 7, 12, 0.28);
}
.caption-pill {
  pointer-events: none;
}
.caption-pill.interactive {
  pointer-events: auto;
}

.pill-group {
  display: flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.25rem;
  border-radius: 999px;
}

.divider {
  inline-size: 1px;
  block-size: 1.125rem;
  background: var(--line);
  margin-inline: 0.125rem;
  flex: none;
}

.choice {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  padding-inline: 0.625rem;
  font-size: var(--mp-text-subbody);
  font-weight: 600;
  color: var(--ink);
}
.choice select {
  appearance: auto;
  min-block-size: 2.125rem;
  cursor: pointer;
}

button,
select,
input[type='search'],
input[type='text'] {
  appearance: none;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
  white-space: nowrap;
}

.ghost-btn,
.primary-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.375rem;
  min-block-size: 2.125rem;
  padding-inline: 0.75rem;
  border-radius: 999px;
  font-size: var(--mp-text-subbody, 0.8125rem);
  font-weight: 500;
  transition: background-color 0.18s ease, color 0.18s ease;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  inline-size: 2.125rem;
  block-size: 2.125rem;
  border-radius: 999px;
  transition: background-color 0.18s ease;
}
.icon-btn.sm {
  inline-size: 1.875rem;
  block-size: 1.875rem;
}

.ghost-btn:hover,
.icon-btn:hover,
select:hover,
.chip-btn:hover {
  background: var(--soft-hover);
}

button[aria-pressed='true'],
.primary-btn,
.term.accent {
  background: var(--brass);
  color: var(--brass-ink);
  font-weight: 600;
}

.primary-btn:hover,
.term.accent:hover,
.inline-act:hover {
  filter: brightness(1.06);
}
.term:not(.accent):hover {
  background: var(--soft-hover);
}

.compact {
  min-block-size: 1.95rem;
  padding-inline: 0.75rem;
  font-size: var(--mp-text-caption, 0.75rem);
}

button:focus-visible,
select:focus-visible,
input:focus-visible {
  outline: 2px solid var(--brass);
  outline-offset: 2px;
}
button:disabled {
  opacity: 0.36;
  cursor: default;
}

.meta-count {
  color: var(--ink-muted);
  padding-inline-end: 0.75rem;
  font-size: var(--mp-text-caption);
}

option {
  background: var(--paper);
  color: var(--ink);
}

.term {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  max-inline-size: 32vw;
  min-block-size: 1.8rem;
  padding-inline: 0.6rem;
  border-radius: 999px;
  background: var(--soft);
  font-size: var(--mp-text-caption, 0.75rem);
}
.term span {
  overflow: hidden;
  text-overflow: ellipsis;
}
.cat-badge {
  font-size: var(--mp-text-caption);
  padding-inline: 0.25rem;
  color: var(--ink);
  white-space: nowrap;
}

.tools-panel {
  align-self: center;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
  padding: 0.85rem 1rem;
  border-radius: 18px;
  inline-size: min(42rem, 100%);
  max-block-size: min(70vh, 34rem);
  overflow-y: auto;
}
.settings-panel {
  align-self: flex-end;
  inline-size: min(26rem, 100%);
}
.settings-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.settings-group {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  padding-top: 0.45rem;
  border-top: 1px solid var(--line);
}
.group-title {
  font-size: var(--mp-text-caption);
  color: var(--ink-muted);
  font-weight: 600;
}
.field-row,
.row-toggle,
.row-action {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  font-size: var(--mp-text-subbody);
  min-block-size: 2rem;
}
.row-action {
  padding-inline: 0.45rem;
  border-radius: 8px;
  background: var(--soft);
}
.field-row select {
  appearance: auto;
  min-block-size: 1.9rem;
  padding-inline: 0.5rem;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--soft);
}
.field-row input[type='range'] {
  inline-size: 8rem;
  accent-color: var(--brass);
}
.field-row em {
  font-style: normal;
  color: var(--brass);
  margin-inline-start: 0.25rem;
}
.other-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
.bay-editor {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  padding: 0.55rem;
  border-radius: 10px;
  background: var(--soft);
}
.bay-row {
  display: grid;
  grid-template-columns: 1.5rem 5.5rem minmax(0, 1fr);
  gap: 0.4rem;
  align-items: center;
  font-size: var(--mp-text-caption);
}
.bay-row input {
  cursor: text;
  min-block-size: 1.8rem;
  padding-inline: 0.45rem;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: rgba(0, 0, 0, 0.2);
}
.bay-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.search-panel form {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  padding-inline: 0.75rem 0.25rem;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--soft);
}
.search-prefix {
  color: var(--ink-muted);
}
input[type='search'] {
  flex: 1;
  min-inline-size: 0;
  min-block-size: 2.15rem;
  cursor: text;
  font-size: var(--mp-text-subbody, 0.8125rem);
}
input[type='search']::placeholder {
  color: var(--ink-muted);
}

.candidate-list {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.35rem;
  border-radius: 12px;
  background: var(--soft);
}
.candidate-row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.35rem 0.45rem;
  border-radius: 8px;
  text-align: left;
}
.candidate-row:hover {
  background: var(--soft-hover);
}
.candidate-thumb {
  inline-size: 2rem;
  block-size: 2.75rem;
  object-fit: cover;
  border-radius: 4px;
  flex: none;
  background: rgba(255, 255, 255, 0.08);
}
.candidate-meta {
  display: flex;
  flex-direction: column;
  min-inline-size: 0;
  overflow: hidden;
}
.candidate-meta strong,
.candidate-meta small {
  overflow: hidden;
  text-overflow: ellipsis;
}
.candidate-meta small {
  color: var(--ink-muted);
  font-size: var(--mp-text-caption);
}
.candidate-empty {
  padding: 0.6rem;
  text-align: center;
  color: var(--ink-muted);
  font-size: var(--mp-text-caption);
}
.candidate-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 0.25rem;
  border-top: 1px solid var(--line);
}

.filter-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}
.chip-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.28rem;
  min-block-size: 1.8rem;
  padding-inline: 0.65rem;
  border-radius: 999px;
  background: var(--soft);
  font-size: var(--mp-text-caption);
}
.chip-btn small {
  opacity: 0.72;
}
.search-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.search-controls select {
  appearance: auto;
  min-block-size: 1.9rem;
  padding-inline: 0.45rem;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--soft);
  font-size: var(--mp-text-caption);
}

.field-item,
.toggle-item {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--ink-muted);
}
.field-item select {
  appearance: auto;
  min-block-size: 1.85rem;
  padding-inline: 0.45rem;
  border-radius: 8px;
  border: 1px solid var(--line);
  color: var(--ink);
  background: var(--soft);
}
.toggle-item input,
.row-toggle input {
  appearance: auto;
  accent-color: var(--brass);
  inline-size: 0.95rem;
  block-size: 0.95rem;
  cursor: pointer;
}

.caption-pill {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  max-inline-size: min(46rem, 100%);
  min-block-size: 2rem;
  padding: 0.25rem 0.95rem;
  border-radius: 999px;
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--ink-muted);
  overflow: hidden;
}
.inline-act {
  min-block-size: 1.5rem;
  padding-inline: 0.55rem;
  border-radius: 999px;
  background: var(--brass);
  color: var(--brass-ink);
  font-size: var(--mp-text-caption);
  font-weight: 600;
}
.inline-act.muted {
  background: var(--soft-hover);
  color: var(--ink);
}
.cap-title {
  color: var(--ink);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cap-vol {
  color: var(--brass);
  font-weight: 500;
  white-space: nowrap;
}
.cap-author {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-inline-size: 10rem;
}
.cap-progress {
  position: absolute;
  inset-inline: 1rem;
  inset-block-end: 0;
  block-size: 2px;
  background: var(--line);
  border-radius: 999px;
  overflow: hidden;
}
.cap-progress i {
  display: block;
  block-size: 100%;
  background: var(--brass);
}

.dock-pill {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  flex-wrap: wrap;
  padding: 0.25rem 0.35rem;
  border-radius: 999px;
  max-inline-size: 100%;
}
.mode-switch {
  display: flex;
  gap: 0.125rem;
}
.mode-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.3rem;
  min-inline-size: clamp(2rem, 9vw, 2.35rem);
  block-size: clamp(2rem, 9vw, 2.35rem);
  padding-inline: 0.5rem;
  border-radius: 999px;
  transition: background-color 0.18s ease;
}
.mode-btn:hover {
  background: var(--soft-hover);
}
.mode-btn[aria-pressed='true'] {
  background: var(--brass-soft);
  color: var(--brass);
  font-weight: 600;
}
.mode-label {
  font-size: var(--mp-text-caption);
}

.modern-scene .stage-vignette {
  opacity: 0.32;
}

.pager {
  display: flex;
  align-items: center;
  gap: 0.25rem;
  padding-inline: 0.25rem 0.375rem;
  font-size: var(--mp-text-caption, 0.75rem);
}
.page-num {
  min-inline-size: 2.5rem;
  text-align: center;
  color: var(--ink-muted);
}
.pager input[type='range'] {
  appearance: none;
  inline-size: clamp(4.5rem, 11vw, 12rem);
  block-size: 1.5rem;
  background: transparent;
  cursor: pointer;
}
.pager input[type='range']::-webkit-slider-runnable-track {
  block-size: 2px;
  border-radius: 999px;
  background: var(--line);
}
.pager input[type='range']::-webkit-slider-thumb {
  appearance: none;
  inline-size: 0.75rem;
  block-size: 0.75rem;
  margin-top: -5px;
  border-radius: 50%;
  background: var(--brass);
  border: 2px solid var(--paper);
}

.empty {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: grid;
  place-content: center;
  padding: 1rem;
  pointer-events: none;
}
.empty.non-blocking {
  align-content: start;
  padding-top: max(5rem, calc(env(safe-area-inset-top) + 4rem));
}
.empty-card {
  pointer-events: auto;
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 0.75rem;
  padding: 1.25rem 1.75rem;
  border-radius: 20px;
  background: var(--glass);
  border: 1px solid var(--line);
  box-shadow: var(--sheen), var(--shadow);
  backdrop-filter: blur(18px);
}
.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 0.5rem;
}
.empty-title {
  font-size: var(--mp-text-heading, 1rem);
  font-weight: 600;
}

.stop-pill {
  position: absolute;
  inset-inline-end: 1rem;
  inset-block-start: max(0.75rem, env(safe-area-inset-top));
  z-index: 4;
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  min-block-size: 2.25rem;
  padding-inline: 1rem;
  border-radius: 999px;
  font-size: var(--mp-text-subbody, 0.8125rem);
}

.quick-menu {
  position: fixed;
  z-index: 20;
  display: flex;
  flex-direction: column;
  min-inline-size: 13.5rem;
  max-inline-size: min(17rem, calc(100vw - 1.5rem));
  padding: 0.45rem;
  border-radius: 14px;
}
.quick-head {
  display: flex;
  flex-direction: column;
  padding: 0.35rem 0.6rem 0.5rem;
  margin-bottom: 0.2rem;
  border-bottom: 1px solid var(--line);
}
.quick-head strong {
  font-size: var(--mp-text-subbody);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quick-head small {
  font-size: var(--mp-text-caption);
  color: var(--ink-muted);
}
.quick-menu button {
  text-align: left;
  padding: 0.5rem 0.65rem;
  border-radius: 8px;
  font-size: var(--mp-text-subbody);
}
.quick-menu button:hover {
  background: var(--soft-hover);
}

.help-backdrop {
  position: fixed;
  inset: 0;
  z-index: 25;
  display: grid;
  place-items: center;
  padding: 1rem;
  background: rgba(11, 14, 20, 0.56);
  backdrop-filter: blur(8px);
}
.help-card {
  inline-size: min(28rem, 100%);
  padding: 1rem 1.2rem;
  border-radius: 18px;
}
.shortcut-list {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.45rem 0.9rem;
  margin: 0.75rem 0 0;
  font-size: var(--mp-text-subbody);
  align-items: center;
}
.shortcut-list dd {
  margin: 0;
  color: var(--ink-muted);
}
kbd {
  display: inline-block;
  padding: 0.14rem 0.42rem;
  border-radius: 6px;
  background: var(--soft);
  border: 1px solid var(--line);
  font-family: inherit;
  font-size: var(--mp-text-caption);
  white-space: nowrap;
}

.num {
  font-variant-numeric: tabular-nums;
}

.panel-fade-enter-active,
.panel-fade-leave-active {
  transition: opacity 0.16s ease, transform 0.16s ease;
}
.panel-fade-enter-from,
.panel-fade-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}

/* 背景模糊随画布重绘，仅在有鼠标的宽屏启用，触屏设备只用半透明底色 */
@media (min-width: 721px) and (hover: hover) {
  .pill-group,
  .caption-pill,
  .dock-pill {
    backdrop-filter: blur(14px) saturate(1.15);
    -webkit-backdrop-filter: blur(14px) saturate(1.15);
  }
}

@media (max-width: 720px) {
  .btn-label,
  .cap-author {
    display: none;
  }
  .chrome-top,
  .chrome-bottom {
    inset-inline: 0.5rem;
    gap: 0.375rem;
  }
  .ghost-btn,
  .primary-btn {
    min-block-size: 2rem;
    padding-inline: 0.5rem;
    font-size: var(--mp-text-caption, 0.75rem);
  }
  .dock-pill {
    border-radius: 18px;
    padding: 0.25rem 0.375rem;
  }
  .pager input[type='range'] {
    inline-size: clamp(2rem, 12vw, 5rem);
  }
  .tools-panel,
  .settings-panel {
    inline-size: 100%;
    padding: 0.65rem 0.75rem;
  }
  .bay-row {
    grid-template-columns: 1.4rem 4.6rem minmax(0, 1fr);
  }
}

@media (max-width: 420px) {
  .dock-pill .divider,
  .pager input[type='range'],
  .mode-label {
    display: none;
  }
}

@media (max-width: 380px) {
  .meta-count {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .floating-row,
  .dock-pill,
  .panel-fade-enter-active,
  .panel-fade-leave-active,
  button {
    transition: none;
  }
}
</style>
