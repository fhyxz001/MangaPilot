<script setup lang="ts">
import { mangaApi } from '@/api/manga'
import { mangaU115Api } from '@/api/mangaU115'
import { useShelfDisplay } from '@/components/manga/useShelfDisplay'
import CoverSizeControl from '@/components/manga/CoverSizeControl.vue'
import MangaCoverCard from '@/components/manga/MangaCoverCard.vue'
import ShelfGrid from '@/components/manga/ShelfGrid.vue'
import ShelfHeader from '@/components/manga/ShelfHeader.vue'
import ShelfPager from '@/components/manga/ShelfPager.vue'

/** 两个来源分别分页，避免同名作品或不同库的同一编号互相覆盖。 */
type Source = 'local' | 'cloud'
interface Book {
  id: number
  title: string
  author: string
  count: number
  cover?: string | null
}
function makeSection(key: Source, title: string, path: string) {
  return { key, title, path, books: [] as Book[], total: 0, page: 1, loading: true, failed: false, sequence: 0 }
}
const sections = reactive([
  makeSection('local', '本地书架', '/manga'),
  makeSection('cloud', '115 云书架', '/manga/115'),
])
const { reading, loadProgress } = useShelfDisplay()
const query = ref<string | null>('')
const keyword = ref('')
const count = 12
function resumeAction(id: number) {
  const resumeId = reading.value[id]?.resumeId
  return resumeId ? { label: '继续阅读', to: { path: '/manga/reader', query: { id: resumeId } } } : null
}
async function load(section: ReturnType<typeof makeSection>, page = section.page) {
  const seq = ++section.sequence
  section.loading = true
  section.failed = false
  const params = { q: keyword.value || undefined, page, count, sort: 'updated_at' }
  try {
    const result =
      section.key === 'local' ? await mangaApi.listSeries(params, 'silent') : await mangaU115Api.listIndexSeries(params)
    if (seq !== section.sequence) return
    const lastPage = Math.max(1, Math.ceil(result.total / count))
    if (page > lastPage) return void load(section, lastPage)
    section.books = result.items.map(row =>
      'book_count' in row
        ? { id: row.id, title: row.title, author: row.author, count: row.book_count, cover: row.cover_url }
        : {
            id: row.id,
            title: row.title_zh || row.title,
            author: row.authors.join(' / '),
            count: row.item_count,
            cover: row.cover_url,
          },
    )
    if (section.key === 'local') void loadProgress(result.items.map(item => item.id))
    section.total = result.total
    section.page = page
  } catch {
    if (seq === section.sequence) section.failed = true
  } finally {
    if (seq === section.sequence) section.loading = false
  }
}
function search(clear = false) {
  if (clear) query.value = ''
  keyword.value = query.value?.trim() ?? ''
  sections.forEach(section => void load(section, 1))
}
let active = false
function refresh() {
  if (active) return
  active = true
  sections.forEach(section => void load(section))
}
onMounted(refresh)
onActivated(refresh)
onDeactivated(() => {
  active = false
})
</script>

<template>
  <main class="all-shelves">
    <ShelfHeader all><CoverSizeControl /></ShelfHeader>
    <form class="d-flex align-center gap-2" role="search" @submit.prevent="search()">
      <VTextField
        v-model="query"
        label="搜索本地和 115 索引"
        density="compact"
        variant="outlined"
        hide-details
        clearable
        @click:clear="search(true)"
      />
      <VBtn type="submit" variant="flat">搜索</VBtn>
    </form>
    <section v-for="source in sections" :key="source.key" :aria-label="source.title" :aria-busy="source.loading">
      <header>
        <h2>
          {{ source.title }} <small v-if="!source.failed && !source.loading">{{ source.total }} 部</small>
        </h2>
        <VBtn :to="source.path" variant="text" append-icon="mdi-arrow-right">进入书架</VBtn>
      </header>
      <VProgressLinear v-if="source.loading && source.books.length" indeterminate :aria-label="`正在读取${source.title}`" />
      <VAlert v-if="source.failed && source.books.length" type="error" variant="tonal" class="mt-3"
        >{{ source.title }}刷新失败，下方仍是上次的结果。<VBtn variant="text" @click="load(source)">重试</VBtn></VAlert
      >
      <ShelfGrid
        v-if="source.loading && !source.books.length"
        class="books"
        loading
        :placeholders="count"
        :label="`${source.title}书目`"
      />
      <VAlert v-else-if="source.failed && !source.books.length" type="error" variant="tonal"
        >{{ source.title }}加载失败。<VBtn variant="text" @click="load(source)">重试</VBtn></VAlert
      >
      <template v-else-if="source.books.length">
        <ShelfGrid class="books" :label="`${source.title}书目`">
          <MangaCoverCard
            v-for="book in source.books"
            :key="book.id"
            :title="book.title"
            :subtitle="book.author"
            :cover="book.cover"
            :to="
              source.key === 'local'
                ? { path: '/manga/detail', query: { id: book.id } }
                : { path: '/manga/115', query: { series: book.id } }
            "
            :progress="source.key === 'local' ? reading[book.id] : null"
            :action="source.key === 'local' ? resumeAction(book.id) : null"
          >
            <template #meta
              ><span class="num">{{ book.count }} 卷/话</span></template
            >
          </MangaCoverCard>
        </ShelfGrid>
        <ShelfPager
          :model-value="source.page"
          :length="Math.ceil(source.total / count)"
          :label="`${source.title}分页`"
          @update:model-value="load(source, $event)"
        />
      </template>
      <div v-else class="empty">
        <span class="mp-empty-bubble">{{
          keyword
            ? `没有匹配“${keyword}”的漫画`
            : source.key === 'local'
              ? '添加已有目录，扫描后即可阅读。'
              : '连接 115 并建立漫画索引后即可浏览。'
        }}</span>
        <VBtn v-if="keyword" variant="outlined" @click="search(true)">清空搜索</VBtn>
        <VBtn v-else variant="outlined" :to="source.key === 'local' ? '/setting?tab=library' : source.path">{{
          source.key === 'local' ? '配置目录' : '配置云书架'
        }}</VBtn>
      </div>
    </section>
  </main>
</template>

<style lang="scss" scoped>
.all-shelves {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}
header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  padding: 5px 10px;
  border-block: var(--mp-frame-border);
  background: var(--mp-tone-soft) var(--mp-paper);
}
h2 {
  font-size: var(--mp-text-heading);
  font-weight: 900;
}
small {
  font-size: var(--mp-text-subbody);
  color: var(--mp-ink-muted);
  font-weight: 500;
}
.books {
  margin-block: 16px;
}
.empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 18px;
  padding: 24px 12px;
  overflow-wrap: anywhere;
}
</style>
