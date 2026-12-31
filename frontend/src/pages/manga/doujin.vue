<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { doujinApi, type ScanStatus, type ShelfGroups } from '@/api/doujin'
import { useEhTags } from '@/api/doujinEh'
import { exactTag, toWork, type Work } from '@/components/manga/doujin'
import DoujinOrganizer from '@/components/manga/DoujinOrganizer.vue'
import DoujinEhQueue from '@/components/manga/DoujinEhQueue.vue'
import { mapWorkToShelfBook, type ShelfBookData } from '@/components/manga3d/types'

const MangaShelf3D = defineAsyncComponent(() => import('@/components/manga3d/MangaShelf3D.vue'))
const route = useRoute()
const router = useRouter()
const { formatTag } = useEhTags()
const key = 'mp-doujin-author-v2'
const author = ref(recall())
const flat = ref(!author.value)
const scanning = ref(false)
const scanError = ref('')
const report = ref<ScanStatus>()
let timer: ReturnType<typeof setTimeout> | undefined
let debounce: ReturnType<typeof setTimeout> | undefined
const initialQuery = typeof route.query.q === 'string' ? route.query.q : ''
const input = ref(initialQuery)
const query = ref(initialQuery)
const showReport = ref(false)
const showSyntax = ref(false)
const sort = ref('created')
const state = ref('')
const favorite = ref(false)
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
const page = ref(1)
const pageSize = 24
const total = ref(0)
const pages = computed(() => Math.ceil(total.value / pageSize))
const hasMore = computed(() => visible.value.length < total.value)
const sentinel = ref<HTMLElement>()
let observer: IntersectionObserver | undefined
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
/** 同次更新只请求一个结果页；筛选变化和翻页分开处理，旧响应不覆盖新结果。 */
watch(
  [predicate, sort],
  () => {
    page.value = 1
  },
  { flush: 'sync' },
)
watch([predicate, sort, page], ([nextPred, nextSort, nextPage], [oldPred, oldSort]) => {
  void load(nextPage > 1 && nextPred === oldPred && nextSort === oldSort)
})
watch(base, () => void loadAuthors())
watch(books, () => {
  hovered.value = ''
})
async function load(append = false) {
  const request = ++generation
  loading.value = true
  failed.value = false
  try {
    const result = await doujinApi.listItems(page.value, predicate.value, sort.value, pageSize)
    if (request !== generation || disposed) return
    total.value = result.total
    if (!append && page.value > Math.max(1, pages.value)) {
      page.value = Math.max(1, pages.value)
      return
    }
    const items = result.items.map(item => toWork(item)).filter((item): item is Work => !!item)
    visible.value = append
      ? [...visible.value, ...items.filter(item => !visible.value.some(old => old.id === item.id))]
      : items
  } catch {
    if (request === generation) failed.value = true
  } finally {
    if (request === generation) loading.value = false
  }
}
function loadMore() {
  if (!loading.value && hasMore.value) page.value += 1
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
  if (typeof IntersectionObserver !== 'undefined') {
    observer = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) loadMore()
    })
    if (sentinel.value) observer.observe(sentinel.value)
  }
})
watch(sentinel, el => {
  observer?.disconnect()
  if (el && observer) observer.observe(el)
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(timer)
  clearTimeout(debounce)
  observer?.disconnect()
  generation++
  authorRequest++
  groupRequest++
})
function openDetail(work: Work) {
  void router.push({ path: '/manga/doujin/detail', query: { id: String(work.id) } })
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
      <main class="stage">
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
          <VBtn v-if="checked.length" variant="text" @click="checked = []">清空已选 {{ checked.length }} 本</VBtn>
        </div>
        <VProgressLinear v-if="loading && visible.length" indeterminate aria-label="正在读取书架" class="mb-2" />
        <div v-if="loading && !visible.length" class="grid" aria-label="正在读取书架">
          <div v-for="n in 12" :key="n" class="book-skel">
            <div class="cover mp-cover-frame book-skel__box" />
            <div class="book-skel__line" />
            <div class="book-skel__line book-skel__line--sm" />
          </div>
        </div>
        <VAlert v-else-if="failed && !visible.length" type="error" variant="tonal"
          >读取书架失败。<VBtn variant="text" @click="load(false)">重试</VBtn></VAlert
        >
        <div v-else-if="!visible.length" class="empty">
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
        <div v-else-if="flat" class="grid">
          <article v-for="work in visible" :key="work.id" :class="{ checked: checked.includes(work.id) }">
            <button type="button" class="book" :data-work="work.id" @click="openDetail(work)">
              <span class="cover">
                <img v-if="work.cover_url" loading="lazy" :src="work.cover_url" alt="" />
                <span v-else>{{ work.is_corrupt ? '文件损坏' : work.title }}</span>
                <span v-if="work.finished || work.favorite" class="stamp"
                  >{{ work.favorite ? '已收藏 ' : '' }}{{ work.finished ? '已读' : '' }}</span
                >
                <progress
                  v-if="work.page_count"
                  :value="work.finished ? work.page_count : (work.page ?? 0)"
                  :max="work.page_count"
                  :aria-label="`阅读进度 ${work.page ?? 0}/${work.page_count}`"
                />
              </span>
              <b>{{ work.title }}</b>
              <small>{{ work.author }} · {{ work.page_count }} 页 {{ labels[work.scrape_status ?? ''] }}</small>
            </button>
            <label class="pick"
              ><input v-model="checked" :value="work.id" type="checkbox" :aria-label="`选择 ${work.title}`"
            /></label>
            <div class="tags">
              <button
                v-for="tag in work.tags?.slice(0, 3)"
                :key="exactTag(tag.namespace, tag.value)"
                type="button"
                @click="search(exactTag(tag.namespace, tag.value))"
              >
                {{ formatTag(tag.namespace, tag.value) }}
              </button>
            </div>
          </article>
        </div>
        <div v-else class="shelf">
          <MangaShelf3D :books="books" @select="selectBook" @hover-change="hover" />
        </div>
        <div v-if="total" class="caption">
          <span class="text-truncate">{{
            flat
              ? `已加载 ${visible.length} / ${total} 本 · 勾选封面可批量整理或刮削`
              : hovered || '左右滑动浏览，点击封面查看作品'
          }}</span>
          <VBtn v-if="hasMore" variant="tonal" size="small" :loading="loading" @click="loadMore">加载更多</VBtn>
        </div>
        <div v-if="hasMore && flat" ref="sentinel" style="block-size: 1px" aria-hidden="true" />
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
  font-size: 1.25rem;
  overflow-wrap: anywhere;
}
.book-skel {
  display: grid;
  gap: 6px;
}
.book-skel__box {
  background: var(--mp-tone-soft);
}
.book-skel__line {
  block-size: 0.95rem;
  border-radius: 2px;
  background: var(--mp-tone-soft);
}
.book-skel__line--sm {
  inline-size: 62%;
  block-size: 0.78rem;
}
details {
  margin-block-end: 14px;
  font-size: 0.9rem;
  max-block-size: 200px;
  overflow: auto;
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
  color: rgb(var(--v-theme-primary));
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
nav {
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
}
.caption {
  min-block-size: 50px;
  justify-content: space-between;
}
.caption span,
.empty p,
.book small {
  font-size: 0.86rem;
  color: rgba(var(--v-theme-on-surface), 0.75);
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
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(160px, 100%), 1fr));
  gap: 24px 18px;
}
article,
.cover {
  position: relative;
  min-inline-size: 0;
}
.book {
  display: block;
  inline-size: 100%;
  text-align: start;
  overflow-wrap: anywhere;
}
.book b,
.book small,
.tags button {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cover {
  display: grid;
  place-items: center;
  aspect-ratio: 2/3;
  overflow: hidden;
  border-radius: 3px 8px 8px 3px;
  background: rgba(var(--v-theme-on-surface), 0.08);
  box-shadow: 0 3px 8px #0002;
  margin-block-end: 8px;
}
.book:hover .cover,
.checked .cover {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: 2px;
}
.cover img {
  position: absolute;
  inset: 0;
  inline-size: 100%;
  block-size: 100%;
  object-fit: cover;
}
.stamp {
  position: absolute;
  inset-block-start: 8px;
  inset-inline-end: 6px;
  padding: 3px 6px;
  color: white;
  background: #141720dc;
  border-radius: 4px;
  font-size: 0.75rem;
}
progress {
  position: absolute;
  inset-block-end: 0;
  inline-size: 100%;
  block-size: 5px;
  accent-color: rgb(var(--v-theme-primary));
}
.pick {
  position: absolute;
  inset-block-start: 0;
  inset-inline-start: 0;
  display: grid;
  place-items: center;
  inline-size: 42px;
  block-size: 42px;
  cursor: pointer;
}
.pick input {
  appearance: auto;
  accent-color: rgb(var(--v-theme-primary));
  inline-size: 20px;
  block-size: 20px;
  cursor: pointer;
}
.tags {
  display: flex;
  gap: 8px;
  min-inline-size: 0;
  color: rgb(var(--v-theme-primary));
  font-size: 0.8rem;
}
.tags button {
  min-block-size: 30px;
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
  nav {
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
  .grid {
    grid-template-columns: repeat(auto-fill, minmax(min(124px, 100%), 1fr));
    gap: 16px 12px;
  }
}
</style>
