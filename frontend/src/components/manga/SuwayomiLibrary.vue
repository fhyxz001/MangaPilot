<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { mangaSuwayomiApi as api, type SuwayomiCategory, type SuwayomiManga } from '@/api/mangaSuwayomi'
import CoverSizeControl from './CoverSizeControl.vue'
import SuwayomiGrid from './SuwayomiGrid.vue'
import { suwayomiError, updateUnread } from './suwayomi'

/** 书架只负责当前分类和本地筛选，检索入口由上层打开。 */
defineProps<{ active: boolean }>()
const emit = defineEmits<{ search: [] }>()
const notice = ref<{ type: 'success' | 'info' | 'error'; text: string }>()
const library = ref<SuwayomiManga[]>([])
const categories = ref<SuwayomiCategory[]>([])
const category = ref<number | null>(null)
const filter = ref('')
const unreadOnly = ref(false)
const loadingLibrary = ref(false)
const updating = ref(false)
const libraryError = ref('')
const unread = computed(() => library.value.filter(book => book.unread_count > 0).length)
const visibleBooks = computed(() => {
  const term = filter.value?.trim().toLowerCase()
  return library.value.filter(
    book =>
      (!unreadOnly.value || book.unread_count > 0) &&
      (!term ||
        [book.title, book.author, book.artist, book.source_name].some(field => field?.toLowerCase().includes(term))),
  )
})
function clearFilter() {
  filter.value = ''
  unreadOnly.value = false
}

// 切换分类或追更后，只采纳最后一次加载的快照。
let librarySeq = 0
watch(category, () => {
  clearFilter()
  library.value = []
  notice.value = undefined
  void loadLibrary()
})
async function loadLibrary() {
  const seq = ++librarySeq
  loadingLibrary.value = true
  libraryError.value = ''
  try {
    const data = await api.listLibrary(category.value)
    if (seq !== librarySeq) return
    categories.value = data.categories || []
    library.value = data.items || []
  } catch (err) {
    if (seq === librarySeq) libraryError.value = suwayomiError(err, '书架加载失败')
  } finally {
    if (seq === librarySeq) loadingLibrary.value = false
  }
}

async function triggerLibraryUpdate() {
  if (updating.value) return
  const selected = category.value
  updating.value = true
  notice.value = undefined
  try {
    const result = await api.updateLibrary(selected)
    if (selected !== category.value) return
    notice.value = {
      type: result.is_running ? 'success' : 'info',
      text: result.is_running
        ? '已提交检查，书架更新正在运行。稍后刷新书架查看结果。'
        : '已提交检查，当前没有运行中的更新任务',
    }
  } catch (err) {
    if (selected === category.value) notice.value = { type: 'error', text: suwayomiError(err, '触发书架更新失败') }
  } finally {
    updating.value = false
  }
}

function onFollow(id: number, followed: boolean) {
  if (!followed) library.value = library.value.filter(book => book.id !== id)
  // 新加入的漫画可能不属于当前分类，以服务器列表为准。
  void loadLibrary()
}
function onProgress(id: number, delta: number) {
  updateUnread(library.value, id, delta)
  if (loadingLibrary.value) void loadLibrary()
}
defineExpose({ onFollow, onProgress })
onMounted(loadLibrary)
</script>

<template>
  <VCard v-if="active" class="pa-3 pa-md-4">
    <div class="library-tools">
      <VSelect
        v-model="category"
        :items="[{ id: null, name: '全部分类' }, ...categories]"
        item-title="name"
        item-value="id"
        label="分类"
        :mobile-layout="false"
        density="compact"
        hide-details
      />
      <VTextField
        v-model="filter"
        class="library-query"
        :mobile-layout="false"
        prepend-inner-icon="mdi-magnify"
        placeholder="筛选书名、作者或来源"
        aria-label="筛选书架"
        clearable
        density="compact"
        hide-details
      />
      <div class="d-flex align-center gap-1">
        <VBtn
          variant="text"
          icon="mdi-refresh"
          size="small"
          aria-label="刷新书架"
          title="刷新书架"
          :loading="loadingLibrary"
          @click="loadLibrary"
        />
        <VBtn color="primary" prepend-icon="mdi-cloud-sync-outline" :loading="updating" @click="triggerLibraryUpdate"
          >检查更新</VBtn
        >
      </div>
    </div>
    <!-- 加载失败时没有可统计的书目，不显示 0 部。 -->
    <div
      v-if="library.length || loadingLibrary"
      class="d-flex flex-wrap align-center justify-space-between gap-2 mb-3"
    >
      <span class="num text-caption text-medium-emphasis">{{
        library.length ? `显示 ${visibleBooks.length} / ${library.length} 部` : '正在加载书架…'
      }}</span>
      <div class="d-flex flex-wrap align-center gap-3">
        <CoverSizeControl />
        <VChip
          :aria-pressed="unreadOnly"
          :color="unreadOnly ? 'primary' : undefined"
          :prepend-icon="unreadOnly ? 'mdi-check' : 'mdi-book-open-outline'"
          size="small"
          @click="unreadOnly = !unreadOnly"
          >只看未读 · {{ unread }}</VChip
        >
      </div>
    </div>
    <VAlert v-if="notice" :type="notice.type" variant="tonal" closable class="mb-3" @click:close="notice = undefined">{{
      notice.text
    }}</VAlert>
    <VAlert v-if="libraryError" type="error" variant="tonal" class="mb-3"
      >{{ libraryError }}<VBtn variant="text" @click="loadLibrary">重试</VBtn></VAlert
    >
    <SuwayomiGrid v-if="visibleBooks.length || loadingLibrary" :items="visibleBooks" :loading="loadingLibrary" />
    <div v-else-if="!libraryError" class="empty">
      <VIcon icon="mdi-bookshelf" size="40" />
      <template v-if="library.length"
        ><span class="mp-empty-bubble">没有匹配的漫画</span
        ><VBtn variant="tonal" @click="clearFilter">清除筛选</VBtn></template
      >
      <template v-else-if="category !== null"
        ><span class="mp-empty-bubble">此分类暂无漫画</span
        ><VBtn variant="tonal" @click="category = null">查看全部分类</VBtn></template
      >
      <template v-else
        ><span class="mp-empty-bubble">在「在线检索」中选择漫画，点击「加入追更」即可放入书架。</span
        ><VBtn color="primary" @click="emit('search')">去检索漫画</VBtn></template
      >
    </div>
  </VCard>
</template>
<style scoped>
.library-tools {
  display: grid;
  gap: 0.75rem;
  align-items: center;
  margin-block-end: 0.75rem;
  padding-block-end: 0.75rem;
  border-block-end: 1px solid var(--mp-ink);
  grid-template-columns: minmax(9rem, 1fr) minmax(12rem, 2fr) auto;
}
.library-tools > * {
  min-width: 0;
}
@container (max-width: 46rem) {
  .library-tools {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0.5rem;
  }
  .library-query {
    grid-row: 2;
    grid-column: 1/-1;
  }
}
@container (max-width: 21rem) {
  .library-tools {
    grid-template-columns: minmax(0, 1fr);
  }
  .library-tools > div:last-child {
    justify-content: space-between;
  }
}
</style>
