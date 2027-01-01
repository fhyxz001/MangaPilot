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
import { loadAuthors, loadShelfPage, SHELF_PAGE_SIZE } from './catalog'
import { positions, startAt, preferences, persist, rememberReader, type ShelfMode } from './shelfState'
import ShelfIcon, { type ShelfIconName } from './ShelfIcon.vue'
import type { ShelfBookData, ShelfSource } from './types'

const MangaShelf3D = defineAsyncComponent(() => import('./MangaShelf3D.vue'))
const ModernBookstoreScene = defineAsyncComponent(() => import('./ModernBookstoreScene.vue'))
const BookPreview = defineAsyncComponent(() => import('./BookPreview.vue'))
const props = defineProps<{ initialSource?: ShelfSource; initialMode?: ShelfMode }>()
const emit = defineEmits<{ close: [] }>()
const router = useRouter()
const sources = { local: '本地', '115': '115 云', doujin: '同人志' } as const
const sourceIcons: Record<ShelfSource, ShelfIconName> = { local: 'local', '115': 'cloud', doujin: 'doujin' }
const modes = {
  gallery: '展廊',
  spine: '书脊',
  arc: '弧形',
  'modern-bookstore': '现代书店',
} as const
const modeIcons: Record<ShelfMode, ShelfIconName> = {
  gallery: 'gallery',
  spine: 'spine',
  arc: 'arc',
  'modern-bookstore': 'modern-bookstore',
}
const prefs = reactive(preferences())
if (props.initialSource) prefs.source = props.initialSource
if (props.initialMode) prefs.mode = props.initialMode
const state = reactive({ ...(positions.get(prefs.source) ?? startAt(prefs.source)) })
const root = ref<HTMLElement>()
const search = ref<HTMLInputElement>()
const query = ref(state.query)
const notice = ref('')
const panel = ref<'search' | 'settings' | null>(null)
const modern = computed(() => prefs.mode === 'modern-bookstore')
const touring = ref(false)
const hovered = shallowRef<ShelfBookData | null>(null)
const selected = shallowRef<ShelfBookData | null>(null)
const focusId = ref(state.focusId)
const pinIds = computed(() => new Set(prefs.pins.filter(book => book.source === prefs.source).map(book => book.id)))
const pinned = computed(() => prefs.pins.some(book => book.id === selected.value?.id))
const page = computed(() => state.page)
const books = shallowRef<ShelfBookData[]>([])
const authors = shallowRef<Awaited<ReturnType<typeof loadAuthors>>>([])
const total = ref(0)
const pages = computed(() => Math.max(1, Math.ceil(total.value / SHELF_PAGE_SIZE)))
const loading = ref(false)
const failed = ref(false)
const focused = computed(() => books.value.find(book => book.id === focusId.value))
const caption = computed(() => hovered.value ?? focused.value)
const themeLabel = computed(() =>
  modern.value ? (prefs.mood === 'obsidian' ? '暖光' : '日光') : prefs.mood === 'obsidian' ? '胡桃木' : '原木',
)
const themeAction = computed(() =>
  modern.value
    ? prefs.mood === 'alabaster'
      ? '切换暖光'
      : '切换日光'
    : prefs.mood === 'alabaster'
      ? '切换夜间胡桃木'
      : '切换日间原木',
)
const visibleMode = computed(() => {
  const mode = prefs.mode
  return mode === 'gallery' || mode === 'spine' || mode === 'arc' ? mode : null
})
let sequence = 0
let timer: ReturnType<typeof setInterval> | undefined
let searchTimer: ReturnType<typeof setTimeout> | undefined
let oldOverflow = ''
let previousFocus: HTMLElement | null = null
function remember() {
  positions.set(prefs.source, { ...state })
}
function save() {
  if (!persist(prefs, !!props.initialSource)) notice.value = '当前浏览器无法保存偏好，本次会话仍可使用。'
}
watch(prefs, save, { deep: true })
function resetFocus() {
  hovered.value = null
  selected.value = null
  focusId.value = ''
}
function center(book: ShelfBookData) {
  if (!selected.value) state.focusId = book.id
}
function focus(book: ShelfBookData) {
  focusId.value = book.id
  center(book)
}
async function load() {
  const token = ++sequence
  failed.value = false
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
    else state.focusId = ''
  } catch {
    if (token === sequence) failed.value = true
  } finally {
    if (token === sequence) loading.value = false
  }
}
function requestAuthors() {
  if (prefs.source === 'doujin' && !authors.value.length)
    void loadAuthors()
      .then(data => {
        authors.value = data
      })
      .catch(() => {
        notice.value = '作者列表暂不可用，仍可按书名搜索。'
      })
}
watch([() => prefs.source, () => state.page, () => state.query, () => state.author, () => state.sort], () => {
  resetFocus()
  void load()
  requestAuthors()
})
function switchSource(source: ShelfSource) {
  if (prefs.source === source) return
  clearTimeout(searchTimer)
  remember()
  prefs.source = source
  state.modernView = undefined
  Object.assign(state, positions.get(source) ?? startAt(source))
  query.value = state.query
  total.value = 0
  panel.value = null
  notice.value = ''
}
function setMode(mode: ShelfMode) {
  if (mode === prefs.mode) return
  selected.value = null
  hovered.value = null
  focusId.value = state.focusId
  prefs.mode = mode
}
function toggleMood() {
  prefs.mood = prefs.mood === 'alabaster' ? 'obsidian' : 'alabaster'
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
  notice.value = ''
  if (panel.value === 'search') applySearch()
  panel.value = panel.value === value ? null : value
  if (panel.value === 'search') void nextTick(() => search.value?.focus())
}
function select(book: ShelfBookData) {
  stopTour()
  panel.value = null
  hovered.value = null
  focus(book)
  selected.value = book
}
function step(dir: -1 | 1) {
  const index = books.value.findIndex(b => b.id === (selected.value?.id ?? focusId.value))
  const book = books.value[(index + dir + books.value.length) % books.value.length]
  if (book) select(book)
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
  if (e.isComposing) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopImmediatePropagation()
    if (touring.value) stopTour()
    else if (selected.value) selected.value = null
    else if (panel.value) togglePanel(panel.value)
    else emit('close')
    return
  }
  if (e.key === 'Tab') {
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
    e.target instanceof HTMLInputElement ||
    e.target instanceof HTMLSelectElement ||
    e.target instanceof HTMLTextAreaElement
  )
    return
  if (selected.value) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault()
      step(e.key === 'ArrowLeft' ? -1 : 1)
    }
    return
  }
  if (e.key === '/' && !e.ctrlKey && !e.metaKey) {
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
  previousFocus = document.activeElement as HTMLElement
  oldOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  root.value?.focus()
  window.addEventListener('keydown', onKey, true)
  void load()
  requestAuthors()
})
onBeforeUnmount(() => {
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
      :class="{ light: prefs.mood === 'alabaster', touring, 'modern-scene': modern }"
      role="dialog"
      aria-modal="true"
      aria-label="全屏 3D 书架"
      tabindex="-1"
    >
      <div class="shelf-shell" :inert="!!selected">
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
            v-else-if="modern"
            :books="books"
            :pin-ids="pinIds"
            :mood="prefs.mood"
            :quality="prefs.quality"
            :focus-id="focusId"
            :initial-view="state.modernView?.id === focusId ? state.modernView.view : undefined"
            :touring="touring"
            @remember-view="state.modernView = $event"
            @hover-change="hovered = $event"
            @select="select"
          />
          <MangaShelf3D
            v-else-if="visibleMode"
            :key="prefs.source"
            :layout-mode="visibleMode"
            :stage-mood="prefs.mood"
            :quality="prefs.quality"
            :focus-id="focusId"
            :books="books"
            :paused="!!selected || !!panel"
            @hover-change="hovered = $event"
            @center-change="center"
            @select="select"
          />
        </div>

        <!-- 极轻边缘暗角，使悬浮胶囊融入建筑书房光线 -->
        <div class="stage-vignette" aria-hidden="true" />

        <!-- 顶部悬浮胶囊栏 -->
        <div v-show="!touring" class="chrome-top">
          <header class="floating-row">
            <div class="pill-group">
              <button class="icon-btn" aria-label="退出书架" @click="emit('close')">
                <ShelfIcon name="back" :size="18" />
              </button>
              <span class="brand">{{ modern ? '现代书店' : '我的书架' }}</span>
              <span class="divider" aria-hidden="true" />
              <div class="source-switch" role="group" aria-label="书架来源">
                <button
                  v-for="(label, key) in sources"
                  :key="key"
                  :aria-pressed="prefs.source === key"
                  @click="switchSource(key)"
                >
                  <ShelfIcon :name="sourceIcons[key]" :size="14" />
                  <span>{{ label }}</span>
                </button>
              </div>
            </div>

            <div class="pill-group">
              <span class="theme-chip">{{ themeLabel }}</span>
              <button class="icon-btn" :title="themeAction" :aria-label="themeAction" @click="toggleMood">
                <ShelfIcon :name="prefs.mood === 'alabaster' ? 'moon' : 'sun'" :size="16" />
              </button>
              <button
                class="ghost-btn"
                title="搜索书架 (/)"
                :aria-pressed="panel === 'search' || !!state.query"
                @click="togglePanel('search')"
              >
                <ShelfIcon name="search" :size="15" />
                <span class="btn-label">搜索</span>
              </button>
              <button
                class="ghost-btn"
                aria-label="书架设置"
                :aria-pressed="panel === 'settings'"
                @click="togglePanel('settings')"
              >
                <ShelfIcon name="settings" :size="15" />
                <span class="btn-label">设置</span>
              </button>
            </div>
          </header>

          <!-- 紧凑元信息悬浮微胶囊：常驻显示数量、作者与排序筛选 -->
          <section class="meta-bar">
            <div class="meta-pill">
              <span class="meta-count num"
                >{{ sources[prefs.source] }} · {{ total }} {{ prefs.source === 'doujin' ? '本' : '部' }}</span
              >
              <button v-if="state.query" class="term" @click="resetQuery">
                <span>{{ state.query }}</span>
                <ShelfIcon name="close" :size="12" />
              </button>
              <span class="divider-sm" aria-hidden="true" />
              <select
                v-if="prefs.source === 'doujin'"
                v-model="state.author"
                aria-label="筛选同人志作者"
                @change="state.page = 1"
              >
                <option value="">全部作者 · {{ authors.reduce((sum, g) => sum + g.count, 0) }} 本</option>
                <option v-for="group in authors" :key="group.author" :value="group.author">
                  {{ group.author }} · {{ group.count }}
                </option>
              </select>
              <select v-model="state.sort" aria-label="排序" @change="state.page = 1">
                <option value="updated">{{ prefs.source === 'doujin' ? '最近入库' : '最近更新' }}</option>
                <option value="title">按书名</option>
              </select>
            </div>
          </section>

          <!-- 按需展开的搜索 / 设置悬浮面板 -->
          <Transition name="panel-fade">
            <section v-if="panel === 'search'" class="tools-panel">
              <form @submit.prevent="togglePanel('search')">
                <ShelfIcon name="search" :size="15" class="search-prefix" />
                <input
                  ref="search"
                  v-model="query"
                  type="search"
                  :placeholder="`在${sources[prefs.source]}书架搜索`"
                  aria-label="在书架内搜索"
                  @input="scheduleSearch"
                />
                <button class="primary-btn compact">查找</button>
              </form>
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
              <label class="field-item">
                <span>书房</span>
                <select v-model="prefs.mood">
                  <option value="alabaster">{{ modern ? '日光' : '日间原木' }}</option>
                  <option value="obsidian">{{ modern ? '暖光' : '夜间胡桃木' }}</option>
                </select>
              </label>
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
              <button class="primary-btn compact" @click="panel = null">完成</button>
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
          <div class="caption-pill" aria-live="polite">
            <template v-if="notice">
              <span>{{ notice }}</span>
            </template>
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
            <template v-else>
              <ShelfIcon name="swipe" :size="13" />
              <span>{{
                modern ? '拖动切换视角 · 点选漫画' : prefs.instant ? '点选直接阅读' : '点选取书 · 拖动浏览'
              }}</span>
            </template>
          </div>

          <footer v-show="!touring" class="dock-pill">
            <div class="modes" role="group" aria-label="书架模式">
              <button v-for="(label, key) in modes" :key="key" :aria-pressed="key === prefs.mode" @click="setMode(key)">
                <ShelfIcon :name="modeIcons[key]" :size="14" />
                <span>{{ label }}</span>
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
          :book="selected"
          :mood="prefs.mood"
          :pinned="pinned"
          :instant="prefs.instant"
          @pin="togglePin"
          @navigate="navigate"
          @close="selected = null"
          @step="step"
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

.floating-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.625rem;
  flex-wrap: wrap;
}

.pill-group,
.meta-pill,
.tools-panel,
.caption-pill,
.dock-pill,
.stop-pill {
  pointer-events: auto;
  background: var(--glass);
  border: 1px solid var(--line);
  box-shadow: var(--shadow);
  backdrop-filter: blur(18px) saturate(1.18);
  -webkit-backdrop-filter: blur(18px) saturate(1.18);
}

.pill-group {
  display: flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.25rem;
  border-radius: 999px;
}

.brand {
  font-family: Georgia, 'Songti SC', 'Noto Serif SC', serif;
  font-size: var(--mp-text-title, 1rem);
  font-weight: 600;
  letter-spacing: 0.14em;
  padding-inline: 0.375rem 0.625rem;
  white-space: nowrap;
}

.theme-chip {
  font-size: var(--mp-text-caption, 0.75rem);
  color: var(--ink-muted);
  padding-inline: 0.625rem 0.25rem;
  white-space: nowrap;
}

.divider {
  inline-size: 1px;
  block-size: 1.125rem;
  background: var(--line);
  margin-inline: 0.125rem;
  flex: none;
}

.divider-sm {
  inline-size: 1px;
  block-size: 0.875rem;
  background: var(--line);
  flex: none;
}

.source-switch,
.modes {
  display: flex;
  align-items: center;
  gap: 0.125rem;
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

.source-switch button,
.modes button,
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

.source-switch button:hover,
.modes button:hover,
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

.meta-bar {
  display: flex;
  align-items: center;
}

.meta-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
  padding: 0.25rem 0.625rem 0.25rem 0.875rem;
  border-radius: 999px;
  font-size: var(--mp-text-caption, 0.75rem);
  max-inline-size: 100%;
}

.meta-count {
  color: var(--ink-muted);
  white-space: nowrap;
}

.meta-pill select {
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

.modes {
  max-inline-size: 100%;
  overflow-x: auto;
  scrollbar-width: thin;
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
  .brand,
  .theme-chip,
  .btn-label,
  .cap-author {
    display: none;
  }

  .chrome-top,
  .chrome-bottom {
    inset-inline: 0.5rem;
    gap: 0.375rem;
  }

  .source-switch button,
  .modes button,
  .ghost-btn,
  .primary-btn {
    min-block-size: 2rem;
    padding-inline: 0.5rem;
    font-size: var(--mp-text-caption, 0.75rem);
  }

  .modes button {
    gap: 0.25rem;
    padding-inline: clamp(0.18rem, 1vw, 0.5rem);
  }

  .meta-pill select {
    max-inline-size: 7.5rem;
  }

  .dock-pill {
    inline-size: 100%;
    border-radius: 18px;
    padding: 0.25rem 0.375rem;
  }

  .dock-pill .divider {
    display: none;
  }

  .modes {
    inline-size: 100%;
    justify-content: space-between;
  }

  .pager {
    inline-size: 100%;
    justify-content: center;
  }

  .pager input[type='range'] {
    flex: 1;
  }

  .tools-panel {
    inline-size: 100%;
    padding: 0.5rem 0.625rem;
    gap: 0.5rem;
  }
}

@media (max-width: 540px) {
  .modes button span,
  .source-switch button span {
    font-size: var(--mp-text-micro, 0.6875rem);
  }
  .modes button :deep(.shelf-icon) {
    display: none;
  }
}

@media (max-height: 520px) {
  .caption-pill,
  .meta-bar {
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
  .panel-fade-enter-active,
  .panel-fade-leave-active,
  button {
    transition: none;
  }
}
</style>
