<script setup lang="ts">
import { useRoute } from 'vue-router'
import {
  formatCharacters,
  novelApi,
  novelDetailRoute,
  novelReaderRoute,
  type NovelBook,
  type NovelScanStatus,
  type NovelSeries,
  type NovelSort,
  type NovelState,
} from '@/api/novel'
import CoverSizeControl from '@/components/manga/CoverSizeControl.vue'
import MangaCoverCard from '@/components/manga/MangaCoverCard.vue'
import ShelfGrid from '@/components/manga/ShelfGrid.vue'
import ShelfPager from '@/components/manga/ShelfPager.vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

const route = useRoute()
const pageSize = 24
const states: { title: string; value: NovelState }[] = [
  { title: '全部状态', value: '' },
  { title: '未读', value: 'unread' },
  { title: '在读', value: 'reading' },
  { title: '已读完', value: 'finished' },
]
const sorts: { title: string; value: NovelSort }[] = [
  { title: '入库时间', value: 'created' },
  { title: '书名', value: 'title' },
  { title: '最近阅读', value: 'recent' },
]
const input = ref(typeof route.query.q === 'string' ? route.query.q : '')
const query = ref(input.value)
const state = ref<NovelState>('')
const sort = ref<NovelSort>('created')
const favorite = ref(false)
const page = ref(1)
const total = ref(0)
const items = shallowRef<NovelSeries[]>([])
const reading = shallowRef<NovelBook[]>([])
const loading = ref(false)
const failed = ref(false)
const scanning = ref(false)
const scanError = ref('')
const report = ref<NovelScanStatus>()
const showReport = ref(false)
const pages = computed(() => Math.ceil(total.value / pageSize))
const filtered = computed(() => !!query.value.trim() || !!state.value || favorite.value)
/** 最近在读只在未筛选的首页显示，避免和筛选结果混在一起。 */
const showReading = computed(() => !filtered.value && page.value === 1 && reading.value.length > 0)
let sequence = 0
let debounce: ReturnType<typeof setTimeout> | undefined

async function load() {
  const current = ++sequence
  loading.value = true
  failed.value = false
  try {
    const result = await novelApi.series({
      page: page.value,
      count: pageSize,
      q: query.value.trim(),
      state: state.value,
      favorite: favorite.value,
      sort: sort.value,
    })
    if (current !== sequence) return
    total.value = result.total
    // 书籍移除后页码可能越界，改到最后一页后由侦听器重新请求。
    if (page.value > Math.max(1, pages.value)) {
      page.value = Math.max(1, pages.value)
      return
    }
    items.value = result.items
  } catch {
    if (current !== sequence) return
    failed.value = true
  } finally {
    if (current === sequence) loading.value = false
  }
}
function refresh() {
  void load()
  novelApi
    .recent()
    .then(books => {
      reading.value = books
    })
    .catch(() => undefined)
}
function type(value: string | null) {
  clearTimeout(debounce)
  input.value = value ?? ''
  debounce = setTimeout(() => {
    query.value = input.value
  }, 250)
}
function clearFilters() {
  clearTimeout(debounce)
  input.value = query.value = ''
  state.value = ''
  favorite.value = false
}
/** 筛选变化先同步回到第一页，与翻页合并为一次请求。 */
watch(
  [query, state, sort, favorite],
  () => {
    page.value = 1
  },
  { flush: 'sync' },
)
watch([query, state, sort, favorite, page], () => void load())
/** 本页会被缓存，从详情页点击标签进入时需要重新读取关键词。 */
watch(
  () => route.query.q,
  value => {
    if (route.path !== '/novel' || typeof value !== 'string') return
    clearTimeout(debounce)
    input.value = query.value = value
  },
)

const poll = useVisiblePolling(async () => {
  const status = await novelApi.scanStatus()
  apply(status)
  if (!status.running) refresh()
  return status.running
}, 1500)
function apply(status: NovelScanStatus) {
  report.value = status
  scanning.value = status.running
  scanError.value = status.error
}
async function scan() {
  scanError.value = ''
  scanning.value = true
  try {
    apply(await novelApi.scan())
    poll(true)
  } catch {
    scanning.value = false
    scanError.value = '无法开始扫描，请检查 MangaPilot 服务后重试。'
  }
}

let ready = false
onMounted(() => {
  refresh()
  // 扫描可能在离开页面后仍在进行，重新打开时接续显示。
  novelApi
    .scanStatus()
    .then(status => {
      apply(status)
      if (status.running) poll(true)
    })
    .catch(() => undefined)
})
onActivated(() => {
  if (ready) refresh()
  ready = true
})
onBeforeUnmount(() => {
  clearTimeout(debounce)
  sequence++
})

function seriesProgress(item: NovelSeries) {
  if (!item.last_read_at) return null
  const done = item.finished === item.volumes
  return {
    label: done ? '已读完' : `${item.finished}/${item.volumes} 本`,
    percent: Math.round((100 * item.finished) / item.volumes),
    finished: done,
  }
}
</script>

<template>
  <section class="novels">
    <header class="toolbar">
      <h1>轻小说</h1>
      <VTextField
        :model-value="input"
        label="搜索书名、作者或标签"
        prepend-inner-icon="mdi-magnify"
        density="compact"
        variant="outlined"
        hide-details
        clearable
        @update:model-value="type"
      />
      <VBtn :loading="scanning" variant="tonal" prepend-icon="mdi-folder-search-outline" @click="scan">扫描轻小说</VBtn>
    </header>
    <VAlert v-if="scanError" type="error" variant="tonal" class="mb-3">
      {{ scanError }}
      <VBtn variant="text" size="small" to="/setting?tab=library">检查目录设置</VBtn>
    </VAlert>
    <VAlert
      v-else-if="report && !report.running && (report.broken || report.skipped_count)"
      type="warning"
      variant="tonal"
      density="compact"
      class="mb-3"
    >
      上次扫描到 {{ report.scanned }} 本<template v-if="report.broken">，{{ report.broken }} 本无法读取</template
      ><template v-if="report.skipped_count">，跳过 {{ report.skipped_count }} 个文件</template>。
      <VBtn v-if="report.skipped.length" variant="text" size="small" @click="showReport = !showReport">{{
        showReport ? '收起' : '查看跳过的文件'
      }}</VBtn>
      <ul v-if="showReport" class="skipped">
        <li v-for="row in report.skipped" :key="row.path">{{ row.path }} · {{ row.reason }}</li>
      </ul>
    </VAlert>

    <section v-if="showReading" aria-labelledby="novel-reading">
      <h2 id="novel-reading">继续阅读</h2>
      <div class="reading">
        <MangaCoverCard
          v-for="book in reading"
          :key="book.id"
          :title="book.title"
          :subtitle="book.author"
          :cover="book.cover_url"
          icon="mdi-book-open-variant"
          :to="novelReaderRoute(book.id)"
          :progress="{ label: `${book.percent}%`, percent: Math.round(book.percent) }"
        />
      </div>
    </section>

    <div class="toolbar">
      <h2>{{ filtered ? '筛选结果' : '全部系列' }} · {{ total }}</h2>
      <VSpacer />
      <VSelect v-model="state" :items="states" label="阅读状态" density="compact" variant="outlined" hide-details />
      <VSelect v-model="sort" :items="sorts" label="排序" density="compact" variant="outlined" hide-details />
      <VBtn
        :aria-pressed="favorite"
        :prepend-icon="favorite ? 'mdi-heart' : 'mdi-heart-outline'"
        :color="favorite ? 'primary' : undefined"
        variant="tonal"
        @click="favorite = !favorite"
        >只看收藏</VBtn
      >
      <CoverSizeControl v-if="items.length" />
    </div>
    <VProgressLinear v-if="loading && items.length" indeterminate aria-label="正在读取轻小说书架" class="mb-2" />
    <VAlert v-if="failed" type="error" variant="tonal" class="mb-3"
      >读取书架失败。<VBtn variant="text" @click="load">重试</VBtn></VAlert
    >
    <ShelfGrid v-if="loading && !items.length" loading label="轻小说列表" />
    <div v-else-if="!items.length && !failed" class="empty">
      <template v-if="filtered">
        <p>没有符合条件的轻小说。</p>
        <VBtn variant="tonal" @click="clearFilters">清空筛选</VBtn>
      </template>
      <template v-else>
        <h2>{{ scanning ? '正在扫描轻小说' : '书架上还没有轻小说' }}</h2>
        <p>把 EPUB 或 TXT 放进轻小说目录，然后点击「扫描轻小说」。推荐按「作者 / 系列 / 书名.epub」存放。</p>
        <p>默认目录是容器内的 /novel，可在「设置 → 书库」中修改。</p>
      </template>
    </div>
    <ShelfGrid v-else label="轻小说列表">
      <MangaCoverCard
        v-for="item in items"
        :key="item.name"
        :title="item.name"
        :subtitle="item.author"
        :cover="item.cover_url"
        icon="mdi-book-open-variant"
        :to="novelDetailRoute(item.name)"
        :progress="seriesProgress(item)"
      >
        <template #badges>
          <span v-if="item.broken" class="mp-speech-badge">{{ item.broken }} 本无法读取</span>
          <span v-if="item.favorite" class="mp-speech-badge">已收藏</span>
        </template>
        <template #meta>{{ item.volumes }} 本 · {{ formatCharacters(item.characters) }}</template>
      </MangaCoverCard>
    </ShelfGrid>
    <ShelfPager v-model="page" :length="pages" label="轻小说分页" />
  </section>
</template>

<style scoped>
.novels {
  padding: 16px;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-block-end: 14px;
}
.toolbar :deep(.v-text-field:not(.v-select)) {
  flex: 1 1 220px;
  min-inline-size: 0;
}
.toolbar :deep(.v-select) {
  flex: 0 1 150px;
}
h1 {
  font-size: var(--mp-text-page-title);
}
h2 {
  margin: 0;
  font-size: var(--mp-text-title);
  font-weight: 800;
}
/* 横向排列最近在读的书，手机上可以左右滑动。 */
.reading {
  display: grid;
  grid-auto-columns: 128px;
  grid-auto-flow: column;
  gap: 12px;
  overflow-x: auto;
  margin-block: 10px 22px;
  padding: 2px 6px 8px 2px;
}
.empty {
  padding-block: 10vh;
  text-align: center;
}
.empty p {
  margin-block: 10px;
  color: var(--mp-ink-muted);
  overflow-wrap: anywhere;
}
.skipped {
  overflow: auto;
  max-block-size: 220px;
  margin: 8px 0 0;
  padding-inline-start: 1.2em;
  font-size: var(--mp-text-caption);
  overflow-wrap: anywhere;
}
@media (max-width: 760px) {
  .novels {
    padding: 8px;
  }
  .toolbar :deep(.v-select) {
    flex: 1 1 130px;
  }
}
</style>
