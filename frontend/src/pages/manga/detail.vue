<script setup lang="ts">
import MoreActions from '@/components/manga/MoreActions.vue'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import VersionHub from '@/components/manga/VersionHub.vue'
import BatchRename from '@/components/manga/BatchRename.vue'
import LocalDeleteDialog from '@/components/manga/LocalDeleteDialog.vue'
import SeriesBinding from '@/components/manga/SeriesBinding.vue'
import SeriesMark from '@/components/manga/SeriesMark.vue'
import SeriesRadarChart from '@/components/manga/SeriesRadarChart.vue'
import SeriesRelations from '@/components/manga/SeriesRelations.vue'
import { mangaU115Api } from '@/api/mangaU115'
import { readerApi, type SeriesProgress } from '@/api/mangaReader'
import { useUserStore } from '@/stores'
import { buildUserPermissionContext, hasItemPermission, PERMISSION_FEATURE } from '@/utils/permission'
import { useRoute, useRouter } from 'vue-router'
import {
  MANGA_STATUS_LABELS,
  availabilityLabels,
  compareMetadata,
  metadataPageId,
  type SeriesChange,
  formatBytes,
  mangaApi,
  type MangaItem,
  type MangaSeries,
  type MetadataCandidate,
} from '@/api/manga'

const route = useRoute()
const router = useRouter()
function backToShelf() {
  const previous = router.options.history.state.back
  if (typeof previous === 'string' && /^\/manga(?:\/all)?(?:\?|#|$)/.test(previous)) router.back()
  else void router.push('/manga')
}

const seriesId = computed(() => Number(route.query.id || 0))
const loading = ref(false)
const series = ref<MangaSeries | null>(null)
const items = ref<MangaItem[]>([])

const selected = ref<number[]>([])
const versions = ref<InstanceType<typeof VersionHub>>()
const organize = ref<InstanceType<typeof BatchRename>>()
const merge = ref<InstanceType<typeof SeriesBinding>>()
function readable(item: MangaItem) {
  return !item.missing && !item.is_corrupt && item.availability === 'available'
}
const user = useUserStore()
const canSearch = computed(() =>
  hasItemPermission(
    { permission: 'search', feature: PERMISSION_FEATURE.SEARCH_RESOURCE },
    buildUserPermissionContext(user.superUser, user.permissions),
  ),
)
const progress = shallowRef<SeriesProgress>()
const progressLoading = ref(false)
const progressFailed = ref(false)
const byVolume = computed(() => new Map(progress.value?.volumes.map(volume => [volume.id, volume])))
const readableBooks = computed(() => items.value.filter(readable))
const latestBook = computed(() => readableBooks.value.find(item => item.id === progress.value?.latest.id))
const descending = ref(false)
const directory = computed(() => (descending.value ? [...items.value].reverse() : items.value))
const directoryRoot = ref<HTMLElement>()
const jumpQuery = ref('')
const jumpMissed = ref(false)

// 仅展示顺序可反转；续读始终按服务端的卷、话自然顺序选择可读文件。
const readingAction = computed(() => {
  const books = readableBooks.value
  if (!books.length) return null
  const last = latestBook.value
  const unfinished = (item: MangaItem) => !byVolume.value.get(item.id)?.finished
  if (!last) return { book: books[0], label: '开始阅读' }
  if (unfinished(last)) return { book: last, label: '继续阅读' }
  const next = books.slice(books.indexOf(last) + 1).find(unfinished)
  if (next) return { book: next, label: next.chapter_no != null ? '阅读下一话' : '阅读下一卷' }
  const earlier = books.find(unfinished)
  if (earlier) return { book: earlier, label: '继续阅读' }
  return { book: books[0], label: '重新阅读', restart: true }
})

function volumeName(item: MangaItem) {
  return (
    item.number_label ||
    (item.chapter_no != null
      ? `第 ${item.chapter_no} 话`
      : item.volume_no != null
        ? `第 ${item.volume_no} 卷`
        : item.title)
  )
}

function locate(id: number) {
  const row = directoryRoot.value?.querySelector<HTMLElement>(`[data-volume="${id}"]`)
  row?.focus({ preventScroll: true })
  row?.scrollIntoView({ block: 'center' })
}

function openChapter(item: MangaItem) {
  if (!readable(item)) return
  void router.push({
    path: '/manga/reader',
    query: { id: item.id, restart: byVolume.value.get(item.id)?.finished ? '1' : undefined },
  })
}

function jumpToVolume() {
  const query = jumpQuery.value.trim().normalize('NFKC').toLowerCase()
  if (!query) return
  const number = query.match(/^(?:第\s*)?(\d+(?:\.\d+)?)\s*([卷话話])?$/)
  const item = directory.value.find(book => {
    if (!number)
      return [book.number_label, book.title, book.file_name].some(text => text?.toLowerCase().includes(query))
    const value = Number(number[1])
    if (number[2] === '卷') return book.volume_no === value
    if (number[2]) return book.chapter_no === value
    return (book.chapter_no ?? book.volume_no) === value
  })
  jumpMissed.value = !item
  if (item) locate(item.id)
}
const deleteDialog = ref<InstanceType<typeof LocalDeleteDialog>>()
async function afterDelete(removed: number[]) {
  if (removed.includes(seriesId.value)) {
    series.value = null
    items.value = []
    await router.replace('/manga')
  } else await loadDetail()
}
const changes = ref<SeriesChange[]>([])
const historyDialog = ref(false)
const gaps = ref<{ volumes: string[]; chapters: string[] }>({ volumes: [], chapters: [] })
// 任一类缺号超过此数量就默认折叠，避免长编号把目录挤出首屏。
const GAP_LIMIT = 12
const gapsOpen = ref(false)
const gapsFoldable = computed(() => gaps.value.volumes.length > GAP_LIMIT || gaps.value.chapters.length > GAP_LIMIT)
const gapSummary = computed(() => {
  const { volumes, chapters } = gaps.value
  return [volumes.length && `${volumes.length} 卷`, chapters.length && `${chapters.length} 话`]
    .filter(Boolean)
    .join('、')
})
let detailSeq = 0

const canArchive = computed(() => readableBooks.value.length > 0)
const archiveDialog = ref(false)
const archiveTarget = ref('/漫画归档')
const archiveLoading = ref(false)
const archiveRunning = ref(false)
const archiveMessage = ref('')
const archiveError = ref('')
const archiveProgress = ref('')
let archiveTimer: ReturnType<typeof setInterval> | undefined

function stopArchivePolling() {
  if (archiveTimer) {
    clearInterval(archiveTimer)
    archiveTimer = undefined
  }
}

async function openArchiveDialog() {
  archiveError.value = ''
  archiveMessage.value = ''
  archiveProgress.value = ''
  archiveRunning.value = false
  try {
    const cfg = await mangaApi.getSettings()
    archiveTarget.value = cfg.u115_archive_dir || '/漫画归档'
  } catch {
    archiveTarget.value = '/漫画归档'
  }
  archiveDialog.value = true
}

function pollArchiveTask(taskId: number) {
  stopArchivePolling()
  archiveTimer = setInterval(async () => {
    try {
      const res = await mangaApi.listTasks(1)
      const task = res.items.find(item => item.id === taskId)
      if (!task) return
      const progress = task.progress || {}
      const count = progress.total != null ? `${progress.processed ?? 0}/${progress.total}` : ''
      archiveProgress.value = [count, String(progress.current_title || progress.message || '')]
        .filter(Boolean)
        .join(' · ')
      if (task.status === 'completed') {
        stopArchivePolling()
        archiveRunning.value = false
        archiveMessage.value = '归档完成，本地文件已清理'
        await loadDetail()
      } else if (['failed', 'cancelled', 'skipped'].includes(task.status)) {
        stopArchivePolling()
        archiveRunning.value = false
        archiveError.value = task.error || '归档任务未完成'
        await loadDetail()
      }
    } catch {
      // 网络抖动时继续轮询，关闭弹窗或任务结束即可停止。
    }
  }, 2000)
}

async function startArchive() {
  if (!series.value || archiveLoading.value || archiveRunning.value) return
  archiveLoading.value = true
  archiveError.value = ''
  archiveMessage.value = ''
  archiveProgress.value = ''
  try {
    const res = await mangaU115Api.archive({
      series_id: series.value.id,
      target_dir: archiveTarget.value.trim() || undefined,
    })
    if (res.task_id) {
      archiveRunning.value = true
      archiveMessage.value = '已加入 115 归档队列，正在上传并核验…'
      pollArchiveTask(res.task_id)
    } else {
      archiveMessage.value = '已加入 115 归档队列'
    }
  } catch (error) {
    archiveError.value = error instanceof Error ? error.message : '归档任务启动失败'
  } finally {
    archiveLoading.value = false
  }
}

watch(archiveDialog, open => {
  if (!open) stopArchivePolling()
})

async function showHistory() {
  changes.value = await mangaApi.history(seriesId.value)
  historyDialog.value = true
}
async function restoreVersion(id: number) {
  await mangaApi.restoreHistory(seriesId.value, id)
  historyDialog.value = false
  await loadDetail()
}
function afterBinding(id: number) {
  if (id === seriesId.value) void loadDetail()
  else void router.replace({ path: '/manga/detail', query: { id: String(id) } })
}

// 元数据编辑
const editDialog = ref(false)
const editForm = ref<
  Partial<MangaSeries> & {
    aliasesText?: string
    authorsText?: string
    circlesText?: string
    tagsText?: string
    sync_comicinfo?: boolean
  }
>({})

// 全源搜索时精确 ID 默认使用 Bangumi，单源模式使用对应的 ID 类型。
const sourceLabels: Record<string, string> = {
  all: '全部来源',
  bangumi: 'Bangumi',
  anilist: 'AniList',
  mangadex: 'MangaDex',
  mangaupdates: 'MangaUpdates',
  kitsu: 'Kitsu',
}
const sourceUrls: Record<string, string> = {
  bangumi: 'https://bgm.tv/subject/',
  anilist: 'https://anilist.co/manga/',
  mangadex: 'https://mangadex.org/title/',
  mangaupdates: 'https://www.mangaupdates.com/series/',
  kitsu: 'https://kitsu.app/manga/',
}
const scrapeSource = ref('all')
const idSource = computed(() => (scrapeSource.value === 'all' ? 'bangumi' : scrapeSource.value))
const scrapeDialog = ref(false)
const scrapeQuery = ref('')
const scrapeLoading = ref(false)
const candidates = ref<MetadataCandidate[]>([])
const scrapeErrors = ref<Record<string, string>>({})
const applyingKey = ref('')
const subjectIdInput = ref('')
const subjectLookupLoading = ref(false)

// ComicInfo.xml 编辑
const ciDialog = ref(false)
const ciItem = ref<MangaItem | null>(null)
const ciJsonText = ref('')
const ciError = ref('')

// 进度读取与详情并行，慢请求或失败不阻塞目录；切换系列、归档、重试时废弃旧响应。
let progressSeq = 0
async function refreshProgress() {
  const id = seriesId.value
  const seq = ++progressSeq
  progressLoading.value = true
  progressFailed.value = false
  try {
    const result = await readerApi.progress([id])
    if (seq === progressSeq && id === seriesId.value) progress.value = result[id]
  } catch {
    if (seq !== progressSeq || id !== seriesId.value) return
    progress.value = undefined
    progressFailed.value = true
  } finally {
    if (seq === progressSeq) progressLoading.value = false
  }
}

async function loadDetail() {
  const id = seriesId.value
  const request = ++detailSeq
  if (series.value?.id !== id) {
    series.value = null
    items.value = []
    selected.value = []
    gaps.value = { volumes: [], chapters: [] }
    gapsOpen.value = false
    progress.value = undefined
    descending.value = false
    jumpQuery.value = ''
    jumpMissed.value = false
  }
  if (!id) {
    progressSeq++
    loading.value = false
    return
  }
  loading.value = true
  void refreshProgress()
  try {
    const res = await mangaApi.getSeriesDetail(id)
    if (request !== detailSeq || id !== seriesId.value) return
    gaps.value = res.gaps
    selected.value = []
    series.value = res.series
    items.value = res.items
  } finally {
    if (request === detailSeq) loading.value = false
  }
}

function openEdit() {
  if (!series.value) return
  editForm.value = {
    title: series.value.title,
    title_zh: series.value.title_zh || '',
    title_ja: series.value.title_ja || '',
    title_en: series.value.title_en || '',
    aliasesText: (series.value.aliases || []).join('\n'),
    authorsText: (series.value.authors || []).join(', '),
    circlesText: (series.value.circles || []).join(', '),
    tagsText: (series.value.tags || []).join(', '),
    status: series.value.status || 'unknown',
    publisher: series.value.publisher || '',
    year: series.value.year || null,
    rating: series.value.rating || null,
    language: series.value.language || 'zh',
    summary: series.value.summary || '',
    metadata_locked: true,
    sync_comicinfo: true,
  }
  editDialog.value = true
}

function splitCsv(text?: string): string[] {
  return (text || '')
    .split(/[,，\n]/)
    .map(s => s.trim())
    .filter(Boolean)
}

async function saveEdit() {
  if (!series.value) return
  await mangaApi.updateSeries(series.value.id, {
    title: editForm.value.title,
    title_zh: editForm.value.title_zh || null,
    title_ja: editForm.value.title_ja || null,
    title_en: editForm.value.title_en || null,
    aliases: splitCsv(editForm.value.aliasesText),
    authors: splitCsv(editForm.value.authorsText),
    circles: splitCsv(editForm.value.circlesText),
    tags: splitCsv(editForm.value.tagsText),
    status: editForm.value.status,
    publisher: editForm.value.publisher || null,
    year: editForm.value.year ? Number(editForm.value.year) : null,
    rating: editForm.value.rating ? Number(editForm.value.rating) : null,
    language: editForm.value.language || null,
    summary: editForm.value.summary || null,
    metadata_locked: Boolean(editForm.value.metadata_locked),
    sync_comicinfo: Boolean(editForm.value.sync_comicinfo),
  })
  editDialog.value = false
  await loadDetail()
}

function openScrape() {
  if (!series.value) return
  scrapeQuery.value = series.value.title_zh || series.value.title
  candidates.value = []
  scrapeErrors.value = {}
  subjectIdInput.value = ''
  scrapeDialog.value = true
  runScrapeSearch()
}

// 切换关键词、系列或关闭弹窗后，过期响应不得更新候选列表。
let searchController: AbortController | undefined
function cancelSearch() {
  searchController?.abort()
  searchController = undefined
  scrapeLoading.value = false
  candidates.value = []
  scrapeErrors.value = {}
}
watch(scrapeQuery, cancelSearch, { flush: 'sync' })
watch(scrapeSource, () => {
  cancelSearch()
  subjectIdInput.value = ''
  if (scrapeDialog.value) void runScrapeSearch()
})
watch(scrapeDialog, open => {
  if (!open) cancelSearch()
})
watch(seriesId, () => {
  scrapeDialog.value = false
})
onBeforeUnmount(cancelSearch)
onBeforeUnmount(stopArchivePolling)

async function runScrapeSearch() {
  const query = scrapeQuery.value?.trim()
  if (!query || scrapeLoading.value || applyingKey.value) return
  cancelSearch()
  const controller = new AbortController()
  searchController = controller
  scrapeLoading.value = true
  try {
    // 各来源独立显示结果，不让单个慢接口阻塞其他候选。
    const sources = scrapeSource.value === 'all' ? Object.keys(sourceUrls) : [scrapeSource.value]
    await Promise.all(
      sources.map(async source => {
        try {
          const res = await mangaApi.searchMetadata(query, 8, controller.signal, source)
          if (controller.signal.aborted) return
          candidates.value.push(...res.candidates)
          candidates.value.sort(compareMetadata)
          Object.assign(scrapeErrors.value, res.errors || {})
        } catch (error) {
          if (!controller.signal.aborted)
            scrapeErrors.value[source] = error instanceof Error ? error.message : '检索失败，请重试'
        }
      }),
    )
  } finally {
    if (searchController === controller) scrapeLoading.value = false
  }
}

async function applyCandidate(cand: Pick<MetadataCandidate, 'source' | 'id'>) {
  if (!series.value || applyingKey.value || series.value.id !== seriesId.value) return
  const target = series.value.id
  searchController?.abort()
  scrapeLoading.value = false
  scrapeErrors.value = {}
  applyingKey.value = `${cand.source}-${cand.id}`
  try {
    await mangaApi.matchSeriesMetadata(target, cand, true, true)
    if (target !== seriesId.value) return
    scrapeDialog.value = false
    await loadDetail()
  } catch (error) {
    if (target === seriesId.value && scrapeDialog.value) {
      scrapeErrors.value = { [cand.source]: error instanceof Error ? error.message : '匹配失败，请重试' }
    }
  } finally {
    applyingKey.value = ''
  }
}

async function applyBySubjectId() {
  const sid = subjectIdInput.value?.trim() ?? ''
  const source = idSource.value
  const valid = source === 'mangadex' ? /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i : /^\d+$/
  if (!valid.test(sid)) {
    scrapeErrors.value = { [source]: source === 'mangadex' ? '请输入完整的漫画 UUID' : '请输入数字条目 ID' }
    return
  }
  if (subjectLookupLoading.value || applyingKey.value) return
  subjectLookupLoading.value = true
  scrapeErrors.value = {}
  try {
    // 由绑定接口一次性拉取详情，不再预查同一个 ID。
    await applyCandidate({ source, id: sid })
  } finally {
    subjectLookupLoading.value = false
  }
}

function candidateKey(cand: MetadataCandidate): string {
  return `${cand.source}-${cand.id}`
}

async function syncAllComicInfo() {
  if (!series.value) return
  await mangaApi.syncSeriesComicInfo(series.value.id)
  await loadDetail()
}

async function openComicInfo(item: MangaItem) {
  const res = await mangaApi.readComicInfo(item.id)
  ciItem.value = item
  ciError.value = ''
  ciJsonText.value = JSON.stringify(res.comicinfo || {}, null, 2)
  ciDialog.value = true
}

async function saveComicInfo() {
  if (!ciItem.value) return
  ciError.value = ''
  let parsed: Record<string, unknown>
  try {
    parsed = JSON.parse(ciJsonText.value)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      ciError.value = 'ComicInfo 必须为 JSON 对象'
      return
    }
  } catch (err) {
    ciError.value = `JSON 格式错误：${err instanceof Error ? err.message : String(err)}`
    return
  }
  await mangaApi.writeComicInfo(ciItem.value.id, parsed)
  ciDialog.value = false
  await loadDetail()
}

async function convertToCbz(item: MangaItem) {
  await mangaApi.convertItemToCbz(item.id)
  await loadDetail()
}

onMounted(loadDetail)
watch(seriesId, loadDetail)
function refreshWhenVisible() {
  if (!document.hidden && series.value?.id === seriesId.value && !loading.value) void refreshProgress()
}
onMounted(() => document.addEventListener('visibilitychange', refreshWhenVisible))
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', refreshWhenVisible)
  detailSeq++
  progressSeq++
})
</script>

<template>
  <div class="pa-2 pa-md-4">
    <VBtn variant="text" prepend-icon="mdi-arrow-left" class="mb-3" @click="backToShelf"> 返回书架 </VBtn>
    <LocalDeleteDialog ref="deleteDialog" @changed="afterDelete" />

    <VProgressLinear v-if="loading && series" indeterminate color="primary" class="mb-3" />

    <VCard v-if="loading && !series" class="mb-4 pa-4 detail-hero" aria-label="加载漫画详情">
      <div class="detail-hero__content">
        <div class="series-cover">
          <div class="mp-cover-frame series-jacket detail-skel-block" />
        </div>
        <div class="series-head">
          <div class="detail-skel-line detail-skel-line--title mb-3" />
          <div class="detail-skel-line detail-skel-line--meta mb-4" />
          <div class="detail-skel-line detail-skel-line--btn" />
        </div>
        <div class="series-body">
          <div class="detail-skel-line detail-skel-line--meta mb-2" />
          <div class="detail-skel-line mb-2" />
          <div class="detail-skel-line" style="inline-size: 80%" />
        </div>
      </div>
    </VCard>

    <VCard v-if="series" class="mb-4 pa-4 detail-hero">
      <div
        v-if="series.cover_url"
        class="detail-hero__backdrop"
        :style="{ backgroundImage: `url(${series.cover_url})` }"
        aria-hidden="true"
      />
      <div class="detail-hero__content">
        <div class="series-cover">
          <div class="mp-cover-frame series-jacket">
            <VImg v-if="series.cover_url" :src="series.cover_url" cover height="100%" />
            <VIcon v-else icon="mdi-book-open-page-variant-outline" size="48" />
          </div>
        </div>
        <div class="series-head">
          <div class="d-flex flex-wrap align-center gap-2 mb-2">
            <h2 class="series-title text-break">{{ series.title_zh || series.title }}</h2>
            <VChip
              v-if="series.status === 'hiatus' || series.status === 'cancelled'"
              :color="(MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).color"
              size="small"
            >
              {{ (MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).label }}
            </VChip>
            <VChip v-if="series.metadata_locked" size="small" color="info" prepend-icon="mdi-lock">已锁定</VChip>
            <VBtn
              v-if="series.metadata_source && sourceUrls[series.metadata_source] && series.metadata_id"
              size="x-small"
              variant="text"
              color="primary"
              prepend-icon="mdi-open-in-new"
              class="metadata-link"
              :href="sourceUrls[series.metadata_source] + metadataPageId(series.metadata_source, series.metadata_id)"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ series.metadata_source }} #{{ series.metadata_id }}
            </VBtn>
          </div>

          <div class="text-body-2 text-medium-emphasis mb-2 d-flex flex-wrap gap-x-3 gap-y-1">
            <span>{{ (MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).label }}</span>
            <span v-if="series.rating">★ {{ series.rating }}</span>
            <span v-if="series.year">{{ series.year }}</span>
            <span v-if="series.publisher">{{ series.publisher }}</span>
            <span v-if="series.metadata_source && !(sourceUrls[series.metadata_source] && series.metadata_id)">{{
              series.metadata_source
            }}</span>
          </div>

          <div v-if="latestBook && progress" class="reading-position mb-3">
            <span
              >上次阅读：{{ volumeName(latestBook) }} · 第 {{ progress.latest.page }} /
              {{ progress.latest.total }} 页</span
            >
            <span>已读完 {{ progress.finished_count }} / {{ progress.readable_count }} 个可读条目</span>
          </div>
          <div v-if="progressFailed && readingAction" class="mb-2 text-body-2" role="status">
            未能获取阅读进度，可从目录选择卷话。<VBtn size="small" variant="text" @click="refreshProgress">重试</VBtn>
          </div>
          <div class="series-actions d-flex flex-wrap gap-2 align-center">
            <VBtn
              v-if="readingAction"
              color="primary"
              prepend-icon="mdi-book-open-page-variant"
              class="reading-action series-primary"
              :loading="progressLoading || loading"
              :disabled="progressLoading || loading"
              :to="{
                path: '/manga/reader',
                query: { id: readingAction.book.id, restart: readingAction.restart ? '1' : undefined },
              }"
              >{{ readingAction.label }} · {{ volumeName(readingAction.book) }}</VBtn
            >
            <template v-else>
              <span class="text-body-2">暂无可读的本地文件</span>
              <VBtn
                v-if="canSearch"
                prepend-icon="mdi-magnify"
                color="primary"
                class="series-primary"
                :to="{ path: '/resource', query: { keyword: series.title_zh || series.title } }"
                >查找资源</VBtn
              >
            </template>
            <SeriesMark :series-id="series.id" />
            <MangaFollow :series-id="series.id" />
            <MoreActions label="管理系列" wide>
              <VListItem title="编辑元数据" prepend-icon="mdi-pencil-outline" @click="openEdit" />
              <VListItem title="多源刮削 / 手动纠错" prepend-icon="mdi-magnify-scan" @click="openScrape" />
              <VListItem title="更多工具" prepend-icon="mdi-dots-horizontal" append-icon="mdi-chevron-right">
                <VMenu activator="parent" location="end" :close-on-content-click="true">
                  <VList density="compact" min-width="210">
                    <VListItem
                      title="辅助识别"
                      prepend-icon="mdi-auto-fix"
                      :to="{ path: '/manga/manage', query: { tab: 'identify', ids: series.id } }"
                    />
                    <VListItem title="修改历史" prepend-icon="mdi-history" @click="showHistory" />
                    <VListItem title="回写全部 ComicInfo.xml" prepend-icon="mdi-file-xml-box" @click="syncAllComicInfo" />
                    <VDivider class="my-1" />
                    <VListItem title="切换版本" prepend-icon="mdi-bookshelf" @click="versions?.show()" />
                    <VListItem title="合并系列" prepend-icon="mdi-call-merge" @click="merge?.show()" />
                    <VListItem title="批量整理" prepend-icon="mdi-file-edit-outline" @click="organize?.show()" />
                    <VListItem
                      title="封面与备份"
                      prepend-icon="mdi-image-edit-outline"
                      :to="{ path: '/manga/manage', query: { tab: 'collection', ids: series.id } }"
                    />
                    <VListItem
                      v-if="canArchive"
                      title="归档到 115"
                      prepend-icon="mdi-cloud-upload-outline"
                      @click="openArchiveDialog"
                    />
                  </VList>
                </VMenu>
              </VListItem>
              <VDivider class="my-1" />
              <VListItem
                title="删除本地漫画"
                class="text-error"
                prepend-icon="mdi-delete-outline"
                @click="deleteDialog?.open({ series_ids: [series.id] })"
              />
            </MoreActions>
          </div>
        </div>
        <div class="series-body">
          <div
            v-if="series.title_ja || series.title_en"
            class="text-body-2 text-medium-emphasis mb-2 d-flex flex-wrap gap-x-3 gap-y-1"
          >
            <span v-if="series.title_ja">日：{{ series.title_ja }}</span>
            <span v-if="series.title_en">英：{{ series.title_en }}</span>
          </div>

          <!-- 别名本身就是 summary：收起时截成一行，展开后换行显示全部。 -->
          <details v-if="series.aliases.length" class="series-aliases text-caption text-medium-emphasis mb-2">
            <summary>别名：{{ series.aliases.join(' / ') }}</summary>
          </details>

          <div
            v-if="series.authors.length || series.circles.length || series.tags.length"
            class="text-body-2 mb-2 d-flex flex-column gap-1"
          >
            <div v-if="series.authors.length">
              <span class="text-medium-emphasis">作者：</span>{{ series.authors.join(' / ') }}
            </div>
            <div v-if="series.circles.length">
              <span class="text-medium-emphasis">社团：</span>{{ series.circles.join(' / ') }}
            </div>
            <div v-if="series.tags.length" class="text-caption text-medium-emphasis">
              {{ series.tags.join(' · ') }}
            </div>
          </div>

          <p v-if="series.summary" class="series-summary mt-3 mb-0 text-break">{{ series.summary }}</p>
          <VersionHub ref="versions" :key="`version-${series.id}`" :series-id="series.id" @changed="loadDetail" />
          <BatchRename ref="organize" hide-trigger :series-ids="[series.id]" @changed="loadDetail" />
          <SeriesBinding ref="merge" hide-trigger :source-id="seriesId" @saved="afterBinding" />
        </div>
        <div class="series-radar d-flex align-start justify-md-end">
          <SeriesRadarChart compact :tags="series.tags" :metadata-source="series.metadata_source" />
        </div>
      </div>
    </VCard>

    <p v-if="series?.scrape_error" class="text-caption text-medium-emphasis mb-3">
      刮削提示：{{ series.scrape_error }}
      <span v-if="series.next_retry_at">
        · 下次可重试：{{ new Date(series.next_retry_at * 1000).toLocaleString() }}</span
      >
    </p>
    <VAlert v-if="gaps.volumes.length || gaps.chapters.length" type="warning" variant="tonal" class="mb-3">
      <strong>编号缺口</strong>（按已收录的最大整数编号检查）
      <div v-if="gapsFoldable" class="d-flex flex-wrap align-center gap-2">
        <span>缺 {{ gapSummary }}</span>
        <VBtn size="small" variant="text" :aria-expanded="gapsOpen" @click="gapsOpen = !gapsOpen">{{
          gapsOpen ? '收起' : '展开'
        }}</VBtn>
      </div>
      <template v-if="!gapsFoldable || gapsOpen">
        <div v-if="gaps.volumes.length">缺卷：{{ gaps.volumes.join('、') }}</div>
        <div v-if="gaps.chapters.length">缺话：{{ gaps.chapters.join('、') }}</div>
      </template>
    </VAlert>
    <VDialog v-model="historyDialog" max-width="660" scrollable>
      <VCard>
        <VCardTitle>修改历史</VCardTitle>
        <VCardText>
          <p class="text-medium-emphasis text-caption mb-3">还原后将锁定系列元数据，不会覆盖漫画文件。</p>
          <div v-if="!changes.length" class="mp-empty-bubble mb-4">暂无修改记录</div>
          <div v-for="change in changes" :key="change.id" class="py-3 border-b">
            <div class="d-flex flex-wrap align-center gap-2">
              <strong>{{ change.action }}</strong>
              <span class="text-caption">{{ new Date(change.created_at * 1000).toLocaleString() }}</span>
              <VSpacer />
              <VBtn
                v-if="change.snapshot.title"
                size="small"
                variant="tonal"
                color="primary"
                @click="restoreVersion(change.id)"
                >还原此版本</VBtn
              >
            </div>
            <div v-if="change.snapshot.title" class="mt-1 text-body-2">
              {{ change.snapshot.title_zh || change.snapshot.title }} ·
              {{ change.snapshot.authors?.join(' / ') || '未知作者' }}
            </div>
            <details v-if="change.snapshot.title" class="text-caption">
              <summary>修改前的字段</summary>
              <pre style="white-space: pre-wrap; overflow-wrap: anywhere">{{
                JSON.stringify(change.snapshot, null, 2)
              }}</pre>
            </details>
          </div>
        </VCardText>
        <VCardActions><VSpacer /><VBtn @click="historyDialog = false">关闭</VBtn></VCardActions>
      </VCard>
    </VDialog>
    <VDialog v-model="archiveDialog" max-width="620" scrollable>
      <VCard>
        <VCardTitle>归档到 115 网盘</VCardTitle>
        <VDivider />
        <VCardText>
          <p class="text-caption text-medium-emphasis mb-3">
            将本系列可用本地文件上传到指定 115 目录，核验大小后删除本地文件以释放 NAS 空间。归档后可在「115
            云书架」取回。
          </p>
          <VTextField
            v-model="archiveTarget"
            label="115 归档目录（网盘路径）"
            placeholder="/漫画归档"
            variant="outlined"
            density="compact"
            hint="实际会创建「目标目录 / 系列名」并保留原文件名。"
          />
          <p v-if="archiveMessage" class="text-body-2 mt-3 mb-0">{{ archiveMessage }}</p>
          <p v-if="archiveProgress" class="text-caption text-medium-emphasis mt-2 mb-0">{{ archiveProgress }}</p>
          <VAlert v-if="archiveError" type="error" variant="tonal" density="compact" class="mt-2">
            {{ archiveError }}
          </VAlert>
        </VCardText>
        <VDivider />
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="archiveDialog = false">关闭</VBtn>
          <VBtn
            color="primary"
            variant="flat"
            prepend-icon="mdi-cloud-upload-outline"
            :loading="archiveLoading"
            :disabled="!archiveTarget.trim() || archiveRunning"
            @click="startArchive"
          >
            开始归档
          </VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
    <SeriesRelations
      v-if="series"
      :series-id="series.id"
      :metadata-source="series.metadata_source"
      :metadata-id="series.metadata_id"
    />
    <!-- 卷/话列表 -->
    <VCard v-if="series">
      <div class="chapter-heading d-flex flex-wrap align-center justify-space-between pa-3 gap-2">
        <strong>卷 / 话清单（{{ items.length }}）</strong>
        <div v-if="items.length" class="d-flex flex-wrap align-center gap-2">
          <VBtn
            v-if="latestBook"
            variant="outlined"
            size="small"
            prepend-icon="mdi-crosshairs-gps"
            @click="locate(latestBook.id)"
            >定位上次阅读</VBtn
          >
          <VBtn
            v-if="items.length > 1"
            variant="outlined"
            size="small"
            :prepend-icon="descending ? 'mdi-sort-descending' : 'mdi-sort-ascending'"
            :aria-pressed="descending"
            @click="descending = !descending"
            >{{ descending ? '倒序' : '正序' }}</VBtn
          >
          <form v-if="items.length > 1" class="chapter-jump" @submit.prevent="jumpToVolume">
            <input
              v-model="jumpQuery"
              type="search"
              aria-label="卷号、话号或标题"
              placeholder="卷号、话号或标题"
              @input="jumpMissed = false"
            />
            <VBtn size="small" type="submit" variant="flat" :disabled="!jumpQuery.trim()">跳转</VBtn>
          </form>
          <small v-if="jumpMissed" role="status">未找到对应卷话</small>
        </div>
        <VBtn
          v-if="selected.length"
          variant="tonal"
          size="small"
          color="error"
          @click="deleteDialog?.open({ item_ids: selected })"
          >删除所选卷册（{{ selected.length }}）</VBtn
        >
        <SeriesBinding v-if="selected.length" :item-ids="selected" @saved="afterBinding" />
      </div>
      <div ref="directoryRoot">
        <div
          v-for="item in directory"
          :key="item.id"
          :data-volume="item.id"
          :tabindex="readable(item) ? 0 : -1"
          class="chapter-row"
          :class="{
            'chapter-issue': item.missing || item.is_corrupt,
            'chapter-selected': selected.includes(item.id),
            'chapter-latest': item.id === latestBook?.id,
            'chapter-readable': readable(item),
          }"
          @click="openChapter(item)"
          @keydown.enter.self="openChapter(item)"
        >
          <VCheckboxBtn
            v-model="selected"
            class="flex-grow-0"
            :aria-label="`选择 ${item.file_name}`"
            :value="item.id"
            :disabled="item.availability === 'archived_115'"
            @click.stop
          />
          <div class="chapter-name">
            <div class="text-body-2 font-weight-medium text-truncate" :title="item.title">
              <strong v-if="item.number_label" class="chapter-number">{{ item.number_label }}</strong
              >{{ item.title }}
            </div>
            <div class="text-caption text-medium-emphasis text-truncate" :title="item.file_name">
              {{ item.file_name }}
            </div>
            <div class="text-caption num text-medium-emphasis d-flex flex-wrap align-center gap-1">
              <strong v-if="item.id === latestBook?.id" class="chapter-mark">上次阅读</strong>
              <template v-if="readable(item) && !progressLoading && !progressFailed">
                <span v-if="byVolume.get(item.id)?.finished">已读完</span>
                <span v-else-if="byVolume.has(item.id)"
                  >读至 {{ byVolume.get(item.id)?.page }} / {{ byVolume.get(item.id)?.total }} 页</span
                >
                <span v-else>未读</span>
              </template>
              <span
                >{{ item.file_format.toUpperCase() }} · {{ item.page_count }} 页 ·
                {{ formatBytes(item.file_size) }}</span
              >
              <VIcon
                v-if="item.has_comicinfo"
                icon="mdi-file-xml-box"
                size="small"
                title="含 ComicInfo"
                aria-label="含 ComicInfo"
              />
              <span v-if="item.is_corrupt" class="text-error" :title="item.corrupt_reason || ''">损坏文件</span>
              <span v-else-if="item.availability !== 'available'" class="text-warning">{{
                availabilityLabels[item.availability]
              }}</span>
              <span v-else-if="item.is_duplicate" class="text-warning">重复</span>
            </div>
          </div>
          <VBtn
            v-if="readable(item)"
            size="small"
            variant="tonal"
            color="primary"
            :to="{
              path: '/manga/reader',
              query: { id: item.id, restart: byVolume.get(item.id)?.finished ? '1' : undefined },
            }"
            @click.stop
            >{{ byVolume.get(item.id)?.finished ? '重读' : byVolume.has(item.id) ? '续读' : '阅读' }}</VBtn
          >
          <div @click.stop>
            <MoreActions compact :label="`${item.file_name} 的操作`">
              <VListItem title="ComicInfo" prepend-icon="mdi-file-xml-box" @click="openComicInfo(item)" />
              <VListItem
                v-if="item.file_format !== 'cbz' && !item.missing"
                title="转为 CBZ"
                prepend-icon="mdi-file-convert-outline"
                @click="convertToCbz(item)"
              />
              <VListItem
                v-if="item.availability !== 'archived_115'"
                class="text-error"
                title="删除本地卷册"
                prepend-icon="mdi-delete-outline"
                @click="deleteDialog?.open({ item_ids: [item.id] })"
              />
            </MoreActions>
          </div>
        </div>
      </div>
    </VCard>

    <!-- 手动编辑对话框 -->
    <VDialog v-model="editDialog" max-width="680" scrollable>
      <VCard>
        <VCardTitle>编辑元数据</VCardTitle>
        <VDivider />
        <VCardText>
          <VRow dense>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.title" label="主标题" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.title_zh" label="中文名" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.title_ja" label="日文名" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.title_en" label="英文名" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12">
              <VTextarea
                v-model="editForm.aliasesText"
                label="别名（每行或逗号分隔）"
                rows="2"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="editForm.authorsText"
                label="作者（逗号分隔）"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="editForm.circlesText"
                label="社团（逗号分隔）"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12">
              <VTextField v-model="editForm.tagsText" label="标签（逗号分隔）" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSelect
                v-model="editForm.status"
                :items="[
                  { title: '连载中', value: 'ongoing' },
                  { title: '已完结', value: 'completed' },
                  { title: '休刊', value: 'hiatus' },
                  { title: '停刊/腰斩', value: 'cancelled' },
                  { title: '未知', value: 'unknown' },
                ]"
                label="连载状态"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="6" sm="4">
              <VTextField v-model="editForm.year" type="number" label="年份" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VTextField
                v-model="editForm.rating"
                type="number"
                step="0.1"
                label="评分"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.publisher" label="出版社 / 连载杂志" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="editForm.language"
                label="语言 ISO (zh/ja/en)"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12">
              <VTextarea v-model="editForm.summary" label="简介" rows="3" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="6">
              <VSwitch
                v-model="editForm.metadata_locked"
                label="锁定（自动刮削不覆盖）"
                color="primary"
                density="compact"
              />
            </VCol>
            <VCol cols="6">
              <VSwitch
                v-model="editForm.sync_comicinfo"
                label="保存时回写 ComicInfo.xml"
                color="success"
                density="compact"
              />
            </VCol>
          </VRow>
        </VCardText>
        <VDivider />
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="editDialog = false">取消</VBtn>
          <VBtn color="primary" @click="saveEdit">保存</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>

    <!-- 在线刮削候选对话框 -->
    <VDialog v-model="scrapeDialog" max-width="900" scrollable>
      <VCard>
        <VCardTitle class="d-flex flex-wrap align-center gap-2">
          <span>漫画元数据匹配</span>
          <VSpacer />
          <VTabs v-model="scrapeSource" color="primary" density="compact" show-arrows>
            <VTab v-for="(name, key) in sourceLabels" :key="key" :value="key" :disabled="!!applyingKey">
              {{ name }}
            </VTab>
          </VTabs>
        </VCardTitle>
        <VDivider />
        <VCardText>
          <div class="d-flex flex-wrap gap-2 mb-2 align-center">
            <VTextField
              v-model="scrapeQuery"
              label="搜索关键词（支持中日英标题）"
              variant="outlined"
              density="compact"
              hide-details
              clearable
              class="flex-grow-1"
              style="min-width: 240px"
              @keyup.enter="runScrapeSearch"
            />
            <VBtn color="primary" :loading="scrapeLoading" @click="runScrapeSearch">检索</VBtn>
          </div>
          <div class="d-flex flex-wrap gap-2 mb-3 align-center">
            <VTextField
              v-model="subjectIdInput"
              :label="`或输入 ${sourceLabels[idSource]} 条目 ID 精确匹配`"
              :placeholder="idSource === 'mangadex' ? '漫画 UUID' : '数字条目 ID'"
              variant="outlined"
              density="compact"
              hide-details
              clearable
              style="max-width: 320px"
              @keyup.enter="applyBySubjectId"
            />
            <VBtn
              variant="tonal"
              color="secondary"
              prepend-icon="mdi-link-variant"
              :loading="subjectLookupLoading"
              @click="applyBySubjectId"
            >
              按 ID 匹配
            </VBtn>
          </div>
          <VAlert
            v-for="(msg, src) in scrapeErrors"
            :key="src"
            type="warning"
            variant="tonal"
            density="compact"
            class="mb-2"
          >
            {{ sourceLabels[src] || src }}：{{ msg }}
          </VAlert>
          <VList lines="three">
            <VListItem v-for="cand in candidates" :key="candidateKey(cand)" class="border rounded mb-2">
              <template #prepend>
                <div class="mp-cover-frame candidate-cover mr-3">
                  <VImg v-if="cand.cover_url" :src="cand.cover_url" cover height="100%" />
                  <VIcon v-else icon="mdi-book-open-variant" />
                </div>
              </template>
              <VListItemTitle class="font-weight-bold d-flex flex-wrap align-center gap-1">
                <VChip size="x-small" variant="tonal">{{ sourceLabels[cand.source] }}</VChip>
                <VChip
                  v-if="cand.confidence != null"
                  size="x-small"
                  :color="cand.needs_review ? 'warning' : undefined"
                  variant="tonal"
                >
                  匹配 {{ Math.round(cand.confidence * 100) }}%{{ cand.needs_review ? ' · 请核对' : '' }}
                </VChip>
                <span class="mr-1">{{ cand.title }}</span>
              </VListItemTitle>
              <VListItemSubtitle>
                <div class="text-caption text-medium-emphasis d-flex flex-wrap gap-x-2">
                  <span v-if="cand.year">{{ cand.year }}</span>
                  <span v-if="cand.status !== 'unknown'">{{
                    (MANGA_STATUS_LABELS[cand.status] || MANGA_STATUS_LABELS.unknown).label
                  }}</span>
                  <span v-if="cand.volumes">全 {{ cand.volumes }} 卷</span>
                  <span v-if="cand.chapters">{{ cand.chapters }} 话</span>
                  <span v-if="cand.rating">★ {{ cand.rating }}<span v-if="cand.rating_rank"> · #{{ cand.rating_rank }}</span></span>
                  <span v-if="cand.cache_status" :class="cand.cache_status === 'stale' ? 'text-warning' : ''">{{
                    cand.cache_status === 'stale' ? '离线旧缓存' : '本地缓存'
                  }}</span>
                </div>
                <div v-if="cand.title_zh || cand.title_ja" class="text-body-2">
                  <span v-if="cand.title_zh">{{ cand.title_zh }}</span>
                  <span v-if="cand.title_ja" class="ml-2 text-medium-emphasis">{{ cand.title_ja }}</span>
                </div>
                <div v-if="cand.authors.length">作者：{{ cand.authors.join(' / ') }}</div>
                <div v-if="cand.publisher">出版：{{ cand.publisher }}</div>
                <div v-if="cand.aliases.length" class="text-truncate">
                  别名：{{ cand.aliases.slice(0, 5).join(' / ') }}
                </div>
                <div v-if="cand.summary" class="text-truncate">{{ cand.summary }}</div>
                <div v-if="cand.tags.length" class="mt-1 text-caption text-medium-emphasis">
                  {{ cand.tags.slice(0, 8).join(' · ') }}
                </div>
              </VListItemSubtitle>
              <template #append>
                <div class="d-flex flex-column align-end gap-1">
                  <VBtn
                    color="success"
                    size="small"
                    :loading="applyingKey === candidateKey(cand)"
                    :disabled="Boolean(applyingKey)"
                    @click="applyCandidate(cand)"
                  >
                    使用并回写
                  </VBtn>
                  <VBtn
                    v-if="cand.url"
                    size="x-small"
                    variant="text"
                    :href="cand.url"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {{ sourceLabels[cand.source] }} 页面
                  </VBtn>
                </div>
              </template>
            </VListItem>
            <div
              v-if="!candidates.length && !scrapeLoading && !Object.keys(scrapeErrors).length && !applyingKey"
              class="text-center text-medium-emphasis py-6"
            >
              <span class="mp-empty-bubble">暂无匹配候选，可尝试日文原名/别名重试，或直接输入条目 ID 匹配。</span>
            </div>
          </VList>
        </VCardText>
        <VDivider />
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="scrapeDialog = false">关闭</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>

    <!-- ComicInfo.xml 编辑对话框 -->
    <VDialog v-model="ciDialog" max-width="680" scrollable>
      <VCard>
        <VCardTitle>ComicInfo.xml — {{ ciItem?.file_name }}</VCardTitle>
        <VDivider />
        <VCardText>
          <p class="text-caption text-medium-emphasis mb-2">
            兼容 Komga / Kavita / LocalViewer。CBZ/ZIP 会直接写入归档根目录，RAR、7z、PDF、EPUB、MOBI 会写入
            sidecar 文件。
          </p>
          <VAlert v-if="ciError" type="error" variant="tonal" density="compact" class="mb-2">
            {{ ciError }}
          </VAlert>
          <VTextarea v-model="ciJsonText" rows="16" variant="outlined" style="font-family: monospace" />
        </VCardText>
        <VDivider />
        <VCardActions>
          <VSpacer />
          <VBtn variant="text" @click="ciDialog = false">取消</VBtn>
          <VBtn color="primary" @click="saveComicInfo">写入 ComicInfo.xml</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </div>
</template>

<style scoped>
.detail-hero {
  position: relative;
  overflow: hidden;
  border: var(--mp-frame-border, 2.5px solid #111) !important;
}
.detail-hero__backdrop {
  position: absolute;
  inset: 0;
  background-position: center;
  background-size: cover;
  filter: grayscale(1) contrast(0.7);
  opacity: 0.1;
  pointer-events: none;
}
.detail-hero::before {
  content: '';
  position: absolute;
  inset: 0;
  background: var(--mp-tone);
  mask-image: linear-gradient(to right, black, transparent 65%);
  pointer-events: none;
}
.series-jacket,
.candidate-cover {
  display: flex;
  align-items: center;
  justify-content: center;
}
.series-jacket {
  box-shadow: 4px 4px 0 var(--mp-ink);
}
.candidate-cover {
  width: 48px;
}
.series-head,
.series-body {
  min-inline-size: 0;
  overflow-wrap: anywhere;
}
.series-head {
  grid-area: head;
}
.series-body {
  grid-area: body;
}
.series-cover {
  grid-area: cover;
}
.series-radar {
  grid-area: radar;
}
.series-aliases > summary {
  cursor: pointer;
}
.series-aliases:not([open]) > summary {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.reading-position {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  border-inline-start: 3px solid currentColor;
  padding-inline-start: 10px;
  font-size: var(--mp-text-body);
}
.reading-action,
.metadata-link {
  max-inline-size: 100%;
}
:is(.reading-action, .metadata-link) :deep(.v-btn__content) {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
}
.chapter-jump {
  display: flex;
  min-width: 0;
}
.chapter-jump input {
  width: 10rem;
  min-width: 0;
  padding-inline: 8px;
  background: var(--mp-paper);
  border: 1px solid currentColor;
  font-size: var(--mp-text-body);
}
.chapter-mark {
  padding-inline: 5px;
  background: var(--mp-ink);
  color: var(--mp-paper);
}
.chapter-latest {
  box-shadow: inset 4px 0 var(--mp-ink);
}
.chapter-row:focus {
  outline: 2px solid var(--mp-ink);
  outline-offset: -2px;
  background: var(--mp-tone);
}
.series-title {
  font-size: clamp(var(--mp-text-page-title), 2vw, var(--mp-text-hero));
  font-weight: 900;
  line-height: 1.25;
}
.series-summary {
  border-block-start: var(--mp-thin-border);
  padding-block-start: 0.75rem;
  font-size: var(--mp-text-body);
  line-height: 1.75;
}
.detail-hero__content {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template:
    'cover head radar' auto
    'cover body radar' 1fr / minmax(0, 2fr) minmax(0, 7fr) minmax(0, 3fr);
  gap: 0.75rem 1.5rem;
}
.chapter-heading {
  border-block-end: var(--mp-frame-border);
  background: var(--mp-tone);
  font-size: var(--mp-text-heading);
}
.chapter-number {
  margin-inline-end: 0.5rem;
  padding-inline-end: 0.5rem;
  border-inline-end: var(--mp-frame-border);
  font-variant-numeric: tabular-nums;
}
.chapter-readable {
  cursor: pointer;
}
.detail-skel-block {
  background: var(--mp-tone-soft);
}
.detail-skel-line {
  block-size: 0.9rem;
  border-radius: 3px;
  background: var(--mp-tone-soft);
}
.detail-skel-line--title {
  block-size: 2rem;
  inline-size: 55%;
}
.detail-skel-line--meta {
  inline-size: 75%;
}
.detail-skel-line--btn {
  block-size: 2.25rem;
  inline-size: 11rem;
}
.chapter-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
}
.chapter-row + .chapter-row {
  border-block-start: 1px dashed var(--mp-ink-soft);
}
.chapter-row:is(:hover, :focus-within),
.chapter-selected {
  background: var(--mp-tone-soft);
}
.chapter-selected {
  box-shadow: inset 4px 0 var(--mp-ink);
}
.chapter-issue {
  background-image: var(--mp-hatch-soft);
}
.chapter-issue :is(.text-error, .text-warning) {
  border: 1px solid currentColor;
  padding-inline: 0.3rem;
  font-weight: 700;
}
.chapter-name {
  flex: 1;
  min-width: 0;
}
@media (max-width: 59.99rem) {
  .detail-hero__content {
    grid-template:
      'cover head' auto
      'cover body' 1fr
      'radar radar' auto / minmax(0, 1fr) minmax(0, 2fr);
  }
}
@media (max-width: 37.49rem) {
  .detail-hero__content {
    grid-template:
      'cover head' auto
      'body body' auto
      'radar radar' auto / min(7rem, 34%) minmax(0, 1fr);
    column-gap: 0.75rem;
  }
  .series-actions > :deep(.v-btn) {
    flex: 1 1 auto;
    padding-inline: 0.5rem;
  }
  .series-actions > .series-primary {
    flex-basis: 100%;
  }
  .detail-skel-line--btn {
    inline-size: 100%;
  }
  .chapter-row {
    padding-inline: 0.5rem;
    gap: 0.25rem;
  }
}
</style>
