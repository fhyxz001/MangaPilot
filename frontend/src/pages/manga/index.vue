<script setup lang="ts">
import ShelfHeader from '@/components/manga/ShelfHeader.vue'
import CoverSizeControl from '@/components/manga/CoverSizeControl.vue'
import MangaCoverCard from '@/components/manga/MangaCoverCard.vue'
import ShelfGrid from '@/components/manga/ShelfGrid.vue'
import ShelfPager from '@/components/manga/ShelfPager.vue'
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
import { isApiRequestCancellation } from '@/api/client'
import {
  formatBytes,
  mangaApi,
  type DuplicateGroup,
  type MangaItem,
  type MangaSeries,
  type MangaStats,
} from '@/api/manga'

const router = useRouter()

const tools = { corrupt: '损坏文件', duplicates: '重复漫画', review: '待整理中心', tasks: '任务中心' } as const
const activeTab = ref<'shelf' | keyof typeof tools>('shelf')
const loading = ref(true)
const listFailed = ref(false)
const stats = ref<MangaStats | null>(null)
const statsFailed = ref(false)
const seriesList = ref<MangaSeries[]>([])
const totalSeries = ref(0)
const shelfRoot = ref<HTMLElement | null>(null)
const page = ref(1)
const pageSize = 24
const { reading, loadProgress } = useShelfDisplay()

// 只在从详情或阅读器返回原历史条目时恢复，避免从其他入口打开书架也跳到旧页。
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
const optionsOpen = ref(false)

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
    searchQuery.value?.trim() ||
    statusFilter.value !== 'all' ||
    storageFilter.value !== 'all' ||
    tagFilter.value.trim() ||
    ratingRange.value !== 'all' ||
    Object.keys(advanced.value).length,
  ),
)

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
  await refresh()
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
async function refresh() {
  await Promise.all([loadStats(), loadActiveTab()])
}

const corruptItems = ref<MangaItem[]>([])
const duplicateGroups = ref<DuplicateGroup[]>([])

const scrapingAll = ref(false)
const startingScan = ref(false)

let listRequest = 0
let statsRequest = 0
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
const scanLabel = computed(() => (isScanning.value ? `扫描中 ${scanProgressPercent.value}%` : '增量扫描'))
const statsSummary = computed(() => {
  const s = stats.value
  if (!s) return statsFailed.value ? '统计读取失败' : '正在读取统计'
  return [
    `${s.series_count ?? 0} 部`,
    `${s.item_count ?? 0} 卷/话`,
    formatBytes(s.total_size),
    `ComicInfo ${s.comicinfo_count ?? 0}`,
  ].join(' · ')
})

/** 当前列表已有的内容条数。大于零时，刷新失败只提示，不清空页面。 */
const rowCount = computed(() => {
  if (activeTab.value === 'shelf') return seriesList.value.length
  if (activeTab.value === 'corrupt') return corruptItems.value.length
  return activeTab.value === 'duplicates' ? duplicateGroups.value.length : 0
})
const listName = computed(() => (activeTab.value === 'shelf' ? '书架' : tools[activeTab.value]))
// 列表为空时还要看统计才能断定书架是否为空，统计返回前继续占位。
const shelfPending = computed(
  () =>
    !seriesList.value.length &&
    !listFailed.value &&
    (loading.value || (!hasActiveFilters.value && !stats.value && !statsFailed.value)),
)

// 任务期间只取对应进度。全部结束后才刷新统计和当前列表。
const poll = useVisiblePolling(async () => {
  const current = stats.value
  if (!current) return false
  if (current.scan.running) current.scan = await mangaApi.getScanStatus()
  if (current.scrape.running) current.scrape = await mangaApi.getScrapeStatus()
  if (!isBusy.value) await refresh()
  // 统计没读到就无法确认任务已经结束，继续轮询直到恢复。
  return isBusy.value || statsFailed.value
})

async function loadStats() {
  const request = ++statsRequest
  try {
    const data = await mangaApi.getStats()
    if (request !== statsRequest) return
    stats.value = data
    statsFailed.value = false
    poll(isBusy.value)
  } catch (error) {
    if (request === statsRequest && !isApiRequestCancellation(error)) statsFailed.value = true
  }
}

/**
 * 三个列表共用一个请求编号：切换列表、翻页或离开页面后，迟到的结果和失败都作废。
 * 失败只记入 listFailed，由页面说明并提供重试，不向外抛出。
 */
async function loadList<T>(run: () => Promise<T>, apply: (data: T) => void) {
  const request = ++listRequest
  loading.value = true
  try {
    const data = await run()
    if (request !== listRequest) return
    apply(data)
    listFailed.value = false
    loading.value = false
  } catch (error) {
    // 切换路由会中断请求，这不是失败。保持占位，到达或返回页面时会重新读取。
    if (request !== listRequest || isApiRequestCancellation(error)) return
    listFailed.value = true
    loading.value = false
  }
}

async function restoreScroll() {
  const request = listRequest
  await nextTick()
  if (restoreTop === undefined || request !== listRequest || !shelfRoot.value || activeTab.value !== 'shelf') return
  findNearestScrollTarget(shelfRoot.value).scrollTo({ top: restoreTop, behavior: 'instant' })
  restoreTop = undefined
}

async function loadSeries() {
  await loadList(
    () =>
      mangaApi.listSeries(
        {
          ...advanced.value,
          ...ratingBounds.value,
          q: searchQuery.value || undefined,
          status: statusFilter.value,
          storage: storageFilter.value !== 'all' ? storageFilter.value : undefined,
          tag: tagFilter.value.trim() || undefined,
          sort: sortBy.value,
          page: page.value,
          count: pageSize,
        },
        'silent',
      ),
    res => {
      const lastPage = Math.max(1, Math.ceil(res.total / pageSize))
      if (page.value > lastPage) {
        page.value = lastPage
        return
      }
      seriesList.value = res.items
      totalSeries.value = res.total
      void loadProgress(res.items.map(item => item.id))
      if (restoreTop !== undefined) void restoreScroll()
    },
  )
}

async function loadCorrupt() {
  await loadList(
    () => mangaApi.listItems({ is_corrupt: true, missing: false, page: 1, count: 100 }),
    res => {
      corruptItems.value = res.items
    },
  )
}

async function loadDuplicates() {
  await loadList(
    () => mangaApi.listDuplicates(),
    groups => {
      duplicateGroups.value = groups
    },
  )
}

async function loadActiveTab() {
  if (activeTab.value === 'shelf') await loadSeries()
  else if (activeTab.value === 'corrupt') await loadCorrupt()
  else if (activeTab.value === 'duplicates') await loadDuplicates()
  else if (activeTab.value === 'review') {
    try {
      await review.value?.load()
    } catch {
      // 待整理中心的失败由它自己和请求层提示。
    }
  }
}

async function triggerScan(force = false) {
  if (startingScan.value || isScanning.value) return
  startingScan.value = true
  try {
    const status = await mangaApi.triggerScan({ force })
    if (stats.value) stats.value.scan = { ...stats.value.scan, ...status }
    else await loadStats()
    tasksRevision.value++
    poll()
  } catch {
    // 失败原因已由请求层提示，恢复按钮即可重试。
  } finally {
    startingScan.value = false
  }
}

async function purgeMissing() {
  try {
    await mangaApi.purgeMissing()
  } catch {
    // 失败原因已由请求层提示，记录未变化。
    return
  }
  await refresh()
}

const SCRAPE_LIMIT = 20
/** 后端单次刮削的上限。 */
const FORCE_SCRAPE_LIMIT = 200
async function scrapeSeries(useAi = false, force = false) {
  if (scrapingAll.value || isScraping.value) return
  scrapingAll.value = true
  try {
    const status = await mangaApi.scrapeAll(force ? FORCE_SCRAPE_LIMIT : SCRAPE_LIMIT, force, useAi)
    if (stats.value) stats.value.scrape = { ...stats.value.scrape, ...status }
    else await loadStats()
    tasksRevision.value++
    poll()
  } catch {
    // 失败原因已由请求层提示，恢复按钮即可重试。
  } finally {
    scrapingAll.value = false
  }
}

/** 大批量或会改动记录的操作，先在页内说明影响范围，确认后才执行。 */
const confirming = ref<'ai' | 'force' | 'purge' | null>(null)
const confirmBar = ref<HTMLElement | null>(null)
const confirmation = computed(() => {
  const s = stats.value
  if (confirming.value === 'ai')
    return {
      title: '用 AI 刮削未匹配漫画？',
      text:
        `本次最多处理 ${SCRAPE_LIMIT} 部未匹配的系列，已锁定的系列跳过。` +
        '普通搜索没有结果或拿不准时，会把漫画名和候选作品信息发给已配置的 AI 服务，可能产生费用。' +
        'AI 选中的结果会直接写入，完成后可在任务中心核对。',
    }
  if (confirming.value === 'force')
    return {
      title: '强制刷新封面与元数据？',
      text:
        `本次最多处理 ${FORCE_SCRAPE_LIMIT} 部系列${s?.series_count ? `（书架现有 ${s.series_count} 部）` : ''}，` +
        '最久没刮削的优先，已锁定的系列跳过。' +
        'Bangumi 来源会重新下载封面并替换现有封面，手动设置的封面保留；其他资料只补空缺，标签和作者会合并。' +
        '未匹配的系列也会尝试匹配。如果开启了“自动回写 ComicInfo”，本地漫画的 ComicInfo.xml 也会更新。',
    }
  if (confirming.value === 'purge')
    return {
      title: '把缺失记录移至回收站？',
      text:
        `${s?.missing_count ? `最多移走 ${s.missing_count} 条记录。` : ''}` +
        '执行时会再检查一次，文件已恢复或目录暂时无法访问的记录会保留。' +
        '不会删除磁盘文件。之后可在待整理中心的回收站还原，重新扫描到文件时也会自动还原。',
    }
  return null
})
async function askConfirm(kind: 'ai' | 'force' | 'purge') {
  confirming.value = kind
  // 菜单收起后把焦点交给确认条，键盘和读屏用户不必再去找它。
  await nextTick()
  confirmBar.value?.focus()
}
function runConfirmed() {
  const kind = confirming.value
  confirming.value = null
  if (kind === 'purge') void purgeMissing()
  else if (kind) void scrapeSeries(kind === 'ai', kind === 'force')
}

function startSelection(id: number) {
  picking.value = true
  selectedIds.value = [id]
}

function togglePick(id: number) {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter(value => value !== id)
    : [...selectedIds.value, id]
}

const seriesTitle = (series: MangaSeries) => series.title_zh || series.title
const detailRoute = (id: number) => ({ path: '/manga/detail', query: { id: String(id) } })

function resumeAction(id: number) {
  const resumeId = reading.value[id]?.resumeId
  return resumeId ? { label: '继续阅读', to: { path: '/manga/reader', query: { id: String(resumeId) } } } : null
}

function seriesMeta(series: MangaSeries) {
  const parts = [
    !series.item_count && series.archived_count
      ? `已归档 ${series.archived_count} 项`
      : `${series.item_count || 0} 卷/话`,
  ]
  // 按空间排序时体积才是重点，放在最前，窄卡片截断时也看得到。
  if (sortBy.value === 'size') parts.unshift(formatBytes(series.total_size))
  if (series.rating) parts.push(`★ ${series.rating}`)
  return parts.join(' · ')
}

/**
 * 从卡片进入详情或阅读器前，把分页和滚动位置写进本条历史记录。
 * 在新标签页打开时本页并未离开，写入会让以后的返回跳到旧位置，所以跳过。
 */
function rememberPosition(event: MouseEvent | KeyboardEvent) {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  if (!(event.target instanceof Element) || !event.target.closest('a')) return
  const target = findNearestScrollTarget(shelfRoot.value)
  const top = target instanceof HTMLElement ? target.scrollTop : window.scrollY
  window.history.replaceState({ ...window.history.state, mpShelfPosition: { page: page.value, top } }, '')
}

async function convertSingleToCbz(itemId: number) {
  await mangaApi.convertItemToCbz(itemId)
  await loadActiveTab()
  await loadStats()
}

watch(activeTab, () => {
  clearSelection()
  // 上一个列表的请求和失败状态不带到新列表。
  listRequest++
  listFailed.value = false
  loading.value = false
  void loadActiveTab()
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
  const target = tab === 'corrupt' || tab === 'duplicates' || tab === 'review' || tab === 'tasks' ? tab : 'shelf'
  void loadStats()
  if (activeTab.value === target) void loadActiveTab()
  else activeTab.value = target
}
onMounted(loadShelf)
// 工具菜单只改变查询参数，不会重新挂载或激活书架。
watch(
  () => router.currentRoute?.value,
  (to, from) => {
    if (to?.path === '/manga' && from?.path === '/manga' && to.query.tab !== from.query.tab) loadShelf()
  },
)
onActivated(() => {
  // 从详情页返回时同步人工调整，首次挂载不重复请求。
  if (activated) {
    readReturnPosition()
    tasksRevision.value++
    loadShelf()
  }
  activated = true
})
onDeactivated(() => {
  listRequest++
  confirming.value = null
})
</script>

<template>
  <div ref="shelfRoot" class="manga-shelf-page pa-2 pa-md-4">
    <ShelfHeader class="shelf-nav">
      <VBtn
        class="shelf-scan"
        variant="tonal"
        prepend-icon="mdi-refresh"
        title="只处理新增或有变化的文件"
        :aria-label="scanLabel"
        :disabled="isScanning || startingScan"
        @click="triggerScan(false)"
      >
        <span class="shelf-scan__text">{{ isScanning ? '扫描中' : '增量扫描' }}</span>
        <span v-if="isScanning" class="shelf-scan__percent num">{{ scanProgressPercent }}%</span>
      </VBtn>
      <MoreActions label="书架工具" compact wide>
        <VListSubheader>整理与队列</VListSubheader>
        <VListItem
          title="书库管理"
          prepend-icon="mdi-view-dashboard-outline"
          to="/manga/manage"
          :subtitle="statsSummary"
        />
        <VListItem
          v-for="(title, key) in tools"
          :key="key"
          :to="{ path: '/manga', query: { tab: key } }"
          :active="activeTab === key"
          :title="title"
        >
          <template #append>
            <span v-if="key === 'corrupt'" class="num">{{ stats?.corrupt_count ?? '—' }}</span>
            <span v-if="key === 'duplicates'" class="num">{{ stats?.duplicate_count ?? '—' }}</span>
          </template>
        </VListItem>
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
          @click="askConfirm('purge')"
        />
        <VListSubheader>扫描</VListSubheader>
        <VListItem
          title="全量扫描"
          prepend-icon="mdi-radar"
          :disabled="isScanning || startingScan"
          @click="triggerScan(true)"
        />
        <VListSubheader>刮削</VListSubheader>
        <VListItem
          title="刮削未匹配漫画"
          prepend-icon="mdi-auto-fix"
          :disabled="scrapingAll || isScraping"
          @click="scrapeSeries()"
        />
        <VListItem
          title="AI 刮削未匹配漫画"
          prepend-icon="mdi-creation"
          :disabled="scrapingAll || isScraping"
          @click="askConfirm('ai')"
        />
        <VListItem
          title="强制刷新封面与元数据"
          prepend-icon="mdi-image-refresh-outline"
          :disabled="scrapingAll || isScraping"
          @click="askConfirm('force')"
        />
        <VListSubheader>设置</VListSubheader>
        <VListItem title="书架与入库设置" prepend-icon="mdi-cog-outline" to="/setting?tab=library" />
      </MoreActions>
    </ShelfHeader>

    <section
      v-if="confirmation"
      ref="confirmBar"
      class="shelf-confirm mb-3"
      tabindex="-1"
      role="group"
      aria-labelledby="shelf-confirm-title"
      aria-describedby="shelf-confirm-text"
      @keydown.esc="confirming = null"
    >
      <div class="shelf-confirm__body">
        <strong id="shelf-confirm-title">{{ confirmation.title }}</strong>
        <p id="shelf-confirm-text">{{ confirmation.text }}</p>
      </div>
      <div class="d-flex gap-2">
        <VBtn
          variant="flat"
          :disabled="confirming !== 'purge' && (scrapingAll || isScraping)"
          @click="runConfirmed"
          >确认执行</VBtn
        >
        <VBtn variant="outlined" @click="confirming = null">取消</VBtn>
      </div>
    </section>

    <BatchRename
      v-if="!picking || selectedIds.length"
      :key="picking ? 'selected' : 'all'"
      ref="organize"
      :series-ids="selectedIds"
      hide-trigger
      @changed="refresh"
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
            {{ stats?.scan?.skipped ?? 0 }} / 损坏文件 {{ stats?.scan?.corrupt ?? 0 }}）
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
    <div v-if="activeTab !== 'shelf'" class="d-flex align-center justify-space-between mb-3">
      <h1 class="text-h6">{{ tools[activeTab] }}</h1>
      <VBtn variant="text" prepend-icon="mdi-arrow-left" to="/manga">返回书架</VBtn>
    </div>
    <div v-else class="shelf-controls mb-3">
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
          variant="tonal"
          :color="optionsOpen || hasActiveFilters ? 'primary' : undefined"
          :aria-expanded="optionsOpen"
          aria-controls="shelf-options"
          @click="optionsOpen = !optionsOpen"
          :append-icon="optionsOpen ? 'mdi-chevron-up' : 'mdi-chevron-down'"
          >筛选与显示</VBtn
        >
      </div>
      <div v-show="optionsOpen" id="shelf-options" class="shelf-options mt-2">
        <SmartShelves compact :filters="filters" @apply="setFilters" />
        <CoverSizeControl v-if="!picking && seriesList.length" />
      </div>
    </div>

    <!-- 三个列表共用：没有旧内容时整块说明失败，有旧内容时保留列表，只提示刷新失败。 -->
    <div v-if="listFailed && !rowCount" class="shelf-empty mb-3" role="alert">
      <span class="mp-empty-bubble">{{ listName }}加载失败</span>
      <div class="shelf-start">
        <p>没有读到数据，不代表内容为空。请检查服务连接后重试。</p>
        <VBtn variant="flat" :loading="loading" @click="refresh">重试</VBtn>
      </div>
    </div>
    <VAlert v-else-if="listFailed || statsFailed" type="warning" variant="tonal" class="mb-3">
      <div class="d-flex flex-wrap align-center justify-space-between gap-2">
        <span>{{
          listFailed
            ? `${listName}刷新失败，下方仍是上次读到的内容。`
            : '书架统计读取失败，数量和任务进度可能不准。'
        }}</span>
        <VBtn size="small" variant="outlined" :loading="loading" @click="refresh">重试</VBtn>
      </div>
    </VAlert>

    <!-- 书架网格 -->
    <div v-if="activeTab === 'shelf'">
      <LocalDeleteDialog ref="deleteDialog" @changed="afterDelete" />
      <div v-if="picking || seriesList.length || hasActiveFilters" class="d-flex flex-wrap align-center gap-2 mb-3">
        <span v-if="picking || seriesList.length" class="num text-body-2 text-medium-emphasis">{{
          picking ? `已选 ${selectedIds.length} 部` : `共 ${totalSeries} 部`
        }}</span>
        <VBtn
          v-if="hasActiveFilters && !picking"
          size="small"
          variant="text"
          prepend-icon="mdi-close"
          @click="resetAllFilters"
          >清空筛选</VBtn
        >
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
          v-else-if="seriesList.length"
          size="small"
          variant="tonal"
          prepend-icon="mdi-checkbox-multiple-marked-outline"
          @click="picking = true"
          >多选</VBtn
        >
      </div>
      <VProgressLinear v-if="loading && seriesList.length" indeterminate color="primary" class="mb-3" />
      <ShelfGrid
        v-if="shelfPending || seriesList.length"
        label="书架"
        :loading="shelfPending"
        @click.capture="rememberPosition"
      >
        <MangaCoverCard
          v-for="series in seriesList"
          :key="series.id"
          :title="seriesTitle(series)"
          :subtitle="series.authors.join(' / ') || '未知作者'"
          :cover="series.cover_url"
          :to="detailRoute(series.id)"
          :progress="reading[series.id]"
          :action="resumeAction(series.id)"
          :picking="picking"
          :picked="selectedIds.includes(series.id)"
          @pick="togglePick(series.id)"
          @contextmenu.prevent="startSelection(series.id)"
        >
          <template #badges>
            <span v-if="series.corrupt_count > 0" class="mp-speech-badge">损坏文件 {{ series.corrupt_count }}</span>
            <span v-if="series.duplicate_count > 0" class="mp-speech-badge">重复 {{ series.duplicate_count }}</span>
            <span v-if="series.archived_count" class="mp-speech-badge">已归档</span>
          </template>
          <template #meta
            ><span class="num">{{ seriesMeta(series) }}</span></template
          >
          <template v-if="!picking" #actions>
            <MoreActions compact :label="`${seriesTitle(series)} 的操作`">
              <VListItem
                title="查看详情"
                prepend-icon="mdi-book-open-outline"
                :to="detailRoute(series.id)"
                @click="rememberPosition"
              />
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
          </template>
        </MangaCoverCard>
      </ShelfGrid>
      <div v-else-if="!listFailed" class="shelf-empty">
        <template v-if="hasActiveFilters || (stats?.series_count && !statsFailed)">
          <span class="mp-empty-bubble">没有符合条件的漫画。</span>
          <VBtn variant="outlined" size="small" @click="resetAllFilters">清空筛选</VBtn>
        </template>
        <template v-else-if="isScanning">
          <span class="mp-empty-bubble" role="status">正在扫描书架，完成后自动显示漫画。</span>
        </template>
        <template v-else-if="statsFailed">
          <span class="mp-empty-bubble">没有读到漫画，统计也读取失败，暂时无法确认书架是否为空。</span>
        </template>
        <template v-else>
          <span class="mp-empty-bubble">书架暂无漫画。</span>
          <div class="shelf-start">
            <p>已有漫画目录？先配置目录，再扫描建立索引，保留原目录结构。</p>
            <div class="d-flex flex-wrap gap-2 justify-center">
              <VBtn variant="flat" to="/setting?tab=library">配置书架目录</VBtn>
              <VBtn variant="outlined" :disabled="startingScan" @click="triggerScan(false)">扫描已有目录</VBtn>
            </div>
          </div>
        </template>
      </div>

      <ShelfPager v-model="page" :length="Math.ceil(totalSeries / pageSize)" label="书架分页" />
    </div>

    <!-- 损坏文件列表 -->
    <VCard v-else-if="activeTab === 'corrupt'" v-show="corruptItems.length || !listFailed">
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
            <td class="text-uppercase text-caption">{{ item.file_format }}</td>
            <td class="num">{{ formatBytes(item.file_size) }}</td>
            <td class="text-error">{{ item.corrupt_reason || '未知错误' }}</td>
            <td class="text-caption text-medium-emphasis">{{ item.file_path }}</td>
          </tr>
          <tr v-if="!corruptItems.length">
            <td colspan="5" class="text-center text-medium-emphasis py-6">
              <template v-if="loading">正在读取损坏文件…</template>
              <template v-else><VIcon icon="mdi-check-circle-outline" /> 未检测到损坏文件</template>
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
          <span class="text-caption text-medium-emphasis">{{ group.items.length }} 项</span>
        </VCardTitle>
        <VTable density="compact">
          <tbody>
            <tr v-for="item in group.items" :key="item.id">
              <td>{{ item.file_name }}</td>
              <td class="text-uppercase text-caption">{{ item.file_format }}</td>
              <td>{{ item.page_count }} 页</td>
              <td>{{ item.resolution || '尺寸未知' }}</td>
              <td>{{ item.translator || '汉化组未知' }}</td>
              <td class="num">{{ formatBytes(item.file_size) }}</td>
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
      <p v-if="!duplicateGroups.length && !listFailed" class="text-body-2 text-medium-emphasis pa-4">
        {{ loading ? '正在读取重复漫画…' : '当前未检测到重复漫画。' }}
      </p>
    </div>
  </div>
</template>

<style scoped>
.shelf-nav {
  display: grid !important;
  grid-template-columns: minmax(0, 1fr) auto;
}
.shelf-nav :deep(.shelf-switch) {
  width: fit-content;
  max-width: 100%;
}
.shelf-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 10rem auto;
  gap: 8px;
  align-items: center;
}
.shelf-search > * {
  min-width: 0;
}
.shelf-options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding-block: 10px;
  border-block-end: var(--mp-thin-border);
}
.shelf-options :deep(.smart-shelves--compact > .flex-nowrap) {
  max-width: 100%;
  flex-wrap: wrap !important;
}
.shelf-scan__percent {
  margin-inline-start: 0.35em;
}
/* 扫描中按钮兼作状态显示，禁用后仍要看得清。 */
.shelf-scan.v-btn--disabled {
  opacity: 0.75;
}
.shelf-confirm {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 20px;
  padding: 14px 16px;
  border: var(--mp-frame-border);
  background: var(--mp-tone-soft) var(--mp-paper);
}
.shelf-confirm:focus-visible {
  outline: 2px solid var(--mp-ink);
  outline-offset: 3px;
}
.shelf-confirm__body {
  flex: 1 1 20rem;
  min-inline-size: 0;
}
.shelf-confirm__body strong {
  font-size: var(--mp-text-title);
}
.shelf-confirm__body p {
  margin: 4px 0 0;
  font-size: var(--mp-text-subbody);
  line-height: var(--mp-leading-relaxed);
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
  font-size: var(--mp-text-body);
}
@media (max-width: 36rem) {
  .shelf-nav :deep(.shelf-switch) {
    width: 100%;
  }
  /* 手机上只留图标，扫描时显示百分比；名称由 aria-label 提供。 */
  .shelf-scan {
    min-inline-size: 2.5rem;
    padding-inline: 0.6rem;
  }
  .shelf-scan :deep(.v-btn__prepend) {
    margin-inline: 0;
  }
  .shelf-scan__text {
    display: none;
  }
  .shelf-search {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .shelf-query {
    grid-column: 1 / -1;
  }
}
@media (max-width: 360px) {
  .shelf-nav :deep(.shelf-switch .v-icon) {
    display: none;
  }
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
</style>
