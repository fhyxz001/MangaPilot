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
import type { ShelfBookData, ShelfSource } from './types'

const MangaShelf3D = defineAsyncComponent(() => import('./MangaShelf3D.vue'))
const CabinetRoom = defineAsyncComponent(() => import('./CabinetRoom.vue'))
const BookPreview = defineAsyncComponent(() => import('./BookPreview.vue'))
const props = defineProps<{ initialSource?: ShelfSource; initialMode?: ShelfMode }>()
const emit = defineEmits<{ close: [] }>()
const router = useRouter()
const sources = { local: '本地', '115': '115 云', doujin: '同人志' }
const modes = { room: '藏书室', gallery: '展廊', spine: '书脊', arc: '弧形', featured: '精选展柜' } as const
const prefs = reactive(preferences())
if (props.initialSource) prefs.source = props.initialSource
if (props.initialMode) prefs.mode = props.initialMode
const state = reactive({ ...(positions.get(prefs.source) ?? startAt(prefs.source)) })
const root = ref<HTMLElement>()
const search = ref<HTMLInputElement>()
const query = ref(state.query)
const notice = ref('')
const panel = ref<'search' | 'settings' | null>(null)
const featured = computed(() => prefs.mode === 'featured')
const arranging = ref(false)
const touring = ref(false)
const hovered = shallowRef<ShelfBookData | null>(null)
const selected = shallowRef<ShelfBookData | null>(null)
const focusId = ref(state.focusId)
const allPins = computed(() => prefs.pins.filter(book => book.source === prefs.source))
const pinned = computed(() => prefs.pins.some(book => book.id === selected.value?.id))
const pinPage = ref(1)
const page = computed(() => (featured.value ? pinPage.value : state.page))
const rows = shallowRef<ShelfBookData[]>([])
const books = computed(() =>
  featured.value
    ? allPins.value.slice((pinPage.value - 1) * SHELF_PAGE_SIZE, pinPage.value * SHELF_PAGE_SIZE)
    : rows.value,
)
const authors = shallowRef<Awaited<ReturnType<typeof loadAuthors>>>([])
const count = ref(0)
const total = computed(() => (featured.value ? allPins.value.length : count.value))
const pages = computed(() => Math.max(1, Math.ceil(total.value / SHELF_PAGE_SIZE)))
const loading = ref(false)
const failed = ref(false)
const focused = computed(() => books.value.find(book => book.id === focusId.value))
const caption = computed(() => hovered.value ?? focused.value)
const themeLabel = computed(() => (prefs.mood === 'obsidian' ? '胡桃木' : '原木'))
const visibleMode = computed(() => (prefs.mode === 'room' || prefs.mode === 'featured' ? null : prefs.mode))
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
  if (!featured.value && !selected.value) state.focusId = book.id
}
function focus(book: ShelfBookData) {
  focusId.value = book.id
  center(book)
}
async function load() {
  const token = ++sequence
  failed.value = false
  if (featured.value) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const result = await loadShelfPage({ source: prefs.source, ...state })
    if (token !== sequence) return
    count.value = result.total
    if (state.page > pages.value) {
      state.page = pages.value
      return
    }
    rows.value = result.books
    const found = rows.value.find(book => book.id === state.focusId)
    if (found) focus(found)
    else if (state.query && rows.value[0]) focus(rows.value[0])
    else state.focusId = ''
    // 刷新本页已陈列书籍的封面与进度，不改变手动排序。
    if (prefs.pins.length) prefs.pins = prefs.pins.map(pin => rows.value.find(b => b.id === pin.id) ?? pin)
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
watch([() => prefs.source, () => state.page, () => state.query, () => state.author, () => state.sort, featured], () => {
  resetFocus()
  void load()
  requestAuthors()
})
function switchSource(source: ShelfSource) {
  if (prefs.source === source) return
  clearTimeout(searchTimer)
  remember()
  prefs.source = source
  Object.assign(state, positions.get(source) ?? startAt(source))
  query.value = state.query
  count.value = 0
  pinPage.value = 1
  arranging.value = false
  panel.value = null
  notice.value = ''
}
function setMode(mode: ShelfMode) {
  if (mode === prefs.mode) return
  selected.value = null
  hovered.value = null
  arranging.value = false
  focusId.value = mode === 'featured' ? focusId.value : state.focusId
  prefs.mode = mode
  if (featured.value) pinPage.value = 1
}
function go(target: number) {
  const next = Math.min(pages.value, Math.max(1, target))
  if (next === page.value) return
  resetFocus()
  if (featured.value) pinPage.value = next
  else {
    state.focusId = ''
    state.page = next
  }
}
function applySearch() {
  clearTimeout(searchTimer)
  if (featured.value) setMode('room')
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
function browseForPins() {
  prefs.instant = false
  setMode('room')
}
function togglePanel(value: 'search' | 'settings') {
  notice.value = ''
  if (panel.value === 'search') applySearch()
  panel.value = panel.value === value ? null : value
  if (panel.value === 'search') void nextTick(() => search.value?.focus())
}
function select(book: ShelfBookData) {
  if (arranging.value) return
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
    if (featured.value) {
      resetFocus()
      pinPage.value = Math.min(pinPage.value, pages.value)
      arranging.value = false
    }
  } else prefs.pins.push(book)
}
function move(from: number, to: number) {
  if (!arranging.value || !books.value[from] || !books.value[to]) return
  const sorted = allPins.value.slice(),
    base = (pinPage.value - 1) * SHELF_PAGE_SIZE
  sorted.splice(base + to, 0, ...sorted.splice(base + from, 1))
  let i = 0
  prefs.pins = prefs.pins.map(book => (book.source === prefs.source ? sorted[i++] : book))
}
function stopTour() {
  clearInterval(timer)
  touring.value = false
}
function tour() {
  panel.value = null
  arranging.value = false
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
    else if (arranging.value) arranging.value = false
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
      :class="{ light: prefs.mood === 'alabaster', touring }"
      role="dialog"
      aria-modal="true"
      aria-label="全屏 3D 书架"
      tabindex="-1"
    >
      <div class="shelf-shell" :inert="!!selected">
        <header v-show="!touring">
          <button class="icon" aria-label="退出书架" @click="emit('close')">←</button>
          <strong class="brand">我的藏书室</strong>
          <div class="source-switch">
            <button
              v-for="(label, key) in sources"
              :key="key"
              :aria-pressed="prefs.source === key"
              @click="switchSource(key)"
            >
              {{ label }}
            </button>
          </div>
          <div class="spacer" />
          <button
            title="搜索书架 (/)"
            :aria-pressed="panel === 'search' || !!state.query"
            @click="togglePanel('search')"
          >
            搜索
          </button>
          <button aria-label="书架设置" :aria-pressed="panel === 'settings'" @click="togglePanel('settings')">
            设置
          </button>
        </header>
        <section v-if="panel === 'search'" class="tools">
          <form @submit.prevent="togglePanel('search')">
            <input
              ref="search"
              v-model="query"
              type="search"
              :placeholder="`在${sources[prefs.source]}书架搜索`"
              aria-label="在书架内搜索"
              @input="scheduleSearch"
            /><button>查找</button>
          </form>
          <button v-if="state.query || state.author" @click="clearFilters">清空</button>
          <button @click="navigate({ path: '/resource', query: { keyword: query.trim() || undefined } })">
            搜外部资源 ↗
          </button>
        </section>
        <section v-if="panel === 'settings'" class="tools">
          <label
            >书房<select v-model="prefs.mood">
              <option value="alabaster">日间原木</option>
              <option value="obsidian">夜间胡桃木</option>
            </select></label
          >
          <label
            >画质<select v-model="prefs.quality">
              <option value="low">节能</option>
              <option value="standard">标准</option>
              <option value="high">高画质</option>
            </select></label
          >
          <label><input v-model="prefs.instant" type="checkbox" />单击直接阅读</label>
          <button v-if="books.length && !failed" @click="tour">自动展示</button>
          <button @click="panel = null">完成</button>
        </section>
        <section v-if="!touring" class="meta">
          <span
            >{{ featured ? '本机精选' : sources[prefs.source] }} · {{ total }}
            {{ prefs.source === 'doujin' ? '本' : '部' }}</span
          >
          <button v-if="state.query && !featured" class="term" @click="resetQuery">{{ state.query }} ×</button>
          <template v-if="!featured">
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
          </template>
          <button v-else-if="books.length > 1" :aria-pressed="arranging" @click="arranging = !arranging">
            {{ arranging ? '完成整理' : '调整陈列' }}
          </button>
          <span class="spacer" /><span class="theme">{{ themeLabel }}</span>
        </section>
        <div class="stage">
          <div v-if="loading || failed || !books.length" class="empty" role="status">
            <strong>{{
              loading
                ? '正在打开书架…'
                : failed
                  ? '书架加载失败'
                  : featured
                    ? '还没有精选漫画'
                    : state.query || state.author
                      ? '没有匹配的作品'
                      : total
                        ? '本页暂无可阅读文件'
                        : '书架暂无漫画'
            }}</strong>
            <button v-if="failed" @click="load">重试</button>
            <template v-else-if="!loading">
              <template v-if="featured"
                ><p>取出喜欢的书，选择「加入精选」即可陈列。</p>
                <button @click="browseForPins">去挑选</button></template
              >
              <button v-else-if="state.query || state.author" @click="clearFilters">清空筛选</button>
              <button
                v-else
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
          <CabinetRoom
            v-else
            :books="books"
            :featured="featured"
            :mood="prefs.mood"
            :quality="prefs.quality"
            :focus-id="focusId"
            :arranging="arranging"
            @select="select"
            @move="move"
            @hover-change="hovered = $event"
          />
          <button v-if="touring" class="stop" @click="stopTour">结束展示</button>
        </div>
        <div class="caption" aria-live="polite">
          {{
            notice ||
            (arranging
              ? '拖动书籍，或依次点选两本书调整位置'
              : caption
                ? `${caption.title} · ${caption.volumeLabel}`
                : prefs.instant
                  ? '点选直接阅读'
                  : '点选取书 · 拖动浏览')
          }}
        </div>
        <footer v-show="!touring">
          <div class="modes" role="group" aria-label="书架模式">
            <button v-for="(label, key) in modes" :key="key" :aria-pressed="key === prefs.mode" @click="setMode(key)">
              {{ label }}
            </button>
          </div>
          <div v-if="pages > 1" class="pager">
            <button aria-label="上一页" :disabled="page === 1" @click="go(page - 1)">‹</button
            ><input
              type="range"
              min="1"
              :max="pages"
              :value="page"
              aria-label="跳转页码"
              @change="go(Number(($event.target as HTMLInputElement).value))"
            /><span>{{ page }}/{{ pages }}</span
            ><button aria-label="下一页" :disabled="page === pages" @click="go(page + 1)">›</button>
          </div>
        </footer>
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
  --paper: #201914;
  --ink: #f9ecd9;
  --tint: #eac18e;
  --soft: #ffffff10;
  --line: #ffffff22;
  position: fixed;
  inset: 0;
  z-index: 2600;
  isolation: isolate;
  outline: none;
  background: var(--paper);
  color: var(--ink);
  color-scheme: dark;
  font-size: 14px;
}
.light {
  --paper: #f4ede1;
  --ink: #37261a;
  --tint: #814723;
  --soft: #7a441210;
  --line: #62330929;
  color-scheme: light;
}
.shelf-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: max(10px, env(safe-area-inset-top)) max(12px, env(safe-area-inset-right))
    max(10px, env(safe-area-inset-bottom)) max(12px, env(safe-area-inset-left));
  gap: 6px;
}
header,
footer,
.meta,
.tools,
.source-switch,
.modes,
.pager,
label,
form {
  display: flex;
  align-items: center;
  gap: 6px;
}
header,
footer,
.meta,
.tools {
  flex-wrap: wrap;
}
header,
.meta,
footer {
  padding-inline: clamp(0px, 2vw, 40px);
}
.brand {
  font: bold 21px serif;
  letter-spacing: 2px;
  margin-inline: 6px 20px;
}
.spacer {
  flex: 1;
}
.source-switch,
.modes,
.tools {
  background: var(--soft);
  border-radius: 14px;
  padding: 3px;
}
button,
select,
input[type='search'] {
  background: transparent;
  border-radius: 10px;
  color: inherit;
  min-height: 38px;
  padding: 6px 13px;
  font: inherit;
  cursor: pointer;
  white-space: nowrap;
}
button:hover,
select:hover {
  background: var(--soft);
}
button[aria-pressed='true'],
.empty button {
  background: var(--tint);
  color: var(--paper);
  font-weight: 600;
}
button:focus-visible,
select:focus-visible,
input:focus-visible {
  outline: 2px solid var(--tint);
  outline-offset: 1px;
}
button:disabled {
  opacity: 0.38;
  cursor: default;
}
button.icon,
.pager button {
  font-size: 21px;
  line-height: 1;
}
select {
  appearance: auto;
  max-width: 180px;
  padding-inline: 6px;
}
option {
  background: var(--paper);
  color: var(--ink);
}
.tools {
  padding: 10px 16px;
  justify-content: center;
  gap: 12px;
}
.tools select,
input[type='search'] {
  border: 1px solid var(--line);
}
input {
  accent-color: var(--tint);
}
input[type='search'] {
  flex: 1;
  min-width: 0;
  cursor: text;
}
form {
  flex: 1;
  max-width: 580px;
  min-width: 200px;
}
.meta {
  font-size: 13px;
  gap: 4px 12px;
}
.meta select,
.meta button {
  min-height: 32px;
}
.term {
  max-width: 35vw;
  overflow: hidden;
  text-overflow: ellipsis;
}
.theme {
  opacity: 0.65;
}
.stage {
  position: relative;
  isolation: isolate;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: 14px;
}
.empty {
  display: grid;
  place-content: center;
  justify-items: center;
  text-align: center;
  gap: 16px;
  height: 100%;
}
.empty strong {
  font-size: 20px;
}
.caption {
  font-size: 13px;
  text-align: center;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  opacity: 0.8;
  min-height: 20px;
}
footer {
  justify-content: center;
  gap: 10px 26px;
}
.pager {
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.pager input {
  width: clamp(80px, 15vw, 300px);
}
.stop {
  position: absolute;
  right: 12px;
  top: 10px;
  background: var(--paper);
  z-index: 3;
}
.stop:hover {
  background: var(--paper);
}
@media (max-width: 720px) {
  .brand,
  .theme {
    display: none;
  }
  .shelf-shell {
    gap: 3px;
    padding-inline: 6px;
  }
  .global-shelf-overlay {
    font-size: 13px;
  }
  header,
  .source-switch,
  .modes {
    gap: 1px;
  }
  button {
    padding-inline: 8px;
  }
  .tools {
    padding: 6px;
    gap: 5px;
  }
  .meta {
    gap: 4px;
    padding-inline: 6px;
  }
  .meta select {
    max-width: 115px;
  }
  .modes {
    width: 100%;
    justify-content: space-evenly;
  }
  .pager {
    width: 100%;
    justify-content: center;
  }
  .pager input {
    flex: 1;
  }
  footer {
    gap: 2px;
  }
  .caption {
    font-size: 12px;
  }
  .modes button {
    padding-inline: 5px;
  }
}
@media (max-height: 530px) {
  .brand,
  .theme,
  .caption {
    display: none;
  }
  .shelf-shell {
    gap: 1px;
    padding-block: 3px;
  }
  .meta {
    position: absolute;
    z-index: 2;
    top: 49px;
    left: 12px;
    background: var(--paper);
    border-radius: 10px;
  }
  .tools {
    z-index: 4;
    background: var(--paper);
  }
  button {
    min-height: 32px;
    padding: 4px 7px;
  }
  footer {
    flex-wrap: nowrap;
  }
  .pager {
    width: auto;
  }
  .modes {
    width: auto;
  }
}
</style>
