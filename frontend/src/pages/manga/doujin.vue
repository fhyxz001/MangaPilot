<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { doujinApi, type ScanStatus, type ShelfGroups } from '@/api/doujin'
import { useEhTags } from '@/api/doujinEh'
import { exactTag, toWork, type Work } from '@/components/manga/doujin'
import DoujinOrganizer from '@/components/manga/DoujinOrganizer.vue'
import DoujinEhQueue from '@/components/manga/DoujinEhQueue.vue'
import CoverSizeControl from '@/components/manga/CoverSizeControl.vue'
import MangaCoverCard from '@/components/manga/MangaCoverCard.vue'
import ShelfGrid from '@/components/manga/ShelfGrid.vue'
import ShelfPager from '@/components/manga/ShelfPager.vue'
import { mapWorkToShelfBook, type ShelfBookData } from '@/components/manga3d/types'
import { findNearestScrollTarget } from '@/utils/scrollTarget'

const MangaShelf3D = defineAsyncComponent(() => import('@/components/manga3d/MangaShelf3D.vue'))
const route = useRoute()
const router = useRouter()
const { formatTag } = useEhTags()
const key = 'mp-doujin-author-v2'
/** 打开详情会卸载本页，返回原历史条目时据此恢复筛选、页码和滚动位置。 */
interface ReturnPosition {
  page: number
  top: number
  author: string
  query: string
  state: string
  favorite: boolean
  sort: string
  flat: boolean
}
const returned = takeReturnPosition()
let restoreTop = returned?.top
const author = ref(returned?.author ?? recall())
const flat = ref(returned?.flat ?? !author.value)
const scanning = ref(false)
const scanError = ref('')
const report = ref<ScanStatus>()
let timer: ReturnType<typeof setTimeout> | undefined
let debounce: ReturnType<typeof setTimeout> | undefined
const initialQuery = returned?.query ?? (typeof route.query.q === 'string' ? route.query.q : '')
const input = ref(initialQuery)
const query = ref(initialQuery)
const showReport = ref(false)
const showSyntax = ref(false)
const sort = ref(returned?.sort ?? 'created')
const state = ref(returned?.state ?? '')
const favorite = ref(returned?.favorite ?? false)
const sortOptions = [
  { title: '入库时间', value: 'created' },
  { title: '标题', value: 'title' },
  { title: '页数', value: 'pages' },
  { title: '评分', value: 'rating' },
  { title: '最近阅读', value: 'recent' },
]
const states = [
  { title: '全部状态', value: '' },
  { title: '未读', value: 'is:unread' },
  { title: '已读', value: 'is:read' },
  { title: '待刮削', value: 'status:non-tag' },
  { title: '已刮削', value: 'status:tagged' },
  { title: '刮削失败', value: 'status:tag-failed' },
  { title: '页数不符', value: 'status:pageDiff' },
]
const labels = Object.fromEntries(
  states.filter(s => s.value.startsWith('status:')).map(s => [s.value.slice(7), s.title]),
)
const base = computed(() =>
  [query.value.trim(), state.value, favorite.value ? 'is:favorite' : ''].filter(Boolean).join(' '),
)
const predicate = computed(() =>
  [base.value, author.value ? exactTag('author', author.value) : ''].filter(Boolean).join(' '),
)
const visible = shallowRef<Work[]>([])
const authors = shallowRef<{ author: string; count: number }[]>([])
const groups = shallowRef<ShelfGroups>({ collections: [], filters: [] })
const loading = ref(false)
const failed = ref(false)
const hovered = ref('')
const checked = ref<number[]>([])
const page = ref(returned?.page ?? 1)
const pageSize = 24
const total = ref(0)
const pages = computed(() => Math.ceil(total.value / pageSize))
const stage = ref<HTMLElement>()
/** 当前书目对应的查询。换页或换筛选失败时清掉旧书，避免与页码不符。 */
let shownQuery = ''
const books = computed(() => visible.value.map(mapWorkToShelfBook))
let disposed = false
let generation = 0
let authorRequest = 0
let groupRequest = 0
function recall() {
  try {
    return localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}
function takeReturnPosition(): ReturnPosition | undefined {
  const entry = window.history.state
  const position = entry?.mpDoujinPosition
  if (!position || !Number.isSafeInteger(position.page) || position.page < 1 || !Number.isFinite(position.top)) return
  window.history.replaceState({ ...entry, mpDoujinPosition: null }, '')
  return position
}
function saveReturnPosition() {
  const target = findNearestScrollTarget(stage.value ?? null)
  const position: ReturnPosition = {
    page: page.value,
    top: target instanceof HTMLElement ? target.scrollTop : window.scrollY,
    author: author.value,
    query: query.value,
    state: state.value,
    favorite: favorite.value,
    sort: sort.value,
    flat: flat.value,
  }
  window.history.replaceState({ ...window.history.state, mpDoujinPosition: position }, '')
}
function chooseAuthor(value: string) {
  author.value = value
  flat.value = !value
  try {
    localStorage.setItem(key, value)
  } catch {
    /* 隐私模式下仅当前页面生效 */
  }
}
function search(value: string) {
  clearTimeout(debounce)
  input.value = query.value = value
  favorite.value = false
  state.value = ''
  chooseAuthor('')
  page.value = 1
}
function type(value: string | null) {
  clearTimeout(debounce)
  input.value = value ?? ''
  debounce = setTimeout(() => {
    query.value = input.value
    chooseAuthor('')
  }, 250)
}
/** 筛选或排序变化先同步回到第 1 页，与翻页合并成一次请求；旧响应不覆盖新结果。 */
watch(
  [predicate, sort],
  () => {
    page.value = 1
  },
  { flush: 'sync' },
)
watch([predicate, sort, page], () => {
  restoreTop = undefined
  scrollToListTop()
  void load()
})
watch(base, () => void loadAuthors())
watch(books, () => {
  hovered.value = ''
})
/** 只在列表顶部已滚出视口时回卷，避免把上方的搜索框推走。80px 与侧栏的吸顶距离一致。 */
function scrollToListTop() {
  const list = stage.value
  if (list && list.getBoundingClientRect().top < 80) list.scrollIntoView?.({ block: 'start' })
}
async function load() {
  const request = ++generation
  const requested = JSON.stringify([predicate.value, sort.value, page.value])
  loading.value = true
  failed.value = false
  try {
    const result = await doujinApi.listItems(page.value, predicate.value, sort.value, pageSize)
    if (request !== generation || disposed) return
    total.value = result.total
    // 删除或重新扫描后页码可能越界，改到最后一页并由侦听器重新请求。
    const lastPage = Math.max(1, pages.value)
    if (page.value > lastPage) {
      page.value = lastPage
      return
    }
    visible.value = result.items.map(item => toWork(item)).filter((item): item is Work => !!item)
    shownQuery = requested
  } catch {
    if (request !== generation) return
    failed.value = true
    if (shownQuery !== requested) visible.value = []
  } finally {
    if (request === generation) loading.value = false
  }
  if (restoreTop === undefined || failed.value) return
  const top = restoreTop
  restoreTop = undefined
  await nextTick()
  if (request === generation) findNearestScrollTarget(stage.value ?? null).scrollTo({ top, behavior: 'instant' })
}
async function loadAuthors() {
  const request = ++authorRequest
  try {
    const result = await doujinApi.authors(base.value)
    if (request === authorRequest) authors.value = result.authors
  } catch {
    if (request === authorRequest) authors.value = []
  }
}
function replaceGroups(next: ShelfGroups) {
  groupRequest++
  groups.value = next
  if (/^collection:\d+$/.test(query.value)) {
    if (next.collections.some(c => query.value === `collection:${c.id}`)) {
      void load()
      void loadAuthors()
    } else search('')
  }
}
function refresh() {
  void load()
  void loadAuthors()
  const request = ++groupRequest
  void doujinApi
    .groups()
    .then(next => {
      if (request === groupRequest) groups.value = next
    })
    .catch(() => {
      /* 分组失败不影响书架 */
    })
}
/** 只轮询内置同人志模块，离开页面时停止；重新打开时接续未完成的扫描。 */
async function scan(start = false) {
  const wasRunning = scanning.value
  scanning.value = true
  scanError.value = ''
  try {
    if (start) await doujinApi.scan()
    const status = await doujinApi.status()
    if (disposed) return
    scanning.value = status.running
    if (status.running) {
      timer = setTimeout(() => void scan(), 1500)
      return
    }
    report.value = status
    scanError.value = status.error || ''
    if (start || wasRunning) refresh()
  } catch {
    scanning.value = false
    scanError.value = '同人志扫描请求失败，请检查 MangaPilot 服务及镜像版本。'
  }
}
onMounted(() => {
  refresh()
  void scan()
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(timer)
  clearTimeout(debounce)
  generation++
  authorRequest++
  groupRequest++
})
function detailRoute(work: Work) {
  return { path: '/manga/doujin/detail', query: { id: String(work.id) } }
}
/** 3D 书架没有链接可点，由选中事件跳转；平铺卡片直接使用同一目标的链接。 */
function openDetail(work: Work) {
  saveReturnPosition()
  void router.push(detailRoute(work))
}
/** 已读由角标表示。标为未读后页码为 1，因此从第 2 页起才算在读，与详情页一致。 */
function readingProgress(work: Work) {
  const current = work.page ?? 0
  if (work.finished || !work.page_count || current <= 1) return null
  const percent = Math.min(99, Math.max(1, Math.round((100 * current) / work.page_count)))
  return { label: `读至 ${current}/${work.page_count} 页`, percent }
}
function metaText(work: Work) {
  return [work.page_count ? `${work.page_count} 页` : '', labels[work.scrape_status ?? '']].filter(Boolean).join(' · ')
}
function selectBook(book: ShelfBookData, index: number) {
  if (books.value[index]?.id === book.id && visible.value[index]) openDetail(visible.value[index])
}
function hover(book: ShelfBookData | null) {
  hovered.value = book?.title ?? ''
}
</script>

<template>
  <section class="doujin">
    <header class="toolbar">
      <h1>同人志</h1>
      <VTextField
        :model-value="input"
        @update:model-value="type"
        label="搜索作者、作品或标签"
        placeholder='artist:"作者"$ pages:>20 -排除'
        prepend-inner-icon="mdi-magnify"
        density="compact"
        variant="outlined"
        hide-details
        clearable
      />
      <VBtn
        :loading="scanning"
        :disabled="loading"
        variant="tonal"
        prepend-icon="mdi-folder-sync-outline"
        @click="scan(true)"
        >扫描同人志</VBtn
      >
      <DoujinEhQueue :selected-ids="checked" @refresh="refresh" />
      <DoujinOrganizer
        :groups="groups"
        :ids="checked"
        :query="predicate"
        @groups="replaceGroups"
        @clear="checked = []"
        @search="search"
        @refresh="refresh"
      />
      <VBtn prepend-icon="mdi-cloud-outline" variant="tonal" to="/manga/115">115 网盘</VBtn>
      <VBtn icon="mdi-refresh" aria-label="刷新索引" variant="text" :loading="loading" @click="refresh" />
    </header>
    <VAlert v-if="scanError" type="warning" variant="tonal">{{ scanError }}</VAlert>
    <div class="d-flex flex-wrap gap-2 mb-2">
      <VBtn
        v-if="report?.skipped_count || report?.corrupt"
        size="small"
        variant="text"
        :aria-expanded="showReport"
        @click="showReport = !showReport"
      >
        扫描 {{ report.scanned }} 本 · 损坏 {{ report.corrupt || 0 }} 本 · 跳过 {{ report.skipped_count || 0 }} 项
      </VBtn>
      <VBtn size="small" variant="text" :aria-expanded="showSyntax" @click="showSyntax = !showSyntax">搜索语法</VBtn>
    </div>
    <VExpandTransition>
      <div v-if="showReport && (report?.skipped_count || report?.corrupt)" class="text-caption mb-2">
        <p v-for="(skip, i) in report.skipped" :key="i">{{ skip.path }} · {{ skip.reason }}</p>
        <p v-if="(report.skipped_count ?? 0) > (report.skipped?.length ?? 0)">
          仅展示前 {{ report.skipped?.length }} 项。
        </p>
      </div>
    </VExpandTransition>
    <VExpandTransition>
      <p v-if="showSyntax" class="text-caption text-medium-emphasis mb-2">
        空格组合条件，例如 artist:"作者"$ parody:原作 -排除 "精确短语" pages:&gt;20 is:unread。末尾 $ 精确匹配标签；可用
        is:read、is:favorite。
      </p>
    </VExpandTransition>
    <div class="library">
      <aside>
        <nav aria-label="作者与分类">
          <button type="button" :aria-pressed="!author && !query" @click="search('')">全部作品</button>
          <button
            v-for="c in groups.collections"
            :key="`c${c.id}`"
            type="button"
            :aria-pressed="query === `collection:${c.id}`"
            @click="search(`collection:${c.id}`)"
          >
            <span>合集 · {{ c.name }}</span
            ><small>{{ c.ids.length }}</small>
          </button>
          <button
            v-for="f in groups.filters"
            :key="`f${f.id}`"
            type="button"
            :aria-pressed="query === f.q"
            @click="search(f.q)"
          >
            筛选 · {{ f.name }}
          </button>
          <strong>作者 · {{ authors.length }}</strong>
          <button
            v-for="g in authors"
            :key="`a${g.author}`"
            type="button"
            :data-author="g.author"
            :aria-pressed="g.author === author"
            @click="chooseAuthor(g.author)"
          >
            <span>{{ g.author }}</span
            ><small>{{ g.count }}</small>
          </button>
        </nav>
      </aside>
      <main ref="stage" class="stage">
        <div class="toolbar">
          <VSelect v-model="state" label="筛选" :items="states" variant="outlined" density="compact" hide-details />
          <VSelect v-model="sort" label="排序" :items="sortOptions" variant="outlined" density="compact" hide-details />
          <VBtn
            :aria-pressed="favorite"
            :color="favorite ? 'primary' : undefined"
            :prepend-icon="favorite ? 'mdi-heart' : 'mdi-heart-outline'"
            variant="tonal"
            @click="favorite = !favorite"
            >只看收藏</VBtn
          >
          <VBtn :prepend-icon="flat ? 'mdi-bookshelf' : 'mdi-view-grid-outline'" variant="text" @click="flat = !flat">{{
            flat ? '3D 书架' : '平铺视图'
          }}</VBtn>
        </div>
        <div class="caption">
          <h2>{{ author || (base ? '筛选结果' : '全部作品') }} · {{ total }} 本</h2>
          <CoverSizeControl v-if="flat && visible.length" />
          <VBtn v-if="checked.length" variant="text" @click="checked = []">清空已选 {{ checked.length }} 本</VBtn>
        </div>
        <VProgressLinear v-if="loading && visible.length" indeterminate aria-label="正在读取书架" class="mb-2" />
        <VAlert v-if="failed" type="error" variant="tonal" class="mb-3"
          >读取书架失败。<VBtn variant="text" @click="load()">重试</VBtn></VAlert
        >
        <ShelfGrid v-if="loading && !visible.length" loading label="同人志列表" />
        <div v-else-if="!visible.length && !failed" class="empty">
          <template v-if="predicate"
            >没有匹配的作者或作品。<VBtn variant="text" @click="search('')">清空筛选</VBtn></template
          >
          <template v-else>
            <h2>{{ scanning ? '正在扫描同人志' : '同人志书架暂无作品' }}</h2>
            <p>请按「作者名 / 作品.cbz」或「作者名 / 作品目录 / 作品.cbz」存放，然后点击「扫描同人志」。</p>
            <p>也支持「作者名 / 作品.zip」和「作者名 / 作品目录 / 图片」。</p>
            <p>默认目录：/vol1/1000/Doujinshi，可通过 DOUJIN_DATA_DIR 调整。</p>
          </template>
        </div>
        <ShelfGrid v-else-if="visible.length && flat" label="同人志列表">
          <div
            v-for="work in visible"
            :key="work.id"
            class="work"
            :class="{ 'work--checked': checked.includes(work.id) }"
          >
            <MangaCoverCard
              :title="work.title"
              :subtitle="work.author"
              :cover="work.cover_url"
              :to="detailRoute(work)"
              :progress="readingProgress(work)"
              @open="saveReturnPosition"
            >
              <template #badges>
                <span v-if="work.is_corrupt" class="mp-speech-badge">文件损坏</span>
                <span v-if="work.favorite" class="mp-speech-badge">已收藏</span>
                <span v-if="work.finished" class="mp-speech-badge">已读</span>
              </template>
              <template #meta>{{ metaText(work) }}</template>
              <template #actions>
                <label class="pick"
                  ><input v-model="checked" :value="work.id" type="checkbox" :aria-label="`选择 ${work.title}`"
                /></label>
              </template>
            </MangaCoverCard>
            <div v-if="work.tags?.length" class="tags">
              <button
                v-for="tag in work.tags.slice(0, 3)"
                :key="exactTag(tag.namespace, tag.value)"
                type="button"
                :title="formatTag(tag.namespace, tag.value)"
                @click="search(exactTag(tag.namespace, tag.value))"
              >
                {{ formatTag(tag.namespace, tag.value) }}
              </button>
            </div>
          </div>
        </ShelfGrid>
        <div v-else-if="visible.length" class="shelf">
          <MangaShelf3D :books="books" @select="selectBook" @hover-change="hover" />
        </div>
        <div v-if="visible.length" class="caption">
          <span class="text-truncate">{{
            flat ? '勾选作品可批量整理或刮削，翻页后仍保留勾选。' : hovered || '左右滑动浏览，点击封面查看作品'
          }}</span>
        </div>
        <ShelfPager v-model="page" :length="pages" label="同人志分页" />
      </main>
    </div>
  </section>
</template>

<style scoped>
.doujin {
  --line: rgba(var(--v-border-color), var(--v-border-opacity));
  padding: 16px;
}
.toolbar,
.caption {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.toolbar {
  margin-block-end: 12px;
}
.toolbar :deep(.v-input) {
  flex: 1 1 220px;
  min-inline-size: 0;
}
.stage .toolbar :deep(.v-select) {
  flex: 1 1 135px;
}
h1,
h2 {
  font-size: var(--mp-text-page-title);
  overflow-wrap: anywhere;
}
.library {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  gap: 24px;
}
aside {
  border-inline-end: 1px solid var(--line);
  padding-inline-end: 12px;
  min-inline-size: 0;
}
aside strong {
  display: block;
  padding: 12px;
}
aside nav {
  position: sticky;
  inset-block-start: 80px;
  overflow: auto;
  max-block-size: 75dvh;
}
nav button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  inline-size: 100%;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  text-align: start;
  overflow-wrap: anywhere;
}
nav button:hover {
  background: rgba(var(--v-theme-on-surface), 0.05);
}
nav button[aria-pressed='true'] {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.12);
  font-weight: 600;
}
nav small {
  font-variant-numeric: tabular-nums;
}
.stage {
  min-inline-size: 0;
  scroll-margin-block-start: 80px;
}
.caption {
  min-block-size: 50px;
  justify-content: space-between;
}
.caption span,
.empty p {
  font-size: var(--mp-text-body);
  color: var(--mp-ink-muted);
}
.shelf {
  block-size: clamp(320px, 60dvh, 800px);
  border-radius: 12px;
  overflow: hidden;
}
.empty {
  text-align: center;
  padding-block: 12vh;
}
/* 标题、作者和信息行高度固定，标签数量不同时各卡片仍从顶部对齐。 */
.work {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  min-inline-size: 0;
}
.work--checked :deep(.mp-cover-frame) {
  box-shadow:
    0 0 0 2px var(--mp-ink),
    4px 4px 0 var(--mp-ink);
}
.pick {
  display: grid;
  place-items: center;
  inline-size: 42px;
  block-size: 42px;
  cursor: pointer;
}
.pick input {
  appearance: auto;
  accent-color: var(--mp-ink);
  inline-size: 20px;
  block-size: 20px;
  cursor: pointer;
}
.tags {
  display: flex;
  gap: 8px;
  min-inline-size: 0;
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
}
.tags button {
  min-block-size: 30px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tags button:hover {
  color: var(--mp-ink);
  text-decoration: underline;
}
button:focus-visible {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: -2px;
}
@media (max-width: 760px) {
  .doujin {
    padding: 8px;
  }
  .toolbar {
    gap: 6px;
  }
  .library {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
  aside {
    border: none;
    padding: 0;
  }
  aside strong {
    display: none;
  }
  aside nav {
    display: flex;
    gap: 4px;
    position: static;
  }
  nav button {
    inline-size: auto;
    white-space: nowrap;
  }
  .shelf {
    block-size: 48dvh;
  }
}
</style>
