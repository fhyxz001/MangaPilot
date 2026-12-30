<script setup lang="ts">
import ShelfHeader from '@/components/manga/ShelfHeader.vue'
import MoreActions from '@/components/manga/MoreActions.vue'
import BatchRename from '@/components/manga/BatchRename.vue'
import LocalDeleteDialog from '@/components/manga/LocalDeleteDialog.vue'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import SmartShelves from '@/components/manga/SmartShelves.vue'
import ShelfTasks from '@/components/manga/ShelfTasks.vue'
import ShelfReview from '@/components/manga/ShelfReview.vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { useRouter } from 'vue-router'
import {
  MANGA_READING_STATUS_LABELS,
  formatBytes,
  mangaApi,
  type DuplicateGroup,
  type MangaItem,
  type MangaSeries,
  type MangaSettings,
  type MangaStats,
} from '@/api/manga'

const router = useRouter()

const activeTab = ref<'shelf' | 'corrupt' | 'duplicates' | 'review' | 'tasks'>('shelf')
const loading = ref(false)
const stats = ref<MangaStats | null>(null)
const seriesList = ref<MangaSeries[]>([])
const totalSeries = ref(0)
const page = ref(1)
const pageSize = 24

const FILTER_STATE_KEY = 'mangapilot.shelf-filters.v1'
type Filters = Record<string, string | number | boolean>

function readPersistedFilters(): {
  q?: string
  status?: string
  reading_status?: string
  storage?: string
  tag?: string
  rating?: string
  sort?: string
  advanced?: Filters
} {
  try {
    const raw = JSON.parse(sessionStorage.getItem(FILTER_STATE_KEY) || '{}')
    return raw && typeof raw === 'object' ? raw : {}
  } catch {
    return {}
  }
}

const persisted = readPersistedFilters()
const searchQuery = ref(persisted.q || '')
const statusFilter = ref(persisted.status || 'all')
const readingStatusFilter = ref(persisted.reading_status || 'all')
const storageFilter = ref(persisted.storage || 'all')
const tagFilter = ref(persisted.tag || '')
const ratingRange = ref(persisted.rating || 'all')
const sortBy = ref(persisted.sort || 'updated_at')
const advanced = ref<Filters>(persisted.advanced && typeof persisted.advanced === 'object' ? persisted.advanced : {})
const mobileFiltersOpen = ref(false)

const ratingBounds = computed<{ min_rating?: number; max_rating?: number }>(() => {
  if (ratingRange.value === '8+') return { min_rating: 8 }
  if (ratingRange.value === '7-8') return { min_rating: 7, max_rating: 8 }
  if (ratingRange.value === '<7') return { max_rating: 7 }
  return {}
})

const filters = computed(() => ({
  ...advanced.value,
  ...ratingBounds.value,
  q: searchQuery.value || '',
  status: statusFilter.value,
  reading_status: readingStatusFilter.value,
  storage: storageFilter.value,
  tag: tagFilter.value || '',
  sort: sortBy.value,
}))

const hasActiveFilters = computed(() =>
  Boolean(
    searchQuery.value.trim() ||
      statusFilter.value !== 'all' ||
      readingStatusFilter.value !== 'all' ||
      storageFilter.value !== 'all' ||
      tagFilter.value.trim() ||
      ratingRange.value !== 'all' ||
      Object.keys(advanced.value).length,
  ),
)

const knownTags = computed(() => {
  const set = new Set<string>()
  if (tagFilter.value.trim()) set.add(tagFilter.value.trim())
  for (const s of seriesList.value) for (const t of s.tags || []) if (t) set.add(t)
  return [...set].slice(0, 24)
})

function persistFilters() {
  try {
    sessionStorage.setItem(
      FILTER_STATE_KEY,
      JSON.stringify({
        q: searchQuery.value,
        status: statusFilter.value,
        reading_status: readingStatusFilter.value,
        storage: storageFilter.value,
        tag: tagFilter.value,
        rating: ratingRange.value,
        sort: sortBy.value,
        advanced: advanced.value,
      }),
    )
  } catch {
    // 忽略隐私模式写入失败
  }
}

function resetAllFilters() {
  clearSelection()
  advanced.value = {}
  searchQuery.value = ''
  statusFilter.value = 'all'
  readingStatusFilter.value = 'all'
  storageFilter.value = 'all'
  tagFilter.value = ''
  ratingRange.value = 'all'
  sortBy.value = 'updated_at'
  persistFilters()
  search()
}
const picking = ref(false)
const follow = ref<InstanceType<typeof MangaFollow>>()
const organize = ref<InstanceType<typeof BatchRename>>()
const deleteDialog = ref<InstanceType<typeof LocalDeleteDialog>>()
async function afterDelete() {
  clearSelection()
  await afterRename()
  if (page.value > 1 && !seriesList.value.length) page.value = Math.max(1, Math.ceil(totalSeries.value / pageSize))
}
const selectedIds = ref<number[]>([])
const allOnPage = computed(
  () => seriesList.value.length > 0 && seriesList.value.every(row => selectedIds.value.includes(row.id)),
)
function togglePage() {
  const ids = new Set(seriesList.value.map(row => row.id))
  selectedIds.value = allOnPage.value
    ? selectedIds.value.filter(id => !ids.has(id))
    : [...new Set([...selectedIds.value, ...ids])]
}
function clearSelection() {
  picking.value = false
  selectedIds.value = []
}
function setFilters({ q, status, reading_status, storage, tag, sort, min_rating, max_rating, ...rest }: Filters) {
  clearSelection()
  advanced.value = rest
  searchQuery.value = String(q || '')
  tagFilter.value = String(tag || '')
  if (min_rating === 8 && max_rating == null) ratingRange.value = '8+'
  else if (min_rating === 7 && max_rating === 8) ratingRange.value = '7-8'
  else if (min_rating == null && max_rating === 7) ratingRange.value = '<7'
  else {
    ratingRange.value = 'all'
    if (min_rating != null) advanced.value.min_rating = min_rating
    if (max_rating != null) advanced.value.max_rating = max_rating
  }
  const newStatus = String(status || 'all')
  const newReading = String(reading_status || 'all')
  const newStorage = String(storage || 'all')
  const newSort = String(sort || 'updated_at')
  const changed =
    statusFilter.value !== newStatus ||
    readingStatusFilter.value !== newReading ||
    storageFilter.value !== newStorage ||
    sortBy.value !== newSort
  statusFilter.value = newStatus
  readingStatusFilter.value = newReading
  storageFilter.value = newStorage
  sortBy.value = newSort
  persistFilters()
  if (!changed) search()
}
async function afterRename() {
  await Promise.all([loadStats(), loadSeries()])
}

const corruptItems = ref<MangaItem[]>([])
const duplicateGroups = ref<DuplicateGroup[]>([])

const settingsDialog = ref(false)
const settingsForm = ref<MangaSettings | null>(null)
const libraryDirsText = ref('')
const targetTagsText = ref('')
const scrapingAll = ref(false)

let listRequest = 0
const review = ref<InstanceType<typeof ShelfReview>>()
const tasksRevision = ref(0)

const isScanning = computed(() => Boolean(stats.value?.scan?.running))
const isScraping = computed(() => Boolean(stats.value?.scrape?.running))
const isBusy = computed(() => isScanning.value || isScraping.value)
const scanProgressPercent = computed(() => {
  const s = stats.value?.scan
  if (!s || !s.total_discovered) return 0
  return Math.min(100, Math.round(((s.scanned + s.skipped) / s.total_discovered) * 100))
})
const scrapeProgressPercent = computed(() => {
  const s = stats.value?.scrape
  if (!s || !s.total) return 0
  return Math.min(100, Math.round((s.processed / s.total) * 100))
})

// 任务期间只取对应进度。全部结束后才刷新统计和当前列表。
const poll = useVisiblePolling(async () => {
  const current = stats.value
  if (!current) return false
  if (current.scan.running) current.scan = await mangaApi.getScanStatus()
  if (current.scrape.running) current.scrape = await mangaApi.getScrapeStatus()
  if (!isBusy.value) await Promise.all([loadStats(), loadActiveTab()])
  return isBusy.value
})

async function loadStats() {
  stats.value = await mangaApi.getStats()
  poll(isBusy.value)
}

async function loadSeries() {
  const request = ++listRequest
  loading.value = true
  try {
    const res = await mangaApi.listSeries({
      ...advanced.value,
      ...ratingBounds.value,
      q: searchQuery.value || undefined,
      status: statusFilter.value,
      reading_status: readingStatusFilter.value !== 'all' ? readingStatusFilter.value : undefined,
      storage: storageFilter.value !== 'all' ? storageFilter.value : undefined,
      tag: tagFilter.value.trim() || undefined,
      sort: sortBy.value,
      page: page.value,
      count: pageSize,
    })
    if (request !== listRequest) return
    seriesList.value = res.items
    totalSeries.value = res.total
  } finally {
    if (request === listRequest) loading.value = false
  }
}

async function loadCorrupt() {
  loading.value = true
  try {
    const res = await mangaApi.listItems({ is_corrupt: true, missing: false, page: 1, count: 100 })
    corruptItems.value = res.items
  } finally {
    loading.value = false
  }
}

async function loadDuplicates() {
  loading.value = true
  try {
    duplicateGroups.value = await mangaApi.listDuplicates()
  } finally {
    loading.value = false
  }
}

async function loadActiveTab() {
  if (activeTab.value === 'shelf') await loadSeries()
  else if (activeTab.value === 'corrupt') await loadCorrupt()
  else if (activeTab.value === 'duplicates') await loadDuplicates()
  else if (activeTab.value === 'review') await review.value?.load()
}

async function triggerScan(force = false) {
  const status = await mangaApi.triggerScan({ force })
  if (stats.value) stats.value.scan = { ...stats.value.scan, ...status }
  else await loadStats()
  tasksRevision.value++
  poll()
}

async function purgeMissing() {
  await mangaApi.purgeMissing()
  await loadStats()
  await loadActiveTab()
}

async function scrapeAllUnmatched() {
  if (scrapingAll.value || isScraping.value) return
  scrapingAll.value = true
  try {
    const status = await mangaApi.scrapeAll()
    if (stats.value) stats.value.scrape = { ...stats.value.scrape, ...status }
    else await loadStats()
    tasksRevision.value++
    poll()
  } finally {
    scrapingAll.value = false
  }
}

async function openSettings() {
  const cfg = await mangaApi.getSettings()
  settingsForm.value = { ...cfg }
  libraryDirsText.value = (cfg.library_dirs || []).join('\n')
  targetTagsText.value = (cfg.ingest_target_tags || []).join(', ')
  settingsDialog.value = true
}

async function saveSettings() {
  if (!settingsForm.value) return
  settingsForm.value.library_dirs = libraryDirsText.value
    .split('\n')
    .map(s => s.trim())
    .filter(Boolean)
  settingsForm.value.ingest_target_tags = targetTagsText.value
    .split(/[,，]/)
    .map(s => s.trim())
    .filter(Boolean)
  await mangaApi.saveSettings(settingsForm.value)
  settingsDialog.value = false
  await loadStats()
}

function startSelection(id: number) {
  picking.value = true
  selectedIds.value = [id]
}

function openSeries(id: number) {
  if (picking.value) {
    selectedIds.value = selectedIds.value.includes(id)
      ? selectedIds.value.filter(value => value !== id)
      : [...selectedIds.value, id]
    return
  }
  router.push({ path: '/manga/detail', query: { id: String(id) } })
}

async function convertSingleToCbz(itemId: number) {
  await mangaApi.convertItemToCbz(itemId)
  await loadActiveTab()
  await loadStats()
}

watch(activeTab, () => {
  clearSelection()
  loadActiveTab()
})

function clearSearch() {
  searchQuery.value = ''
  search()
}

function search() {
  clearSelection()
  if (activeTab.value !== 'shelf') {
    activeTab.value = 'shelf'
    page.value = 1
  } else if (page.value !== 1) page.value = 1
  else void loadSeries()
}
watch([statusFilter, readingStatusFilter, storageFilter, ratingRange, sortBy], () => {
  persistFilters()
  search()
})
watch([searchQuery, tagFilter], persistFilters)
watch(page, loadSeries)
let activated = false
// 从管理看板进入时直达对应的处理列表。
function loadShelf() {
  const tab = router.currentRoute?.value.query.tab
  const target = tab === 'corrupt' || tab === 'duplicates' || tab === 'review' ? tab : 'shelf'
  void loadStats()
  if (activeTab.value === target) void loadActiveTab()
  else activeTab.value = target
}
onMounted(loadShelf)
onActivated(() => {
  // 从详情或入库页返回时同步人工调整，首次挂载不重复请求。
  if (activated) {
    tasksRevision.value++
    if (router.currentRoute?.value.query.tab) loadShelf()
    else void Promise.all([loadStats(), loadActiveTab()])
  }
  activated = true
})
</script>

<template>
  <div class="manga-shelf-page pa-2 pa-md-4">
    <VCard class="pa-3 pa-md-4 mb-3">
      <ShelfHeader>
        <VBtn color="primary" prepend-icon="mdi-refresh" :loading="isScanning" @click="triggerScan(false)"
          >增量扫描</VBtn
        >
        <MoreActions label="书架工具">
          <VListItem title="漫画管理" prepend-icon="mdi-view-dashboard-outline" to="/manga/manage" />
          <VListItem title="下载入库" prepend-icon="mdi-inbox-arrow-down" to="/manga/ingest" />
          <VListItem title="追更管理" prepend-icon="mdi-bell-outline" @click="follow?.show()" />
          <VDivider class="my-1" />
          <VListItem title="全量扫描" prepend-icon="mdi-radar" :disabled="isScanning" @click="triggerScan(true)" />
          <VListItem
            title="刮削未匹配漫画"
            prepend-icon="mdi-auto-fix"
            :disabled="scrapingAll || isScraping"
            @click="scrapeAllUnmatched"
          />
          <VListItem
            v-if="!picking"
            title="全库批量整理"
            prepend-icon="mdi-file-edit-outline"
            @click="organize?.show()"
          />
          <VListItem
            v-if="stats?.missing_count"
            :title="`缺失记录移至回收站（${stats.missing_count}）`"
            prepend-icon="mdi-broom"
            @click="purgeMissing"
          />
          <VDivider class="my-1" />
          <VListItem title="漫画设置" prepend-icon="mdi-cog-outline" @click="openSettings" />
        </MoreActions>
      </ShelfHeader>
      <div class="d-flex flex-wrap align-center gap-x-4 gap-y-1 text-caption text-medium-emphasis num">
        <span>{{ stats?.series_count ?? 0 }} 部系列</span><span>{{ stats?.item_count ?? 0 }} 卷 / 话</span>
        <span>{{ formatBytes(stats?.total_size ?? 0) }}</span
        ><span>ComicInfo {{ stats?.comicinfo_count ?? 0 }}</span>
      </div>
    </VCard>
    <MangaFollow ref="follow" hide-trigger />
    <BatchRename
      v-if="!picking || selectedIds.length"
      :key="picking ? 'selected' : 'all'"
      ref="organize"
      :series-ids="selectedIds"
      hide-trigger
      @changed="afterRename"
    />

    <!-- 扫描进度条 -->
    <VAlert
      v-if="isScanning || stats?.scan?.error"
      :type="stats?.scan?.error ? 'error' : 'info'"
      variant="tonal"
      class="mb-3"
    >
      <div v-if="isScanning">
        <div class="d-flex justify-space-between mb-1 text-body-2">
          <span>正在扫描：{{ stats?.scan?.current_path || '准备中...' }}</span>
          <span>
            {{ (stats?.scan?.scanned ?? 0) + (stats?.scan?.skipped ?? 0) }} /
            {{ stats?.scan?.total_discovered ?? 0 }} （新增 {{ stats?.scan?.added ?? 0 }} / 跳过
            {{ stats?.scan?.skipped ?? 0 }} / 坏包 {{ stats?.scan?.corrupt ?? 0 }}）
          </span>
        </div>
        <VProgressLinear :model-value="scanProgressPercent" color="primary" rounded height="6" />
      </div>
      <div v-else>最近扫描错误：{{ stats?.scan?.error }}</div>
    </VAlert>

    <!-- 刮削进度条 -->
    <VAlert
      v-if="isScraping || stats?.scrape?.error"
      :type="stats?.scrape?.error ? 'error' : 'info'"
      variant="tonal"
      class="mb-3"
    >
      <div v-if="isScraping">
        <div class="d-flex justify-space-between mb-1 text-body-2">
          <span>正在检索元数据：{{ stats?.scrape?.current_title || '准备中...' }}</span>
          <span>
            {{ stats?.scrape?.processed ?? 0 }} / {{ stats?.scrape?.total ?? 0 }} （匹配
            {{ stats?.scrape?.matched ?? 0 }} / 未命中 {{ stats?.scrape?.missed ?? 0 }}）
          </span>
        </div>
        <VProgressLinear :model-value="scrapeProgressPercent" color="secondary" rounded height="6" />
      </div>
      <div v-else>最近刮削错误：{{ stats?.scrape?.error }}</div>
    </VAlert>

    <!-- 操作栏 -->
    <VCard class="mb-4 pa-3">
      <VTabs v-model="activeTab" density="compact" show-arrows color="primary">
        <VTab value="shelf">书架（{{ totalSeries }}）</VTab>
        <VTab value="corrupt">坏包（{{ stats?.corrupt_count ?? 0 }}）</VTab>
        <VTab value="duplicates">重复（{{ stats?.duplicate_count ?? 0 }}）</VTab>
        <VTab value="review">待整理中心</VTab>
        <VTab value="tasks">任务中心</VTab>
      </VTabs>
      <div v-if="activeTab === 'shelf'" class="shelf-toolbar mt-3 mb-2">
        <div class="shelf-search">
          <VTextField
            v-model="searchQuery"
            placeholder="搜索漫画、作者或标签"
            aria-label="搜索漫画、别名、作者或标签"
            prepend-inner-icon="mdi-magnify"
            density="compact"
            hide-details
            clearable
            class="shelf-query"
            @click:prepend-inner="search"
            @keyup.enter="search"
            @click:clear="clearSearch"
          />
          <VSelect
            v-model="sortBy"
            :items="[
              { title: '最近阅读', value: 'last_read' },
              { title: '最近更新', value: 'updated_at' },
              { title: '评分', value: 'rating' },
              { title: '标题', value: 'title' },
              { title: '最新收录', value: 'created_at' },
              { title: '空间从大到小', value: 'size' },
              { title: '年份', value: 'year' },
            ]"
            density="compact"
            hide-details
            aria-label="书架排序"
          />
          <VBtn
            class="d-md-none"
            variant="outlined"
            size="small"
            prepend-icon="mdi-filter-variant"
            :aria-expanded="mobileFiltersOpen"
            @click="mobileFiltersOpen = !mobileFiltersOpen"
          >
            筛选
          </VBtn>
        </div>

        <div class="shelf-filter-row" :class="{ 'shelf-filter-row--open': mobileFiltersOpen }">
          <div class="filter-group" role="group" aria-label="阅读状态">
            <span class="filter-label">状态</span>
            <VChip
              v-for="opt in [
                { label: '全部', value: 'all' },
                { label: '在追', value: 'reading' },
                { label: '完结', value: 'completed' },
                { label: '弃坑', value: 'dropped' },
              ]"
              :key="opt.value"
              size="small"
              class="filter-chip"
              :class="{ 'is-selected': readingStatusFilter === opt.value }"
              @click="readingStatusFilter = opt.value"
            >
              {{ opt.label }}
            </VChip>
          </div>

          <div class="filter-group" role="group" aria-label="存储位置">
            <span class="filter-label">位置</span>
            <VChip
              v-for="opt in [
                { label: '全部', value: 'all' },
                { label: '本地', value: 'local' },
                { label: '115 云书架', value: 'cloud115' },
              ]"
              :key="opt.value"
              size="small"
              class="filter-chip"
              :class="{ 'is-selected': storageFilter === opt.value }"
              @click="storageFilter = opt.value"
            >
              {{ opt.label }}
            </VChip>
          </div>

          <div class="filter-group" role="group" aria-label="评分区间">
            <span class="filter-label">评分</span>
            <VChip
              v-for="opt in [
                { label: '全部', value: 'all' },
                { label: '8+', value: '8+' },
                { label: '7–8', value: '7-8' },
                { label: '<7', value: '<7' },
              ]"
              :key="opt.value"
              size="small"
              class="filter-chip"
              :class="{ 'is-selected': ratingRange === opt.value }"
              @click="ratingRange = opt.value"
            >
              {{ opt.label }}
            </VChip>
          </div>

          <div class="filter-group filter-tag-group">
            <span class="filter-label">标签</span>
            <VCombobox
              v-model="tagFilter"
              :items="knownTags"
              placeholder="输入或选择标签"
              density="compact"
              hide-details
              clearable
              style="min-width: 140px; max-width: 220px"
              @keyup.enter="search"
              @update:model-value="search"
            />
          </div>

          <VBtn v-if="hasActiveFilters" size="small" variant="text" prepend-icon="mdi-close" @click="resetAllFilters">
            清空筛选
          </VBtn>
        </div>
      </div>
      <SmartShelves v-if="activeTab === 'shelf'" :filters="filters" @apply="setFilters" />
    </VCard>

    <!-- 书架网格 -->
    <div v-if="activeTab === 'shelf'">
      <LocalDeleteDialog ref="deleteDialog" @changed="afterDelete" />
      <div class="d-flex flex-wrap align-center gap-2 mb-3">
        <span class="mp-canvas-pill num text-body-2">{{
          picking ? `已选 ${selectedIds.length} 部` : `共 ${totalSeries} 部`
        }}</span>
        <VSpacer />
        <template v-if="picking">
          <VBtn size="small" variant="text" :disabled="loading" @click="togglePage">{{
            allOnPage ? '取消本页' : '全选本页'
          }}</VBtn>
          <MoreActions v-if="selectedIds.length" label="批量操作">
            <VListItem
              title="管理所选"
              prepend-icon="mdi-view-dashboard-outline"
              :to="{ path: '/manga/manage', query: { tab: 'collection', ids: selectedIds.join(',') } }"
            />
            <VListItem title="批量整理" prepend-icon="mdi-file-edit-outline" @click="organize?.show()" />
            <VDivider class="my-1" />
            <VListItem
              title="删除所选"
              class="text-error"
              prepend-icon="mdi-delete-outline"
              @click="deleteDialog?.open({ series_ids: selectedIds })"
            />
          </MoreActions>
          <VBtn
            size="small"
            icon="mdi-close"
            variant="text"
            title="退出多选"
            aria-label="退出多选"
            @click="clearSelection"
          />
        </template>
        <VBtn
          v-else
          size="small"
          variant="tonal"
          prepend-icon="mdi-checkbox-multiple-marked-outline"
          @click="picking = true"
          >多选系列</VBtn
        >
      </div>
      <VProgressLinear v-if="loading" indeterminate color="primary" class="mb-3" />
      <VRow v-if="seriesList.length > 0" dense>
        <VCol v-for="series in seriesList" :key="series.id" cols="6" sm="4" md="3" lg="2">
          <VCard class="h-100 cursor-pointer manga-card" hover @click="openSeries(series.id)">
            <div class="manga-cover-wrap">
              <VCheckboxBtn
                v-if="picking"
                v-model="selectedIds"
                :value="series.id"
                :aria-label="`选择 ${series.title}`"
                class="pick-series bg-surface rounded-circle"
                color="primary"
                @click.stop
              />
              <VImg v-if="series.cover_url" :src="series.cover_url" cover aspect-ratio="0.7">
                <template #placeholder>
                  <div class="d-flex align-center justify-center fill-height bg-surface-variant">
                    <VIcon icon="mdi-book-open-page-variant" size="36" color="grey" />
                  </div>
                </template>
              </VImg>
              <div v-else class="d-flex align-center justify-center bg-surface-variant" style="aspect-ratio: 0.7">
                <VIcon icon="mdi-book-open-page-variant-outline" size="42" color="grey" />
              </div>
              <div class="manga-badges">
                <span class="mp-speech-badge">
                  {{ MANGA_READING_STATUS_LABELS[series.reading_status || 'reading'] || '在追' }}
                </span>
                <span v-if="series.corrupt_count > 0" class="mp-speech-badge"> 坏包 {{ series.corrupt_count }} </span>
                <span v-if="series.duplicate_count > 0" class="mp-speech-badge">
                  重复 {{ series.duplicate_count }}
                </span>
                <span v-if="series.archived_count" class="mp-speech-badge"> 已归档 </span>
              </div>
              <div v-if="series.item_count" class="manga-hover-bar">
                <span class="mp-speech-badge num">{{ series.item_count }} 卷/话</span>
              </div>
            </div>
            <VCardText class="pa-2">
              <div class="text-subtitle-2 font-weight-medium text-truncate" :title="series.title">
                {{ series.title_zh || series.title }}
              </div>
              <div class="text-caption text-medium-emphasis text-truncate">
                {{ series.authors.length ? series.authors.join(' / ') : '未知作者' }}
              </div>
              <div class="d-flex align-center justify-space-between text-caption mt-1">
                <span v-if="series.item_count"
                  >{{ series.item_count }} 卷/话 · {{ formatBytes(series.total_size) }}</span
                >
                <span v-else-if="series.archived_count" class="text-info"> 已归档 {{ series.archived_count }} 项 </span>
                <span v-else>0 卷/话</span>
                <span v-if="series.rating" class="text-amber-darken-2">★ {{ series.rating }}</span>
                <MoreActions v-if="!picking" compact :label="`${series.title} 的操作`">
                  <VListItem title="查看详情" prepend-icon="mdi-book-open-outline" @click="openSeries(series.id)" />
                  <VListItem
                    title="加入多选"
                    prepend-icon="mdi-checkbox-marked-outline"
                    @click="startSelection(series.id)"
                  />
                  <VDivider class="my-1" />
                  <VListItem
                    title="删除本地漫画"
                    class="text-error"
                    prepend-icon="mdi-delete-outline"
                    @click="deleteDialog?.open({ series_ids: [series.id] })"
                  />
                </MoreActions>
              </div>
            </VCardText>
          </VCard>
        </VCol>
      </VRow>
      <div v-else-if="!loading" class="shelf-empty">
        <template v-if="stats?.series_count">
          <span>没有符合条件的漫画。</span>
          <VBtn variant="outlined" size="small" @click="resetAllFilters">清空筛选</VBtn>
        </template>
        <template v-else>
          <span>书架暂无漫画。</span>
          <VBtn variant="outlined" size="small" to="/manga/ingest">前往入库</VBtn>
        </template>
      </div>

      <div v-if="totalSeries > pageSize" class="d-flex justify-center mt-4">
        <VPagination v-model="page" :length="Math.ceil(totalSeries / pageSize)" :total-visible="7" />
      </div>
    </div>

    <!-- 坏包列表 -->
    <VCard v-else-if="activeTab === 'corrupt'">
      <VTable density="comfortable">
        <thead>
          <tr>
            <th>文件名</th>
            <th>格式</th>
            <th>大小</th>
            <th>损坏原因</th>
            <th>路径</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in corruptItems" :key="item.id">
            <td>{{ item.file_name }}</td>
            <td>
              <VChip size="x-small">{{ item.file_format }}</VChip>
            </td>
            <td>{{ formatBytes(item.file_size) }}</td>
            <td class="text-error">{{ item.corrupt_reason || '未知错误' }}</td>
            <td class="text-caption text-medium-emphasis">{{ item.file_path }}</td>
          </tr>
          <tr v-if="!corruptItems.length">
            <td colspan="5" class="text-center text-medium-emphasis py-6">未检测到坏包 🎉</td>
          </tr>
        </tbody>
      </VTable>
    </VCard>

    <ShelfReview v-else-if="activeTab === 'review'" ref="review" @changed="loadStats" />
    <ShelfTasks v-else-if="activeTab === 'tasks'" :key="tasksRevision" @changed="loadStats" />
    <!-- 重复分组 -->
    <div v-else>
      <VCard v-for="group in duplicateGroups" :key="group.group" class="mb-3">
        <VCardTitle class="text-subtitle-1 d-flex align-center gap-2">
          <VIcon icon="mdi-content-duplicate" color="warning" size="20" />
          <span>{{ group.reason }}</span>
          <VChip size="x-small" color="warning">{{ group.items.length }} 项</VChip>
        </VCardTitle>
        <VTable density="compact">
          <tbody>
            <tr v-for="item in group.items" :key="item.id">
              <td>{{ item.file_name }}</td>
              <td>
                <VChip size="x-small">{{ item.file_format }}</VChip>
              </td>
              <td>{{ item.page_count }} 页</td>
              <td>{{ item.resolution || '尺寸未知' }}</td>
              <td>{{ item.translator || '汉化组未知' }}</td>
              <td>{{ formatBytes(item.file_size) }}</td>
              <td class="text-caption text-medium-emphasis">{{ item.file_path }}</td>
              <td class="text-right">
                <VBtn
                  v-if="item.file_format !== 'cbz'"
                  size="x-small"
                  variant="text"
                  color="primary"
                  @click="convertSingleToCbz(item.id)"
                >
                  转 CBZ
                </VBtn>
              </td>
            </tr>
          </tbody>
        </VTable>
      </VCard>
      <VAlert v-if="!duplicateGroups.length && !loading" type="success" variant="tonal">
        当前未检测到重复漫画。
      </VAlert>
    </div>

    <!-- 漫画设置对话框 -->
    <VDialog v-model="settingsDialog" max-width="720" scrollable>
      <VCard v-if="settingsForm">
        <VCardTitle class="d-flex align-center justify-space-between">
          <span>漫画书架与入库设置</span>
          <VBtn icon="mdi-close" variant="text" size="small" @click="settingsDialog = false" />
        </VCardTitle>
        <VDivider />
        <VCardText>
          <VTextarea
            v-model="libraryDirsText"
            label="NAS 漫画书架目录（每行一个）"
            placeholder="/data/library"
            rows="3"
            variant="outlined"
            class="mb-3"
          />
          <VRow dense class="mb-1">
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.u115_archive_dir"
                label="115 归档目录（网盘路径）"
                placeholder="/漫画归档"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.u115_restore_dir"
                label="115 取回本地目录（留空取入库目标/首个书架）"
                placeholder="/data/library"
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
          <VRow dense>
            <VCol cols="12" sm="6">
              <VTextField
                v-model.number="settingsForm.auto_scan_interval_minutes"
                type="number"
                label="定时增量扫描间隔（分钟，0=仅手动）"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.bangumi_token"
                label="Bangumi Token（可选）"
                variant="outlined"
                density="compact"
                type="password"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VSelect
                v-model="settingsForm.preferred_sources"
                multiple
                chips
                :items="['bangumi', 'anilist', 'mangadex']"
                label="优先来源（依选择顺序，其余备用）"
                density="compact"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.extract_covers" label="自动抽封面" color="primary" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.verify_zip_crc" label="完整 CRC 校验" color="warning" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.auto_sync_comicinfo"
                label="自动回写 ComicInfo"
                color="success"
                density="compact"
              />
            </VCol>
          </VRow>

          <VDivider class="my-3" />
          <VSelect
            v-model="settingsForm.storage_policy"
            label="收藏策略"
            variant="outlined"
            density="compact"
            :items="[
              { title: '标准化优先 · 允许转 CBZ、嵌入 XML，可能断开硬链接', value: 'standard' },
              { title: '保种优先 · 硬链接与独立 XML，跨盘回退复制', value: 'seed' },
              { title: '原始收藏 · 仅索引源文件，不移动、不写入', value: 'original' },
            ]"
          />
          <VAlert
            v-if="settingsForm.auto_ingest_enabled && !targetTagsText.trim()"
            type="warning"
            class="mb-3"
            variant="tonal"
            >为避免误处理其他下载，请填写漫画标签。未设置时定时自动入库不会执行。</VAlert
          >
          <VSwitch
            v-model="settingsForm.ingest_auto_scrape"
            label="入库后自动刮削（低匹配度转待整理）"
            density="compact"
            color="primary"
          />
          <div class="text-subtitle-2 mb-2">qBittorrent 下载整理入库</div>
          <VRow dense>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.auto_ingest_enabled"
                label="启用自动入库"
                color="primary"
                density="compact"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.ingest_convert_cbz"
                :disabled="settingsForm.storage_policy !== 'standard'"
                label="自动转 CBZ"
                color="primary"
                density="compact"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch
                v-model="settingsForm.ingest_write_comicinfo"
                :disabled="settingsForm.storage_policy === 'original'"
                label="入库写 ComicInfo"
                color="success"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_library_dir"
                label="入库目标书架目录（留空取首个书架目录）"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VSelect
                v-model="settingsForm.ingest_mode"
                :disabled="settingsForm.storage_policy !== 'standard' || settingsForm.ingest_convert_cbz"
                :items="[
                  { title: '硬链接（推荐，保种）', value: 'hardlink' },
                  { title: '复制', value: 'copy' },
                  { title: '移动', value: 'move' },
                ]"
                label="原样入库模式"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.downloader_path_prefix"
                label="下载器路径前缀（Docker 映射用）"
                placeholder="/data/downloads"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.local_path_prefix"
                label="本机/容器实际路径前缀"
                placeholder="/data/downloads"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="targetTagsText"
                label="仅入库包含这些标签的种子（逗号分隔）"
                placeholder="manga, 漫画"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_done_tag"
                label="入库完成后回写标签"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_folder_template"
                label="目录模板"
                hint="可用：{series} {author} {year}"
                persistent-hint
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.ingest_file_template"
                label="文件名模板（不含扩展名）"
                hint="可用：{series} {number_label} {volume} {chapter} {author} {year}"
                persistent-hint
                variant="outlined"
                density="compact"
              />
            </VCol>
          </VRow>
        </VCardText>
        <VDivider />
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="settingsDialog = false">取消</VBtn>
          <VBtn color="primary" @click="saveSettings">保存设置</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </div>
</template>

<style scoped>
.shelf-toolbar {
  display: grid;
  gap: 10px;
}
.shelf-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 11rem;
  gap: 0.625rem;
  align-items: center;
}
.shelf-search > * {
  min-width: 0;
}
.shelf-filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  padding-top: 6px;
  border-bottom: 4px solid transparent;
  background-image: var(--mp-tone-line);
  background-repeat: repeat-x;
  background-position: bottom;
  background-size: 8px 4px;
  padding-bottom: 10px;
}
.filter-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.filter-label {
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--mp-muted-fg);
}
.filter-chip {
  border: 1px solid var(--mp-ink, #111) !important;
  background: var(--mp-surface) !important;
  color: var(--mp-ink, #111) !important;
  border-radius: 0 !important;
  cursor: pointer;
}
.filter-chip.is-selected {
  background-image: var(--mp-tone-strong) !important;
  font-weight: 800;
  box-shadow: 2px 2px 0 var(--mp-ink, #111);
}
.manga-card {
  border: 1.5px solid var(--mp-ink, #111) !important;
  border-radius: 0 !important;
  transition: box-shadow 0.15s ease, transform 0.15s ease;
}
.manga-card:hover {
  box-shadow: 3px 3px 0 var(--mp-ink, #111) !important;
  transform: translate(-1px, -1px);
}
.manga-hover-bar {
  position: absolute;
  inset: auto 6px 6px 6px;
  display: flex;
  justify-content: flex-end;
  opacity: 0;
  transition: opacity 0.15s ease;
  pointer-events: none;
}
.manga-card:hover .manga-hover-bar,
.manga-card:focus-within .manga-hover-bar {
  opacity: 1;
}
.shelf-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 180px;
  padding: 24px;
  border: 1px dashed var(--mp-ink, #111);
  background-image: var(--mp-tone-soft);
  font-size: 0.92rem;
}
@media (max-width: 60rem) {
  .shelf-search {
    grid-template-columns: minmax(0, 1fr) 9.5rem auto;
  }
  .shelf-filter-row {
    display: none;
  }
  .shelf-filter-row--open {
    display: flex;
  }
}
@media (max-width: 36rem) {
  .shelf-search {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .shelf-query {
    grid-column: 1 / -1;
  }
}
.manga-cover-wrap {
  position: relative;
}
.pick-series {
  position: absolute;
  z-index: 1;
  inset: auto 8px 8px auto;
  width: fit-content;
}
.manga-badges {
  position: absolute;
  top: 6px;
  left: 6px;
  right: 6px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
</style>
