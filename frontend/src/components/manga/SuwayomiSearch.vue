<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { mangaSuwayomiApi as api, type SuwayomiManga, type SuwayomiSource } from '@/api/mangaSuwayomi'
import SuwayomiGrid from './SuwayomiGrid.vue'
import { suwayomiError, updateUnread } from './suwayomi'

/** 全局搜索只预填关键词，不代替用户选择扩展源并提交查询。 */
const props = defineProps<{ active: boolean; keyword: string }>()
const sources = ref<SuwayomiSource[]>([])
const sourceId = ref('')
const source = computed(() => sources.value.find(row => row.id === sourceId.value))
const sourceError = ref('')
const loadingSources = ref(false)
const mode = ref<'search' | 'popular' | 'latest'>('search')
const modes = computed(() => [
  { title: '关键词', value: 'search' },
  { title: '热门', value: 'popular' },
  ...(source.value?.supports_latest ? [{ title: '最新', value: 'latest' }] : []),
])
const query = ref(props.keyword)
const searchPage = ref(0)
const hasNext = ref(false)
const results = ref<SuwayomiManga[]>([])
const searching = ref(false)
const searchError = ref('')
const retryPage = ref(1)
const searchPanel = ref<HTMLElement>()
const canSearch = computed(() => !!source.value && (mode.value !== 'search' || !!query.value?.trim()))
const emptyText = computed(() => {
  if (loadingSources.value) return '正在加载扩展源…'
  if (!sources.value.length) return '请在 Suwayomi 安装扩展，再刷新扩展源。'
  if (searchPage.value) return '本页没有找到漫画'
  if (mode.value !== 'search') return '点击检索，浏览所选扩展源的漫画。'
  return query.value?.trim() ? '确认扩展源后点击检索。' : '选择扩展源，输入漫画名后检索。'
})

// 条件变化立即作废在途请求。翻页失败则保留原页和重试目标。
let searchSeq = 0
function resetSearch() {
  searchSeq++
  results.value = []
  searchPage.value = 0
  hasNext.value = false
  searching.value = false
  searchError.value = ''
}
watch([sourceId, mode, query], resetSearch, { flush: 'sync' })
watch(
  source,
  current => {
    if (mode.value === 'latest' && !current?.supports_latest) mode.value = 'search'
  },
  { flush: 'sync' },
)
async function loadSources() {
  if (loadingSources.value) return
  loadingSources.value = true
  sourceError.value = ''
  try {
    const data = await api.listSources()
    sources.value = data || []
    if (!source.value) sourceId.value = sources.value[0]?.id || ''
  } catch (err) {
    sourceError.value = suwayomiError(err, '获取扩展源失败')
  } finally {
    loadingSources.value = false
  }
}
async function runSearch(page = 1) {
  if (!canSearch.value || searching.value || loadingSources.value) return
  const seq = ++searchSeq
  searching.value = true
  searchError.value = ''
  retryPage.value = page
  try {
    const data = await api.search({
      source_id: sourceId.value,
      q: mode.value === 'search' ? query.value.trim() : '',
      page,
      mode: mode.value,
    })
    if (seq !== searchSeq) return
    results.value = data.items || []
    hasNext.value = data.has_next_page
    if (searchPage.value && props.active) searchPanel.value?.scrollIntoView?.({ block: 'start' })
    searchPage.value = page
  } catch (err) {
    if (seq === searchSeq) searchError.value = suwayomiError(err, '在线检索失败')
  } finally {
    if (seq === searchSeq) searching.value = false
  }
}

function onFollow(id: number, followed: boolean) {
  for (const book of results.value) if (book.id === id) book.in_library = followed
}
function onProgress(id: number, delta: number) {
  updateUnread(results.value, id, delta)
}
defineExpose({ onFollow, onProgress })
onMounted(loadSources)
</script>

<template>
  <VCard v-if="active" class="pa-3 pa-md-4">
    <div ref="searchPanel" class="search-tools" :class="{ 'browse-mode': mode !== 'search' }">
      <VAutocomplete
        v-model="sourceId"
        :items="sources"
        :item-title="(s: SuwayomiSource) => (s.name ? [s.name, s.lang].filter(Boolean).join(' · ') : String(s))"
        item-value="id"
        :loading="loadingSources"
        :mobile-layout="false"
        label="扩展源"
        no-data-text="没有匹配的扩展源"
        density="compact"
        hide-details
      />
      <VBtn
        icon="mdi-refresh"
        variant="text"
        size="small"
        title="刷新扩展源"
        aria-label="刷新扩展源"
        :loading="loadingSources"
        @click="loadSources"
      />
      <VSelect
        v-model="mode"
        class="mode"
        :items="modes"
        label="检索模式"
        :mobile-layout="false"
        density="compact"
        hide-details
      />
      <VTextField
        v-if="mode === 'search'"
        v-model="query"
        :mobile-layout="false"
        placeholder="输入漫画名"
        aria-label="搜索漫画名"
        clearable
        density="compact"
        hide-details
        @keyup.enter="runSearch()"
      />
      <VBtn
        color="primary"
        prepend-icon="mdi-magnify"
        :disabled="!canSearch || loadingSources"
        :loading="searching"
        @click="runSearch()"
        >检索</VBtn
      >
    </div>
    <VAlert v-if="sourceError" type="error" variant="tonal" class="mt-3"
      >{{ sourceError }}<VBtn variant="text" @click="loadSources">重试</VBtn></VAlert
    >
    <VAlert v-if="searchError" type="error" variant="tonal" class="mt-3"
      >{{ searchError }}<VBtn variant="text" @click="runSearch(retryPage)">重试</VBtn></VAlert
    >
    <SuwayomiGrid
      v-if="results.length || searching"
      class="mt-4"
      :items="results"
      search
      :source="source?.name"
      :loading="searching"
    />
    <div v-else-if="!sourceError && !searchError" class="empty mt-4">
      <VIcon icon="mdi-book-search-outline" size="40" />
      <span class="mp-empty-bubble">{{ emptyText }}</span>
    </div>
    <!-- 接口只返回是否有下一页，没有总页数，因此不能直接用 ShelfPager，只沿用它的版式。 -->
    <nav v-if="searchPage && (searchPage > 1 || hasNext)" class="search-pager" aria-label="检索结果分页">
      <div class="search-pager__pages">
        <VBtn
          variant="text"
          density="comfortable"
          prepend-icon="mdi-chevron-left"
          :disabled="searchPage <= 1 || searching || loadingSources"
          @click="runSearch(searchPage - 1)"
          >上一页</VBtn
        >
        <VBtn
          variant="text"
          density="comfortable"
          append-icon="mdi-chevron-right"
          :disabled="!hasNext || searching || loadingSources"
          @click="runSearch(searchPage + 1)"
          >下一页</VBtn
        >
      </div>
      <span class="search-pager__count num">第 {{ searchPage }} 页</span>
    </nav>
  </VCard>
</template>
<style scoped>
.search-tools {
  display: grid;
  gap: 0.75rem;
  align-items: center;
  padding-block-end: 0.75rem;
  border-block-end: 1px solid var(--mp-ink);
  grid-template-columns: minmax(10rem, 1fr) auto 9rem minmax(10rem, 1.5fr) auto;
  scroll-margin-top: 5rem;
}
.search-tools.browse-mode {
  grid-template-columns: minmax(10rem, 1fr) auto 9rem auto;
}
.search-tools > * {
  min-width: 0;
}
.search-pager {
  display: grid;
  justify-items: center;
  gap: 4px;
  margin-block-start: 1.25rem;
}
.search-pager__pages {
  display: flex;
  gap: 0.5rem;
}
.search-pager__count {
  color: var(--mp-ink-muted);
  font-size: var(--mp-text-caption);
}
@container (max-width: 46rem) {
  .search-tools,
  .search-tools.browse-mode {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.75rem 0.5rem;
  }
  .search-tools:not(.browse-mode) .mode {
    grid-column: 1/-1;
  }
}
</style>
