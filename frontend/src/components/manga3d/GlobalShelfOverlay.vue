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
  loadAuthors,
  loadExploreRecommendations,
  loadShelfPage,
  peekExploreRecommendations,
  peekShelfPage,
  SHELF_PAGE_SIZE,
} from './catalog'
import {
  EXPLORE_SORT_OPTIONS,
  loadExploreSort,
  positions,
  saveExploreSort,
  startAt,
  preferences,
  persist,
  rememberReader,
  type ExploreSort,
  type ShelfMode,
} from './shelfState'
import type { StoreView } from './modernBookstore/interaction'
import { provideShelfRuntime } from './useShelfRuntime'
import { requestShelfFrame } from './shelfMetrics'
import { useSceneHandoff, type BookOrigin } from './sceneHandoff'
import ShelfIcon, { type ShelfIconName } from './ShelfIcon.vue'
import type { ShelfBookData, ShelfLayoutMode, ShelfSource } from './types'

const MangaShelf3D = defineAsyncComponent(() => import('./MangaShelf3D.vue'))
const ModernBookstoreScene = defineAsyncComponent(() => import('./ModernBookstoreScene.vue'))
const BookPreview = defineAsyncComponent(() => import('./BookPreview.vue'))
const props = defineProps<{ initialSource?: ShelfSource; initialMode?: ShelfMode }>()
const emit = defineEmits<{ close: [] }>()
const router = useRouter()
const getRuntime = provideShelfRuntime()
const { still, pending: destination, cancel: cancelHandoff, begin: handoff } = useSceneHandoff(getRuntime)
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
const prefs = reactive(preferences())
if (props.initialSource) prefs.source = props.initialSource
if (!doujinEnabled.value && prefs.source === 'doujin') prefs.source = 'local'
if (props.initialMode) prefs.mode = props.initialMode
if (import.meta.env.DEV) requestShelfFrame(prefs.mode, true)
const state = reactive({ ...(positions.get(prefs.source) ?? startAt(prefs.source)) })
const root = ref<HTMLElement>()
const search = ref<HTMLInputElement>()
const query = ref(state.query)
const notice = ref('')
const panel = ref<'search' | 'settings' | null>(null)
const modern = computed(() => prefs.mode === 'modern-bookstore')
const walking = ref(false)
const storeReady = ref(false)
const storeRef = ref<InstanceType<typeof ModernBookstoreScene>>()
const shelfRef = ref<InstanceType<typeof MangaShelf3D>>()
const preview = ref<InstanceType<typeof BookPreview>>()
const arriveFrom = ref<ShelfLayoutMode>()
const origin = shallowRef<BookOrigin>()
const closing = ref(false)
const motionPreference = window.matchMedia?.('(prefers-reduced-motion: reduce)')
const reduced = ref(!!motionPreference?.matches)
const instantMotion = computed(() => reduced.value || prefs.quality === 'low')
function syncMotion() {
  reduced.value = !!motionPreference?.matches
}
const touring = ref(false)
const controlsAwake = ref(true)
let hideTimer: ReturnType<typeof setTimeout> | undefined
const quiet = computed(
  () => !controlsAwake.value && !panel.value && !failed.value && books.value.length > 0 && !touring.value,
)
function revealControls() {
  controlsAwake.value = true
  clearTimeout(hideTimer)
  hideTimer = setTimeout(() => {
    controlsAwake.value = false
  }, 2600)
}
// 不在浏览书籍时反复唤起界面，也不拦截画布拖拽。
function onEdge(event: PointerEvent) {
  if (event.pointerType !== 'mouse' || event.buttons || selected.value || touring.value) return
  if (event.clientY < 72 || window.innerHeight - event.clientY < 86) revealControls()
}
const hovered = shallowRef<ShelfBookData | null>(null)
const selected = shallowRef<ShelfBookData | null>(null)
const focusId = ref(state.focusId)
const pinIds = computed(() => new Set(prefs.pins.filter(book => book.source === prefs.source).map(book => book.id)))
const pinned = computed(() => prefs.pins.some(book => book.id === selected.value?.id))
const page = computed(() => state.page)
const books = shallowRef<ShelfBookData[]>([])
const exploreSort = ref<ExploreSort>(loadExploreSort())
const exploreBooks = shallowRef<ShelfBookData[]>(peekExploreRecommendations(24, exploreSort.value) ?? [])
const exploreLoading = ref(false)
let exploreSeq = 0
function fetchExplore(sort = exploreSort.value, announce = false) {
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
  if (announce && label) notice.value = `正在切换至「${label}」…`
  void loadExploreRecommendations(24, sort)
    .then(items => {
      if (token !== exploreSeq) return
      exploreBooks.value = items
      if (announce) notice.value = ''
    })
    .finally(() => {
      if (token === exploreSeq) exploreLoading.value = false
    })
}
function switchExploreSort(sort: ExploreSort) {
  if (sort === exploreSort.value && sort !== 'random') return
  exploreSort.value = sort
  saveExploreSort(sort)
  fetchExplore(sort, true)
}
const authors = shallowRef<Awaited<ReturnType<typeof loadAuthors>>>([])
const total = ref(0)
const pages = computed(() => Math.max(1, Math.ceil(total.value / SHELF_PAGE_SIZE)))
const loading = ref(false)
const failed = ref(false)
const pendingPage = computed(() => loading.value || failed.value)
watch([panel, touring, () => prefs.mode, books], revealControls)
const focused = computed(() => books.value.find(book => book.id === state.focusId))
const caption = computed(() => (prefs.mode === 'spine' && hovered.value ? null : (hovered.value ?? focused.value)))
const visibleMode = computed(() => {
  const mode = prefs.mode
  return mode === 'gallery' || mode === 'spine' || mode === 'arc' ? mode : null
})
let sequence = 0
let timer: ReturnType<typeof setInterval> | undefined
let searchTimer: ReturnType<typeof setTimeout> | undefined
let oldOverflow = ''
let previousFocus: HTMLElement | null = null
function captureView(id = state.focusId) {
  const view = storeRef.value?.snapshot?.()
  if (view) state.modernView = { id, view }
}
function remember() {
  captureView()
  positions.set(prefs.source, { ...state })
}
function save() {
  if (!persist(prefs, !!props.initialSource)) notice.value = '当前浏览器无法保存偏好，本次会话仍可使用。'
}
watch(prefs, save, { deep: true })
function resetFocus() {
  cancelHandoff()
  closing.value = false
  arriveFrom.value = undefined
  hovered.value = null
  selected.value = null
  focusId.value = ''
}
function center(book: ShelfBookData) {
  if (!selected.value) state.focusId = book.id
}
function focus(book: ShelfBookData) {
  focusId.value = book.id
  state.focusId = book.id
}
async function load() {
  const token = ++sequence
  failed.value = false
  const cached = peekShelfPage({ source: prefs.source, ...state })
  if (cached) {
    total.value = cached.total
    if (state.page > pages.value) {
      state.page = pages.value
      return
    }
    books.value = cached.books
    const found = books.value.find(book => book.id === state.focusId)
    if (found) focus(found)
    else if (state.query && books.value[0]) focus(books.value[0])
    else {
      state.focusId = ''
      if (state.modernView?.id) state.modernView = undefined
    }
    loading.value = false
    return
  }
  loading.value = true
  try {
    const result = await loadShelfPage({ source: prefs.source, ...state })
    if (token !== sequence) return
    total.value = result.total
    if (state.page > pages.value) {
      state.page = pages.value
      return
    }
    books.value = result.books
    const found = books.value.find(book => book.id === state.focusId)
    if (found) focus(found)
    else if (state.query && books.value[0]) focus(books.value[0])
    else {
      state.focusId = ''
      if (state.modernView?.id) state.modernView = undefined
    }
  } catch {
    if (token === sequence) failed.value = true
  } finally {
    if (token === sequence) loading.value = false
  }
}
function requestAuthors() {
  if (doujinEnabled.value && prefs.source === 'doujin' && !authors.value.length)
    void loadAuthors()
      .then(data => {
        authors.value = data
      })
      .catch(() => {
        notice.value = '作者列表暂不可用，仍可按书名搜索。'
      })
}
watch(
  [() => prefs.source, () => state.page, () => state.query, () => state.author, () => state.sort],
  ([source], [previous]) => {
    if (source === previous) state.modernView = undefined
    resetFocus()
    void load()
    requestAuthors()
  },
)
function switchSource(source: ShelfSource) {
  if (source === 'doujin' && !doujinEnabled.value) return
  if (prefs.source === source) return
  clearTimeout(searchTimer)
  remember()
  modeHistory.length = 0
  books.value = []
  stopTour()
  walking.value = false
  prefs.source = source
  state.modernView = undefined
  Object.assign(state, positions.get(source) ?? startAt(source))
  query.value = state.query
  total.value = 0
  panel.value = null
  notice.value = ''
}
watch(doujinEnabled, enabled => {
  if (!enabled && prefs.source === 'doujin') switchSource('local')
})
// 通过原有切换流程保存各来源的浏览位置，不能直接覆盖偏好。
const sourceChoice = computed({ get: () => prefs.source, set: switchSource })
function setMode(mode: ShelfMode, book?: ShelfBookData, back = false) {
  cancelHandoff()
  if (mode === prefs.mode) {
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
  function commit(id: string) {
    if (crossing) getRuntime()?.covers.bridge()
    // 只将实际抵达的场景加入返回栈，打断推镜不会多出一次返回。
    if (back) modeHistory.pop()
    else {
      modeHistory.push(previous)
      if (modeHistory.length > 32) modeHistory.shift()
    }
    if (view) state.modernView = { id, view }
    state.focusId = focusId.value = id
    arriveFrom.value =
      mode === 'modern-bookstore' && previous !== 'modern-bookstore' && !instantMotion.value ? previous : undefined
    prefs.mode = mode
  }
  if (!crossing || instantMotion.value || pendingPage.value) return commit(anchor)
  // 推近期间并行加载目标模块，实际挂载仍在旧场景卸载之后。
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
}
function toggleWalking() {
  prepareSceneSwitch()
  state.modernView = undefined
  walking.value = !walking.value
}
function go(target: number) {
  const next = Math.min(pages.value, Math.max(1, target))
  if (next === page.value) return
  resetFocus()
  state.focusId = ''
  state.page = next
}
function applySearch() {
  clearTimeout(searchTimer)
  if (state.query === query.value.trim()) return
  state.query = query.value.trim()
  state.focusId = ''
  state.page = 1
}
function scheduleSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(applySearch, 350)
}
function clearFilters() {
  clearTimeout(searchTimer)
  query.value = ''
  Object.assign(state, startAt(prefs.source))
}
function resetQuery() {
  query.value = ''
  applySearch()
}
function togglePanel(value: 'search' | 'settings') {
  cancelHandoff()
  notice.value = ''
  if (panel.value === 'search') applySearch()
  panel.value = panel.value === value ? null : value
  if (panel.value === 'search') void nextTick(() => search.value?.focus())
}
function bookOrigin(id: string) {
  return (modern.value ? storeRef.value : shelfRef.value)?.bookOrigin?.(id)
}
function select(book: ShelfBookData) {
  if (closing.value) return
  cancelHandoff()
  stopTour()
  panel.value = null
  hovered.value = null
  origin.value = instantMotion.value || prefs.instant ? undefined : bookOrigin(book.id)
  focus(book)
  selected.value = book
}
function putBack() {
  const held = selected.value
  if (!held || closing.value) return
  const finish = () => {
    if (held !== selected.value) return
    selected.value = null
    closing.value = false
    origin.value = undefined
    void nextTick(() => root.value?.focus({ preventScroll: true }))
  }
  // 预览期间可能已换书、改变精选台位置或旋转屏幕，放回时重新投影。
  const target = bookOrigin(held.id) ?? origin.value
  if (!instantMotion.value && target && preview.value?.putBack?.(target, finish)) closing.value = true
  else finish()
}
function step(dir: -1 | 1) {
  const index = books.value.findIndex(b => b.id === (selected.value?.id ?? focusId.value))
  const book = books.value[(index + dir + books.value.length) % books.value.length]
  if (book) select(book)
}
function searchAuthor(author: string) {
  const term = author.trim()
  if (!term) return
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
  notice.value = `已按作者筛选：${term}`
  putBack()
}
function togglePin() {
  const book = selected.value
  if (!book) return
  if (pinned.value) {
    prefs.pins = prefs.pins.filter(b => b.id !== book.id)
  } else prefs.pins.push(book)
  state.modernView = undefined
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
    const index = books.value.findIndex(b => b.id === focusId.value)
    if (index === books.value.length - 1 && pages.value > 1) {
      go((page.value % pages.value) + 1)
      return
    }
    const target = books.value[(index + 1) % books.value.length]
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
    notice.value = '无法打开，请稍后重试。'
    selected.value = null
  }
}
function onKey(e: KeyboardEvent) {
  if (e.isComposing || e.defaultPrevented || root.value?.querySelector('dialog[open]')) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopImmediatePropagation()
    if (e.repeat) return
    if (touring.value) stopTour()
    else if (selected.value) putBack()
    else if (destination.value) cancelHandoff()
    else if (panel.value) togglePanel(panel.value)
    else if (modern.value && walking.value) toggleWalking()
    else if (modeHistory.length) previousMode()
    else emit('close')
    return
  }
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
    e.shiftKey ||
    (e.target instanceof HTMLElement &&
      (e.target.isContentEditable || e.target.closest('input,select,textarea,[role="textbox"],[role="slider"]')))
  )
    return
  if (selected.value) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault()
      step(e.key === 'ArrowLeft' ? -1 : 1)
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
  }
  if (e.key === 'PageDown' || e.key === 'PageUp') {
    e.preventDefault()
    go(page.value + (e.key === 'PageDown' ? 1 : -1))
  }
}
onMounted(() => {
  motionPreference?.addEventListener?.('change', syncMotion)
  revealControls()
  previousFocus = document.activeElement as HTMLElement
  oldOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  root.value?.focus()
  window.addEventListener('keydown', onKey, true)
  void load()
  requestAuthors()
  fetchExplore()
})
onBeforeUnmount(() => {
  if (import.meta.env.DEV) requestShelfFrame()
  motionPreference?.removeEventListener?.('change', syncMotion)
  clearTimeout(hideTimer)
  sequence++
  clearTimeout(searchTimer)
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
      }"
      role="dialog"
      aria-modal="true"
      aria-label="全屏 3D 书架"
      tabindex="-1"
    >
      <div class="shelf-shell" :class="{ quiet }" :inert="!!selected" @pointermove="onEdge" @focusin="revealControls">
        <!-- 沉浸式全屏舞台，无矩形硬边切口 -->
        <div class="stage">
          <div v-if="loading || failed || !books.length" class="empty" role="status">
            <div class="empty-card">
              <strong class="empty-title">{{
                loading
                  ? '正在打开书架…'
                  : failed
                    ? '书架加载失败'
                    : state.query || state.author
                      ? '没有匹配的作品'
                      : total
                        ? '本页暂无可阅读文件'
                        : '书架暂无漫画'
              }}</strong>
              <button v-if="failed" class="primary-btn" @click="load">重试</button>
              <template v-else-if="!loading">
                <button v-if="state.query || state.author" class="primary-btn" @click="clearFilters">清空筛选</button>
                <button
                  v-else
                  class="primary-btn"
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
          <ModernBookstoreScene
            v-if="books.length && modern"
            v-show="!pendingPage"
            :paused="pendingPage"
            :held-id="selected?.id"
            :arrive-from="arriveFrom"
            ref="storeRef"
            v-model:walking="walking"
            :finish="prefs.finish"
            @available="storeReady = $event"
            :books="books"
            :pin-ids="pinIds"
            :explore-books="exploreBooks"
            :explore-sort="exploreSort"
            :explore-loading="exploreLoading"
            :mood="prefs.mood"
            :quality="prefs.quality"
            :focus-id="focusId"
            :initial-view="state.modernView?.id === focusId ? state.modernView.view : undefined"
            :touring="touring"
            @remember-view="state.modernView = $event"
            @open-spine="setMode('spine', $event)"
            @open-layout="setMode"
            @open-explore="navigate('/explore')"
            @change-explore-sort="switchExploreSort"
            @open-wall="prepareSceneSwitch"
            @hover-change="hovered = $event"
            @select="select"
          />
          <MangaShelf3D
            v-else-if="books.length && visibleMode"
            v-show="!pendingPage"
            ref="shelfRef"
            :held-id="selected?.id"
            :layout-mode="visibleMode"
            :stage-mood="prefs.mood"
            :finish="prefs.finish"
            :quality="prefs.quality"
            :focus-id="focusId"
            :books="books"
            :paused="pendingPage || !!panel"
            @hover-change="hovered = $event"
            @center-change="center"
            @select="select"
          />
          <canvas ref="still" class="handoff-still" width="0" height="0" hidden aria-hidden="true" />
        </div>

        <!-- 极轻边缘暗角，使悬浮胶囊融入建筑书房光线 -->
        <div class="stage-vignette" aria-hidden="true" />

        <!-- 键盘聚焦、触摸提示条或鼠标靠近边缘时唤回操作。 -->
        <div v-show="!touring" class="chrome-top">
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
                v-if="modern && storeReady"
                class="ghost-btn"
                :aria-pressed="walking"
                :aria-label="walking ? '退出逛店，返回全景' : '第一人称逛店'"
                :title="walking ? '点击地面移动，拖动环顾，再次点击退出' : '第一人称逛店'"
                @click="toggleWalking"
              >
                <ShelfIcon :name="walking ? 'back' : 'walk'" :size="16" />
                <span class="btn-label">{{ walking ? '退出逛店' : '逛店' }}</span>
              </button>
              <button
                class="ghost-btn"
                title="搜索书架 (/)"
                aria-label="搜索与筛选"
                :aria-expanded="panel === 'search'"
                :aria-pressed="panel === 'search' || !!state.query || !!state.author"
                @click="togglePanel('search')"
              >
                <ShelfIcon name="search" :size="15" />
                <span class="btn-label">搜索</span>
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

          <!-- 按需展开的搜索 / 设置悬浮面板 -->
          <Transition name="panel-fade">
            <section v-if="panel === 'search'" class="tools-panel">
              <form @submit.prevent="togglePanel('search')">
                <ShelfIcon name="search" :size="15" class="search-prefix" />
                <input
                  ref="search"
                  v-model="query"
                  type="search"
                  :placeholder="`在${allSources[prefs.source]}书架搜索`"
                  aria-label="在书架内搜索"
                  @input="scheduleSearch"
                />
                <button class="primary-btn compact">查找</button>
              </form>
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
                <option value="updated">{{ prefs.source === 'doujin' ? '最近入库' : '最近更新' }}</option>
                <option value="title">按书名</option>
              </select>
              <button v-if="state.query || state.author" class="ghost-btn compact" @click="clearFilters">清空</button>
              <button
                class="ghost-btn compact"
                @click="navigate({ path: '/resource', query: { keyword: query.trim() || undefined } })"
              >
                <span>搜外部资源</span>
                <ShelfIcon name="external" :size="13" />
              </button>
            </section>
            <section v-else-if="panel === 'settings'" class="tools-panel">
              <button v-if="modern && storeReady" class="ghost-btn compact" @click="storeRef?.openEditor()">
                布置书店
              </button>
              <label class="field-item">
                <span>画质</span>
                <select v-model="prefs.quality">
                  <option value="low">节能</option>
                  <option value="standard">标准</option>
                  <option value="high">高画质</option>
                </select>
              </label>
              <label class="toggle-item">
                <input v-model="prefs.instant" type="checkbox" />
                <span>单击直接阅读</span>
              </label>
              <button v-if="books.length && !failed" class="ghost-btn compact" @click="tour">
                <ShelfIcon name="play" :size="12" />
                <span>自动展示</span>
              </button>
              <button class="icon-btn sm" aria-label="关闭设置" @click="panel = null">
                <ShelfIcon name="close" :size="15" />
              </button>
            </section>
          </Transition>
        </div>

        <!-- 自动展示模式退出胶囊 -->
        <button v-if="touring" class="stop-pill" @click="stopTour">
          <ShelfIcon name="stop" :size="12" />
          <span>结束展示</span>
        </button>

        <!-- 底部悬浮铭牌与模式/分页坞 -->
        <div class="chrome-bottom">
          <div
            v-if="notice || (caption && (hovered || !quiet)) || (walking && modern && !quiet)"
            class="caption-pill"
            aria-live="polite"
          >
            <template v-if="notice">
              <span>{{ notice }}</span>
            </template>
            <span v-else-if="walking && modern && !hovered">点地面移动 · 拖动环顾 · 点书架靠近</span>
            <template v-else-if="caption">
              <span class="cap-title">{{ caption.title }}</span>
              <span class="cap-vol num">{{ caption.volumeLabel }}</span>
              <span v-if="caption.author" class="cap-author">{{ caption.author }}</span>
              <span v-if="modern && caption.progress != null" class="num"
                >{{ Math.round(caption.progress * 100) }}%</span
              >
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
            <span v-if="state.query || state.author">筛选中</span>
          </button>
          <footer v-show="!touring" class="dock-pill" @pointerdown="revealControls">
            <button v-if="state.query" class="term" :aria-label="`清除搜索：${state.query}`" @click="resetQuery">
              <span>{{ state.query }}</span>
              <ShelfIcon name="close" :size="12" />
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
                class="icon-btn"
                :title="`${modes[key]} (${index + 1})`"
                :aria-label="modes[key]"
                :aria-keyshortcuts="String(index + 1)"
                :aria-pressed="(destination ?? prefs.mode) === key"
                @click="setMode(key)"
              >
                <ShelfIcon :name="key" :size="20" />
              </button>
            </div>
            <template v-if="pages > 1">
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

      <div v-if="selected" class="preview-host">
        <BookPreview
          :key="selected.id"
          ref="preview"
          :origin="origin"
          :from-spine="prefs.mode === 'spine'"
          :covers="getRuntime()?.covers"
          :still="instantMotion"
          :book="selected"
          :mood="prefs.mood"
          :pinned="pinned"
          :instant="prefs.instant"
          @pin="togglePin"
          @wall-updated="storeRef?.reloadWall()"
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
  --paper: #1f1c19;
  --glass: rgba(31, 27, 24, 0.72);
  --glass-strong: rgba(31, 27, 24, 0.88);
  --ink: #f4ece0;
  --ink-muted: rgba(244, 236, 224, 0.66);
  --brass: #c9a675;
  --brass-ink: #1e1712;
  --soft: rgba(255, 246, 232, 0.08);
  --soft-hover: rgba(255, 246, 232, 0.14);
  --line: rgba(255, 244, 226, 0.14);
  --shadow: 0 12px 32px rgba(8, 6, 4, 0.34);
  --vignette-top: rgba(18, 15, 12, 0.48);
  --vignette-bottom: rgba(18, 15, 12, 0.56);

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

.light {
  --paper: #cbc4b8;
  --glass: rgba(249, 245, 238, 0.76);
  --glass-strong: rgba(250, 246, 239, 0.9);
  --ink: #2a221c;
  --ink-muted: rgba(42, 34, 28, 0.62);
  --brass: #8f6b41;
  --brass-ink: #fcf8f2;
  --soft: rgba(54, 38, 22, 0.07);
  --soft-hover: rgba(54, 38, 22, 0.12);
  --line: rgba(54, 38, 22, 0.13);
  --shadow: 0 10px 28px rgba(32, 24, 16, 0.14);
  --vignette-top: rgba(196, 188, 174, 0.36);
  --vignette-bottom: rgba(186, 176, 160, 0.42);
  color-scheme: light;
}

.shelf-shell {
  position: relative;
  block-size: 100%;
  inline-size: 100%;
  overflow: hidden;
}

/* 全屏舞台无缝贴边 */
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
  font-size: 0.75rem;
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
.stop-pill {
  pointer-events: auto;
  background: var(--glass);
  border: 1px solid var(--line);
  box-shadow: var(--shadow);
  backdrop-filter: blur(18px) saturate(1.18);
  -webkit-backdrop-filter: blur(18px) saturate(1.18);
}

.pill-group,
.caption-pill,
.dock-pill {
  pointer-events: auto;
  background: var(--glass);
  box-shadow: 0 2px 10px #0001;
}
.caption-pill {
  pointer-events: none;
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
  font-size: 0.8125rem;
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
input[type='search'] {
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
  transition:
    background-color 0.18s ease,
    color 0.18s ease;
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
select:hover {
  background: var(--soft-hover);
}

button[aria-pressed='true'],
.primary-btn {
  background: var(--brass);
  color: var(--brass-ink);
  font-weight: 600;
}

.primary-btn:hover {
  filter: brightness(1.06);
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
  font-size: 0.75rem;
  white-space: nowrap;
}

.tools-panel > select {
  appearance: auto;
  min-block-size: 1.625rem;
  padding-inline: 0.25rem 0.375rem;
  border-radius: 999px;
  max-inline-size: 12rem;
  font-size: var(--mp-text-caption, 0.75rem);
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
  min-block-size: 1.5rem;
  padding-inline: 0.5rem;
  border-radius: 999px;
  background: var(--soft);
  font-size: var(--mp-text-caption, 0.75rem);
}

.term span {
  overflow: hidden;
  text-overflow: ellipsis;
}

.tools-panel {
  align-self: center;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0.625rem 1rem;
  border-radius: 18px;
  background: var(--glass-strong);
  max-inline-size: min(44rem, 100%);
}

.tools-panel form {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex: 1 1 16rem;
  min-inline-size: 12rem;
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
  min-block-size: 2.125rem;
  cursor: text;
  font-size: var(--mp-text-subbody, 0.8125rem);
}

input[type='search']::placeholder {
  color: var(--ink-muted);
}

.field-item,
.toggle-item {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--ink-muted);
  white-space: nowrap;
}

.field-item select {
  appearance: auto;
  min-block-size: 1.95rem;
  padding-inline: 0.5rem;
  border-radius: 10px;
  border: 1px solid var(--line);
  color: var(--ink);
  background: var(--soft);
}

.toggle-item input {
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
  max-inline-size: min(42rem, 100%);
  min-block-size: 2rem;
  padding: 0.25rem 0.95rem;
  border-radius: 999px;
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--ink-muted);
  overflow: hidden;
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
  gap: 0.375rem;
  flex-wrap: wrap;
  padding: 0.25rem;
  border-radius: 999px;
  max-inline-size: 100%;
}

.mode-switch {
  display: flex;
  gap: 0.125rem;
}

.mode-switch .icon-btn {
  inline-size: clamp(2rem, 9vw, 2.5rem);
  block-size: clamp(2rem, 9vw, 2.5rem);
}
.mode-switch .icon-btn[aria-pressed='true'] {
  background: linear-gradient(currentColor, currentColor) center bottom 3px / 14px 2px no-repeat;
  color: var(--ink);
}

.sticker-credits {
  font-size: 0.75rem;
  line-height: 1.7;
}
.sticker-credits summary {
  cursor: pointer;
}
.sticker-credits a {
  color: inherit;
  text-decoration: underline;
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

/* 定制书签式页码滑块轨道 */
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
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.3);
}

.pager input[type='range']::-moz-range-track {
  block-size: 2px;
  border-radius: 999px;
  background: var(--line);
}

.pager input[type='range']::-moz-range-thumb {
  inline-size: 0.75rem;
  block-size: 0.75rem;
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

.empty-card {
  pointer-events: auto;
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 0.875rem;
  padding: 2rem 2.5rem;
  border-radius: 20px;
  background: var(--glass);
  border: 1px solid var(--line);
  box-shadow: var(--shadow);
  backdrop-filter: blur(18px);
}

.empty-title {
  font-size: var(--mp-text-heading, 1.125rem);
  font-weight: 600;
}

.empty-desc {
  color: var(--ink-muted);
  font-size: var(--mp-text-subbody, 0.8125rem);
  margin: 0;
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
  font-weight: 500;
}

.num {
  font-variant-numeric: tabular-nums;
}

.panel-fade-enter-active,
.panel-fade-leave-active {
  transition:
    opacity 0.16s ease,
    transform 0.16s ease;
}

.panel-fade-enter-from,
.panel-fade-leave-to {
  opacity: 0;
  transform: translateY(-6px);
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

  .tools-panel > select {
    max-inline-size: 7.5rem;
  }

  .dock-pill {
    border-radius: 18px;
    padding: 0.25rem 0.375rem;
  }

  .pager input[type='range'] {
    inline-size: clamp(2rem, 12vw, 5rem);
  }

  .tools-panel {
    inline-size: 100%;
    padding: 0.5rem 0.625rem;
    gap: 0.5rem;
  }
}

@media (max-width: 420px) {
  .dock-pill .divider,
  .pager input[type='range'] {
    display: none;
  }
}

@media (max-width: 380px) {
  .meta-count {
    display: none;
  }
}

@media (max-height: 520px) {
  .caption-pill {
    display: none;
  }
}

.modern-scene .cap-author {
  display: block;
  min-inline-size: 0;
}

.modern-scene .caption-pill {
  display: flex;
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
