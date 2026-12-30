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
  MANGA_STATUS_LABELS,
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

const searchQuery = ref('')
const statusFilter = ref('all')
const sortBy = ref('updated_at')
type Filters = Record<string, string | number | boolean>
const advanced = ref<Filters>({})
const filters = computed(() => ({
  ...advanced.value,
  q: searchQuery.value || '',
  status: statusFilter.value,
  sort: sortBy.value,
}))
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
function setFilters({ q, status, sort, ...rest }: Filters) {
  clearSelection()
  advanced.value = rest
  searchQuery.value = String(q || '')
  const newStatus = String(status || 'all')
  const newSort = String(sort || 'updated_at')
  // 状态与排序已有联合监听，避免一次应用触发多次查询。
  if (statusFilter.value === newStatus && sortBy.value === newSort) search()
  else {
    statusFilter.value = newStatus
    sortBy.value = newSort
  }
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
      q: searchQuery.value || undefined,
      status: statusFilter.value,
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
watch([statusFilter, sortBy], search)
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
      <div v-if="activeTab === 'shelf'" class="shelf-search mt-3 mb-2">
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
          v-model="statusFilter"
          :items="[
            { title: '全部状态', value: 'all' },
            { title: '连载中', value: 'ongoing' },
            { title: '已完结', value: 'completed' },
            { title: '休刊', value: 'hiatus' },
            { title: '停刊/腰斩', value: 'cancelled' },
            { title: '未知', value: 'unknown' },
          ]"
          density="compact"
          hide-details
          aria-label="连载状态"
        />
        <VSelect
          v-model="sortBy"
          :items="[
            { title: '最近更新', value: 'updated_at' },
            { title: '最新收录', value: 'created_at' },
            { title: '空间从大到小', value: 'size' },
            { title: '标题 A-Z', value: 'title' },
            { title: '年份', value: 'year' },
            { title: '评分', value: 'rating' },
          ]"
          density="compact"
          hide-details
          aria-label="书架排序"
        />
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
                <VChip
                  size="x-small"
                  :color="(MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).color"
                  variant="elevated"
                >
                  {{ (MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).label }}
                </VChip>
                <VChip v-if="series.corrupt_count > 0" size="x-small" color="error" variant="elevated">
                  坏包 {{ series.corrupt_count }}
                </VChip>
                <VChip v-if="series.duplicate_count > 0" size="x-small" color="warning" variant="elevated">
                  重复 {{ series.duplicate_count }}
                </VChip>
                <VChip v-if="series.archived_count" size="x-small" color="info" variant="elevated"> 已归档 115 </VChip>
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
      <VAlert v-else-if="!loading" type="info" variant="tonal">
        <template v-if="stats?.series_count"
          >没有符合条件的漫画。<VBtn variant="text" @click="setFilters({})">清空筛选</VBtn></template
        >
        <template v-else>书架暂无漫画。在「书架工具 → 漫画设置」配置目录后，点「增量扫描」开始索引。</template>
      </VAlert>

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
.shelf-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 10rem 11rem;
  gap: 0.625rem;
}
.shelf-search > * {
  min-width: 0;
}
@media (max-width: 48rem) {
  .shelf-search {
    grid-template-columns: repeat(2, minmax(0, 1fr));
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
