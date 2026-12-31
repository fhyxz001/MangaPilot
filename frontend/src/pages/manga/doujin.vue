<script setup lang="ts">
import { useRouter } from 'vue-router'
import { doujinApi, doujinCover } from '@/api/doujin'
import { readerApi, type ReaderBook } from '@/api/mangaReader'
import { groupWorks, type ShelfItem, type Work } from '@/components/manga/doujin'
import { mapWorkToShelfBook, type ShelfBookData } from '@/components/manga3d/types'

const MangaShelf3D = defineAsyncComponent(() => import('@/components/manga3d/MangaShelf3D.vue'))
const router = useRouter()
const root = '/data/library'
const key = 'mp-doujin-author-v2'
const author = ref(recall(key))
const scanning = ref(false)
const scanError = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
const query = ref('')
const items = shallowRef<ShelfItem[]>([])
const loading = ref(false)
const failed = ref(false)
const hovered = ref('')
const selected = ref<Work>()
const progress = ref<ReaderBook>()
const groups = computed(() => groupWorks(items.value, root, query.value))
const current = computed(() => groups.value.find(g => g.author === author.value) ?? groups.value[0])
const page = ref(1)
const pageSize = 24
const pages = computed(() => Math.ceil((current.value?.works.length ?? 0) / pageSize))
const visible = computed(() => current.value?.works.slice((page.value - 1) * pageSize, page.value * pageSize) ?? [])
const books = computed(() => visible.value.map(mapWorkToShelfBook))
const readable = computed(() => selected.value?.availability === 'available' && !selected.value.is_corrupt)
let disposed = false
let generation = 0
function remember(name: string, value: string) {
  try {
    localStorage.setItem(name, value)
  } catch {
    /* 隐私模式下仅当前页面生效 */
  }
}
function recall(name: string) {
  try {
    return localStorage.getItem(name) ?? ''
  } catch {
    return ''
  }
}
function chooseAuthor(value: string) {
  author.value = value
  remember(key, value)
}
watch([author, query, items], () => {
  page.value = 1
})
watch(books, () => {
  hovered.value = ''
})

/** 复用本地扫描结果，避免根据普通漫画的系列归属猜作者。 */
async function load() {
  const request = ++generation
  loading.value = true
  failed.value = false
  try {
    const records = new Map<number, ShelfItem>()
    let offset = 0
    for (let n = 1; ; n++) {
      const result = await doujinApi.listItems(n)
      if (request !== generation) return
      for (const {
        id,
        series_id,
        file_path,
        cover_url,
        page_count,
        file_size,
        availability,
        is_corrupt,
      } of result.items) {
        records.set(id, {
          id,
          series_id,
          file_path,
          cover_url: doujinCover(cover_url),
          page_count,
          file_size,
          availability,
          is_corrupt,
        })
      }
      offset += result.items.length
      if (!result.items.length || offset >= result.total) break
    }
    items.value = Array.from(records.values())
  } catch {
    if (request === generation) failed.value = true
  } finally {
    if (request === generation) loading.value = false
  }
}
/** 只轮询专用实例，离开页面时停止；重新打开时接续未完成的扫描。 */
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
    scanError.value = status.error || status.failures?.[0]?.error || ''
    if (start || wasRunning) await load()
  } catch {
    scanning.value = false
    scanError.value = '同人志扫描服务不可用，请检查独立容器。'
  }
}
onMounted(() => {
  void load()
  void scan()
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(timer)
  generation++
})
async function selectBook(book: ShelfBookData, index: number) {
  const work = visible.value[index]
  if (!work || books.value[index]?.id !== book.id) return
  selected.value = work
  progress.value = undefined
  if (!readable.value) return
  try {
    const info = await readerApi.book(work.id, { source: 'doujin' })
    if (selected.value?.id === work.id) progress.value = info
  } catch {
    /* 进度读取失败不阻断进入阅读器 */
  }
}
function read() {
  if (!selected.value || !readable.value) return
  const id = String(selected.value.id)
  chooseAuthor(selected.value.author)
  void router.push({ path: '/manga/reader', query: { id, source: 'doujin' } })
}
function hover(book: ShelfBookData | null) {
  hovered.value = book?.title ?? ''
}
</script>

<template>
  <section class="doujin">
    <header class="toolbar">
      <h1>同人志</h1>
      <VBtn
        :loading="scanning"
        :disabled="loading"
        variant="tonal"
        prepend-icon="mdi-folder-sync-outline"
        @click="scan(true)"
        >扫描同人志</VBtn
      >
      <VTextField
        :model-value="query"
        @update:model-value="query = $event ?? ''"
        label="搜索作者或作品"
        prepend-inner-icon="mdi-magnify"
        density="compact"
        variant="outlined"
        hide-details
        clearable
        @click:clear="query = ''"
      />
      <VBtn icon="mdi-refresh" aria-label="刷新索引" variant="text" :loading="loading" @click="load" />
    </header>
    <VAlert v-if="scanError" type="warning" variant="tonal">{{ scanError }}</VAlert>
    <VProgressLinear v-if="loading" indeterminate aria-label="正在读取书架" />
    <VAlert v-else-if="failed" type="error" variant="tonal"
      >读取书架失败。<VBtn variant="text" @click="load">重试</VBtn></VAlert
    >
    <div v-else-if="!root || !current" class="empty">
      <template v-if="root && query"
        >没有匹配的作者或作品。<VBtn variant="text" @click="query = ''">清空搜索</VBtn></template
      >
      <template v-else>
        <h2>{{ scanning ? '正在扫描同人志' : '同人志书架暂无作品' }}</h2>
        <p>请将「作者名 / 作品.zip」放入同人志专用目录，然后点击「扫描同人志」。</p>
        <p>默认目录：/vol1/1000/Doujinshi，可通过 DOUJIN_DATA_DIR 调整。</p>
      </template>
    </div>
    <div v-else class="library">
      <aside>
        <strong>作者 · {{ groups.length }}</strong>
        <nav aria-label="作者列表">
          <button
            v-for="g in groups"
            :key="g.author"
            type="button"
            :data-author="g.author"
            :aria-pressed="g.author === current.author"
            @click="chooseAuthor(g.author)"
          >
            <span>{{ g.author }}</span
            ><small>{{ g.works.length }}</small>
          </button>
        </nav>
      </aside>
      <main class="stage">
        <div class="caption">
          <h2>{{ current.author }}</h2>
          <span>{{ current.works.length }} 本</span>
        </div>
        <div class="shelf">
          <MangaShelf3D :books="books" :paused="!!selected" @select="selectBook" @hover-change="hover" />
        </div>
        <div class="caption">
          <span class="text-truncate">{{ hovered || '左右滑动浏览，点击封面查看作品' }}</span>
          <VPagination v-if="pages > 1" v-model="page" :length="pages" :total-visible="3" density="compact" />
        </div>
      </main>
    </div>
    <VDialog :model-value="!!selected" :transition="false" max-width="520" @update:model-value="selected = undefined">
      <VCard v-if="selected" class="detail">
        <VBtn
          class="close"
          aria-label="关闭"
          icon="mdi-close"
          variant="text"
          size="small"
          @click="selected = undefined"
        />
        <img v-if="selected.cover_url" :src="selected.cover_url" :alt="selected.title" />
        <div>
          <h2>{{ selected.title }}</h2>
          <p>{{ selected.author }}</p>
          <p>{{ selected.page_count }} 页 · {{ (selected.file_size / 1048576).toFixed(1) }} MB</p>
          <p v-if="!readable">{{ selected.is_corrupt ? '文件损坏' : '文件暂不可用' }}</p>
          <p v-else-if="progress && progress.page > 1">
            {{ progress.finished ? '已读完' : `读至第 ${progress.page} 页` }}
          </p>
          <VBtn data-read color="primary" :disabled="!readable" @click="read">{{
            progress && progress.page > 1 ? '继续阅读' : '开始阅读'
          }}</VBtn>
        </div>
      </VCard>
    </VDialog>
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
  gap: 12px;
  flex-wrap: wrap;
}
.toolbar {
  margin-block-end: 20px;
}
.toolbar :deep(.v-input) {
  flex: 1 1 220px;
  min-inline-size: 0;
}
h1,
h2 {
  font-size: 1.25rem;
  overflow-wrap: anywhere;
}
.library {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 24px;
}
aside {
  border-inline-end: 1px solid var(--line);
  padding-inline-end: 12px;
  min-inline-size: 0;
}
aside strong {
  display: block;
  padding: 8px 12px;
}
nav {
  overflow: auto;
  max-block-size: 65dvh;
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
  min-block-size: 48px;
  justify-content: space-between;
}
.caption span,
.detail p,
.empty p {
  font-size: 0.9rem;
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
.detail {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 36px 24px;
  overflow-wrap: anywhere;
}
.detail img {
  inline-size: 38%;
  max-block-size: 320px;
  object-fit: contain;
  border-radius: 4px;
}
.detail .close {
  position: absolute;
  inset-block-start: 4px;
  inset-inline-end: 4px;
}
.detail p,
.empty p {
  margin-block: 12px;
}
@media (max-width: 760px) {
  .doujin {
    padding: 8px;
  }
  .toolbar {
    gap: 6px;
  }
  .toolbar :deep(.v-select) {
    flex-basis: 65%;
  }
  .toolbar :deep(.v-text-field:not(.v-select)) {
    flex-basis: 55%;
  }
  .library {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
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
  }
  nav button {
    inline-size: auto;
    white-space: nowrap;
  }
  .shelf {
    block-size: 48dvh;
  }
  .detail {
    padding: 36px 16px;
    gap: 12px;
  }
}
</style>
