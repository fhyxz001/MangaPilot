<script setup lang="ts">
import { mangaApi } from '@/api/manga'
import { mangaU115Api } from '@/api/mangaU115'
import { useShelfDisplay } from '@/components/manga/useShelfDisplay'
import ShelfHeader from '@/components/manga/ShelfHeader.vue'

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
const { coverSize, coverSizes, coverLabels, reading, loadProgress } = useShelfDisplay()
const query = ref<string | null>('')
const keyword = ref('')
const count = 12
async function load(section: ReturnType<typeof makeSection>, page = section.page, append = false) {
  const seq = ++section.sequence
  section.loading = true
  section.failed = false
  const params = { q: keyword.value || undefined, page, count, sort: 'updated_at' }
  try {
    const result =
      section.key === 'local' ? await mangaApi.listSeries(params) : await mangaU115Api.listIndexSeries(params)
    if (seq !== section.sequence) return
    const lastPage = Math.max(1, Math.ceil(result.total / count))
    if (!append && page > lastPage) return void load(section, lastPage)
    const mapped = result.items.map(row =>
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
    section.books = append
      ? [...section.books, ...mapped.filter(b => !section.books.some(old => old.id === b.id))]
      : mapped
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
    <ShelfHeader all
      ><label class="cover-size">
        封面
        <input
          v-model.number="coverSize"
          type="range"
          min="0"
          max="2"
          step="1"
          aria-label="封面大小"
          :aria-valuetext="coverLabels[coverSize]"
        />
        <span>{{ coverLabels[coverSize] }}</span>
      </label></ShelfHeader
    >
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
      <div
        v-if="source.loading && !source.books.length"
        class="books shelf-grid"
        :class="`shelf-size-${coverSize}`"
        :style="{ '--cover-width': `${coverSizes[coverSize]}px` }"
        :aria-label="`正在读取${source.title}`"
      >
        <div v-for="n in 6" :key="n" class="book">
          <div class="mp-cover-frame jacket" style="background: var(--mp-tone-soft)" />
          <div style="block-size: 1rem; margin-block-start: 6px; background: var(--mp-tone-soft)" />
          <div style="block-size: 0.78rem; inline-size: 60%; margin-block-start: 4px; background: var(--mp-tone-soft)" />
        </div>
      </div>
      <VAlert v-else-if="source.failed && !source.books.length" type="error" variant="tonal"
        >{{ source.title }}加载失败。<VBtn variant="text" @click="load(source)">重试</VBtn></VAlert
      >
      <template v-else-if="source.books.length">
        <div
          class="books shelf-grid"
          :class="`shelf-size-${coverSize}`"
          :style="{ '--cover-width': `${coverSizes[coverSize]}px` }"
        >
          <RouterLink
            v-for="book in source.books"
            :key="book.id"
            class="book"
            :to="
              source.key === 'local'
                ? { path: '/manga/detail', query: { id: book.id } }
                : { path: '/manga/115', query: { series: book.id } }
            "
          >
            <div class="mp-cover-frame jacket">
              <VImg v-if="book.cover" :src="book.cover" cover height="100%" />
              <template v-else
                ><VIcon :icon="source.key === 'local' ? 'mdi-book-outline' : 'mdi-cloud-outline'" size="26" /><b>{{
                  book.title
                }}</b></template
              >
              <div v-if="source.key === 'local' && reading[book.id]" class="cover-reading">
                <span class="reading-label"
                  ><VIcon v-if="reading[book.id].finished" icon="mdi-check" size="14" />{{
                    reading[book.id].label
                  }}</span
                >
                <div
                  class="reading-track"
                  role="progressbar"
                  :aria-label="`${book.title} 系列阅读进度`"
                  :aria-valuenow="reading[book.id].percent"
                  aria-valuemin="0"
                  aria-valuemax="100"
                >
                  <span :style="{ width: `${reading[book.id].percent}%` }" />
                </div>
              </div>
            </div>
            <strong class="text-truncate" :title="book.title">{{ book.title }}</strong>
            <small class="text-truncate"
              >{{ book.count }} 卷/话 <template v-if="book.author">· {{ book.author }}</template></small
            >
          </RouterLink>
        </div>
        <VPagination
          v-if="source.total > count"
          :model-value="source.page"
          :length="Math.ceil(source.total / count)"
          :total-visible="5"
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
@use '@/components/manga/shelf-display';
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
  font-size: 1.15rem;
  font-weight: 900;
}
small {
  font-size: 0.8rem;
  color: var(--mp-ink-muted);
  font-weight: 500;
}
.books {
  margin-block: 16px;
}
.book {
  display: grid;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  gap: 3px;
  text-decoration: none;
}
.jacket {
  position: relative;
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 10px;
  margin-bottom: 6px;
  background: var(--mp-tone) var(--mp-paper);
}
.jacket :deep(.v-img) {
  position: absolute;
  inset: 0;
}
.jacket b {
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
  padding-inline: 10px;
  overflow-wrap: anywhere;
  text-align: center;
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
