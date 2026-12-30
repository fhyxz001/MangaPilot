<script setup lang="ts">
import ShelfHeader from '@/components/manga/ShelfHeader.vue'
import MoreActions from '@/components/manga/MoreActions.vue'
import BatchRename from '@/components/manga/BatchRename.vue'
import LocalDeleteDialog from '@/components/manga/LocalDeleteDialog.vue'
import SmartShelves from '@/components/manga/SmartShelves.vue'
import ShelfTasks from '@/components/manga/ShelfTasks.vue'
import ShelfReview from '@/components/manga/ShelfReview.vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { useShelfDisplay } from '@/components/manga/useShelfDisplay'
import { findNearestScrollTarget } from '@/utils/scrollTarget'
import { useRouter } from 'vue-router'
import {
  formatBytes,
  mangaApi,
  type DuplicateGroup,
  type MangaItem,
  type MangaSeries,
  type MangaStats,
} from '@/api/manga'

const router = useRouter()

const activeTab = ref<'shelf' | 'corrupt' | 'duplicates' | 'review' | 'tasks'>('shelf')
const loading = ref(false)
const stats = ref<MangaStats | null>(null)
const seriesList = ref<MangaSeries[]>([])
const totalSeries = ref(0)
const shelfRoot = ref<HTMLElement | null>(null)
const page = ref(1)
const pageSize = 24
const { coverSize, coverSizes, coverLabels, reading, loadProgress } = useShelfDisplay()

// 只在从详情返回原历史条目时恢复，避免从其他入口打开书架也跳到旧页。
let restoreTop: number | undefined
function readReturnPosition() {
  const state = window.history.state
  const position = state?.mpShelfPosition
  if (!position || !Number.isSafeInteger(position.page) || position.page < 1 || !Number.isFinite(position.top)) return
  restoreTop = position.top
  window.history.replaceState({ ...state, mpShelfPosition: null }, '')
  page.value = position.page
}
readReturnPosition()

const FILTER_STATE_KEY = 'mangapilot.shelf-filters.v1'
type Filters = Record<string, string | number | boolean>

function readPersistedFilters(): {
  q?: string
  status?: string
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
  storage: storageFilter.value,
  tag: tagFilter.value || '',
  sort: sortBy.value,
}))

const hasActiveFilters = computed(() =>
  Boolean(
    searchQuery.value.trim() ||
    statusFilter.value !== 'all' ||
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
  storageFilter.value = 'all'
  tagFilter.value = ''
  ratingRange.value = 'all'
  sortBy.value = 'updated_at'
  persistFilters()
  search()
}
const picking = ref(false)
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
function setFilters({ q, status, storage, tag, sort, min_rating, max_rating, ...rest }: Filters) {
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
  const newStorage = String(storage || 'all')
  const newSort = String(sort || 'updated_at')
  const changed = statusFilter.value !== newStatus || storageFilter.value !== newStorage || sortBy.value !== newSort
  statusFilter.value = newStatus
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
      storage: storageFilter.value !== 'all' ? storageFilter.value : undefined,
      tag: tagFilter.value.trim() || undefined,
      sort: sortBy.value,
      page: page.value,
      count: pageSize,
    })
    if (request !== listRequest) return
    const lastPage = Math.max(1, Math.ceil(res.total / pageSize))
    if (page.value > lastPage) {
      page.value = lastPage
      return
    }
    seriesList.value = res.items
    totalSeries.value = res.total
    void loadProgress(res.items.map(item => item.id))
  } finally {
    if (request === listRequest) loading.value = false
  }
  if (restoreTop !== undefined) {
    await nextTick()
    if (request !== listRequest || !shelfRoot.value || activeTab.value !== 'shelf') return
    findNearestScrollTarget(shelfRoot.value).scrollTo({ top: restoreTop, behavior: 'instant' })
    restoreTop = undefined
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
  const target = findNearestScrollTarget(shelfRoot.value)
  const top = target instanceof HTMLElement ? target.scrollTop : window.scrollY
  window.history.replaceState({ ...window.history.state, mpShelfPosition: { page: page.value, top } }, '')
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
watch([statusFilter, storageFilter, ratingRange, sortBy], () => {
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
    readReturnPosition()
    tasksRevision.value++
    if (router.currentRoute?.value.query.tab) loadShelf()
    else void Promise.all([loadStats(), loadActiveTab()])
  }
  activated = true
})
onDeactivated(() => {
  listRequest++
})
</script>

<template>
  <div ref="shelfRoot" class="manga-shelf-page pa-2 pa-md-4">
    <VCard class="pa-3 pa-md-4 mb-3">
      <ShelfHeader>
        <VBtn color="primary" prepend-icon="mdi-refresh" :loading="isScanning" @click="triggerScan(false)"
          >增量扫描</VBtn
        >
        <MoreActions label="书架工具">
          <VListItem title="漫画管理" prepend-icon="mdi-view-dashboard-outline" to="/manga/manage" />
          <VListItem title="下载入库" prepend-icon="mdi-inbox-arrow-down" to="/manga/ingest" />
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
          <VListItem title="书架与入库设置" prepend-icon="mdi-cog-outline" to="/setting?tab=library" />
        </MoreActions>
      </ShelfHeader>
      <div class="d-flex flex-wrap align-center gap-x-4 gap-y-1 text-caption text-medium-emphasis num">
        <span>{{ stats?.series_count ?? 0 }} 部系列</span><span>{{ stats?.item_count ?? 0 }} 卷 / 话</span>
        <span>{{ formatBytes(stats?.total_size ?? 0) }}</span
        ><span>ComicInfo {{ stats?.comicinfo_count ?? 0 }}</span>
      </div>
    </VCard>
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
    <VCard class="shelf-controls mb-4 pa-3">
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
              :aria-pressed="storageFilter === opt.value"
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
              :aria-pressed="ratingRange === opt.value"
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
        <label v-if="!picking && seriesList.length" class="cover-size">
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
        </label>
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
      <div
        v-if="seriesList.length > 0"
        class="shelf-grid"
        :class="`shelf-size-${coverSize}`"
        :style="{ '--cover-width': `${coverSizes[coverSize]}px` }"
      >
        <div v-for="series in seriesList" :key="series.id" class="shelf-cell">
          <VCard class="h-100 cursor-pointer manga-card" hover @click="openSeries(series.id)">
            <div class="mp-cover-frame manga-cover-wrap">
              <VCheckboxBtn
                v-if="picking"
                v-model="selectedIds"
                :value="series.id"
                :aria-label="`选择 ${series.title}`"
                class="pick-series bg-surface rounded-circle"
                color="primary"
                @click.stop
              />
              <VImg v-if="series.cover_url" :src="series.cover_url" cover height="100%">
                <template #placeholder>
                  <div class="cover-placeholder d-flex align-center justify-center fill-height">
                    <VIcon icon="mdi-book-open-page-variant" size="36" color="grey" />
                  </div>
                </template>
              </VImg>
              <div v-else class="cover-placeholder d-flex align-center justify-center fill-height">
                <VIcon icon="mdi-book-open-page-variant-outline" size="42" color="grey" />
              </div>
              <div class="manga-badges">
                <span v-if="series.corrupt_count > 0" class="mp-speech-badge"> 坏包 {{ series.corrupt_count }} </span>
                <span v-if="series.duplicate_count > 0" class="mp-speech-badge">
                  重复 {{ series.duplicate_count }}
                </span>
                <span v-if="series.archived_count" class="mp-speech-badge"> 已归档 </span>
              </div>
              <div v-if="reading[series.id]" class="cover-reading">
                <span class="reading-label"
                  ><VIcon v-if="reading[series.id].finished" icon="mdi-check" size="14" />{{
                    reading[series.id].label
                  }}</span
                >
                <div
                  class="reading-track"
                  role="progressbar"
                  :aria-label="`${series.title} 系列阅读进度`"
                  :aria-valuenow="reading[series.id].percent"
                  aria-valuemin="0"
                  aria-valuemax="100"
                >
                  <span :style="{ width: `${reading[series.id].percent}%` }" />
                </div>
              </div>
            </div>
            <VCardText class="pa-2">
              <div class="text-subtitle-2 font-weight-bold text-truncate" :title="series.title">
                {{ series.title_zh || series.title }}
              </div>
              <div class="text-caption text-medium-emphasis text-truncate">
                {{ series.authors.length ? series.authors.join(' / ') : '未知作者' }}
              </div>
              <div class="d-flex flex-wrap align-center justify-space-between text-caption mt-1">
                <span v-if="series.item_count"
                  >{{ series.item_count }} 卷/话 · {{ formatBytes(series.total_size) }}</span
                >
                <span v-else-if="series.archived_count" class="text-info"> 已归档 {{ series.archived_count }} 项 </span>
                <span v-else>0 卷/话</span>
                <span v-if="series.rating" class="text-no-wrap font-weight-bold">★ {{ series.rating }}</span>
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
        </div>
      </div>
      <div v-else-if="!loading" class="shelf-empty">
        <template v-if="stats?.series_count || hasActiveFilters">
          <span class="mp-empty-bubble">没有符合条件的漫画。</span>
          <VBtn variant="outlined" size="small" @click="resetAllFilters">清空筛选</VBtn>
        </template>
        <template v-else-if="isScanning">
          <span class="mp-empty-bubble" role="status">正在扫描书架，完成后自动显示漫画。</span>
        </template>
        <template v-else>
          <span class="mp-empty-bubble">书架暂无漫画。</span>
          <div class="shelf-start">
            <p>已有漫画目录？先配置目录，再扫描建立索引，保留原目录结构。</p>
            <div class="d-flex flex-wrap gap-2 justify-center">
              <VBtn variant="flat" to="/setting?tab=library">配置书架目录</VBtn>
              <VBtn variant="outlined" @click="triggerScan(false)">扫描已有目录</VBtn>
            </div>
            <p>下载的文件需要改名、归类或转换格式？</p>
            <VBtn variant="outlined" to="/manga/ingest">整理入库</VBtn>
          </div>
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
            <td colspan="5" class="text-center text-medium-emphasis py-6">
              <VIcon icon="mdi-check-circle-outline" /> 未检测到坏包
            </td>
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
  </div>
</template>

<style lang="scss" scoped>
@use '@/components/manga/shelf-display';

.shelf-controls.v-card {
  border-block-start: 3px solid var(--mp-ink) !important;
}
.shelf-toolbar {
  display: grid;
  gap: 10px;
}
.shelf-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 11rem;
  gap: 0.625rem;
  align-items: center;
  padding-block-end: 0.75rem;
  border-block-end: 1px solid var(--mp-ink);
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
.filter-chip:not(.is-selected):hover {
  background: var(--mp-tone-soft) !important;
}
.manga-card.v-card {
  border: 0 !important;
  box-shadow: none !important;
}
.manga-card:is(:hover, :focus-within) .v-card-text {
  background: var(--mp-tone-soft);
  box-shadow: inset 0 -2px var(--mp-ink);
}
.cover-placeholder {
  background: var(--mp-tone);
}
.shelf-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 22px;
  min-height: 180px;
  padding: 24px;
  border: var(--mp-thin-border);
  background: var(--mp-tone-soft);
  font-size: 0.92rem;
}
@media (width < 960px) {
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
.shelf-start {
  text-align: center;
}
.shelf-start p {
  margin-bottom: 12px;
}
.shelf-start p + div {
  padding-bottom: 18px;
  margin-bottom: 18px;
  border-bottom: var(--mp-thin-border);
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
