<script setup lang="ts">
import MangaFollow from '@/components/manga/MangaFollow.vue'
import FavoriteButton from '@/components/manga/FavoriteButton.vue'
import VersionHub from '@/components/manga/VersionHub.vue'
import BatchRename from '@/components/manga/BatchRename.vue'
import SeriesBinding from '@/components/manga/SeriesBinding.vue'
import { mangaU115Api } from '@/api/mangaU115'
import { useRoute, useRouter } from 'vue-router'
import {
  MANGA_STATUS_LABELS,
  availabilityLabels,
  type SeriesChange,
  formatBytes,
  mangaApi,
  type MangaItem,
  type MangaSeries,
  type MetadataCandidate,
} from '@/api/manga'

const route = useRoute()
const router = useRouter()

const seriesId = computed(() => Number(route.query.id || 0))
const loading = ref(false)
const series = ref<MangaSeries | null>(null)
const items = ref<MangaItem[]>([])

const selected = ref<number[]>([])
const changes = ref<SeriesChange[]>([])
const historyDialog = ref(false)
const gaps = ref<{ volumes: string[]; chapters: string[] }>({ volumes: [], chapters: [] })
let detailSeq = 0

const canArchive = computed(() =>
  items.value.some(item => !item.missing && !item.is_corrupt && item.availability === 'available'),
)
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
}
const sourceUrls: Record<string, string> = {
  bangumi: 'https://bgm.tv/subject/',
  anilist: 'https://anilist.co/manga/',
  mangadex: 'https://mangadex.org/title/',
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

async function loadDetail() {
  if (!seriesId.value) return
  const request = ++detailSeq
  loading.value = true
  try {
    const res = await mangaApi.getSeriesDetail(seriesId.value)
    if (request !== detailSeq) return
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
</script>

<template>
  <div class="pa-2 pa-md-4">
    <VBtn variant="text" prepend-icon="mdi-arrow-left" class="mb-3" @click="router.push('/manga')"> 返回书架 </VBtn>

    <VProgressLinear v-if="loading" indeterminate color="primary" class="mb-3" />

    <VCard v-if="series" class="mb-4 pa-4">
      <VRow>
        <VCol cols="12" sm="4" md="2">
          <VImg v-if="series.cover_url" :src="series.cover_url" cover aspect-ratio="0.7" class="rounded" />
          <div v-else class="d-flex align-center justify-center rounded bg-surface-variant" style="aspect-ratio: 0.7">
            <VIcon icon="mdi-book-open-page-variant-outline" size="48" color="grey" />
          </div>
        </VCol>
        <VCol cols="12" sm="8" md="10">
          <div class="d-flex flex-wrap align-center gap-2 mb-2">
            <h2 class="text-h5 font-weight-bold">{{ series.title_zh || series.title }}</h2>
            <VChip :color="(MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).color" size="small">
              {{ (MANGA_STATUS_LABELS[series.status] || MANGA_STATUS_LABELS.unknown).label }}
            </VChip>
            <VChip v-if="series.metadata_locked" size="small" color="info" prepend-icon="mdi-lock">已锁定</VChip>
            <VChip v-if="series.metadata_source" size="small" variant="tonal">
              {{ series.metadata_source }}
            </VChip>
            <VBtn
              v-if="series.metadata_source && sourceUrls[series.metadata_source] && series.metadata_id"
              size="x-small"
              variant="text"
              color="primary"
              prepend-icon="mdi-open-in-new"
              :href="sourceUrls[series.metadata_source] + encodeURIComponent(series.metadata_id)"
              target="_blank"
              rel="noopener noreferrer"
            >
              #{{ series.metadata_id }}
            </VBtn>
            <VChip v-if="series.rating" size="small" color="amber-darken-2" variant="tonal">
              ★ {{ series.rating }}
            </VChip>
          </div>

          <div class="text-body-2 text-medium-emphasis mb-2">
            <span v-if="series.title_ja" class="mr-3">日：{{ series.title_ja }}</span>
            <span v-if="series.title_en" class="mr-3">英：{{ series.title_en }}</span>
            <span v-if="series.year" class="mr-3">年份：{{ series.year }}</span>
            <span v-if="series.publisher">出版：{{ series.publisher }}</span>
          </div>

          <div v-if="series.aliases.length" class="text-caption text-medium-emphasis mb-2">
            别名：{{ series.aliases.join(' / ') }}
          </div>

          <div class="d-flex flex-wrap gap-1 mb-2">
            <VChip v-for="a in series.authors" :key="`a-${a}`" size="x-small" color="primary" variant="tonal">
              作者：{{ a }}
            </VChip>
            <VChip v-for="c in series.circles" :key="`c-${c}`" size="x-small" color="secondary" variant="tonal">
              社团：{{ c }}
            </VChip>
            <VChip v-for="t in series.tags" :key="`t-${t}`" size="x-small" variant="outlined">
              {{ t }}
            </VChip>
          </div>

          <p class="text-body-2 mb-3">{{ series.summary || '暂无简介，可点击「刮削匹配」自动获取或手动编辑。' }}</p>

          <div class="d-flex flex-wrap gap-2">
            <VBtn color="primary" prepend-icon="mdi-magnify-scan" @click="openScrape">多源刮削 / 手动纠错</VBtn>
            <FavoriteButton :key="`favorite-${series.id}`" :series-id="series.id" />
            <MangaFollow :key="series.id" :series-id="series.id" />
            <VBtn
              v-if="canArchive"
              variant="tonal"
              color="info"
              prepend-icon="mdi-cloud-upload-outline"
              @click="openArchiveDialog"
            >
              归档到 115
            </VBtn>
            <VersionHub :key="`version-${series.id}`" :series-id="series.id" @changed="loadDetail" />
            <VBtn
              variant="tonal"
              prepend-icon="mdi-image-edit-outline"
              :to="{ path: '/manga/manage', query: { tab: 'collection', ids: series.id } }"
              >封面与备份</VBtn
            >
            <VBtn
              variant="tonal"
              prepend-icon="mdi-image-search-outline"
              :to="{ path: '/manga/manage', query: { tab: 'quality', ids: series.id } }"
              >质量检测</VBtn
            >
            <VBtn
              variant="tonal"
              prepend-icon="mdi-auto-fix"
              :to="{ path: '/manga/manage', query: { tab: 'identify', ids: series.id } }"
              >辅助识别</VBtn
            >
            <BatchRename :series-ids="[series.id]" @changed="loadDetail" />
            <VBtn variant="tonal" prepend-icon="mdi-history" @click="showHistory">修改历史</VBtn>
            <SeriesBinding :source-id="seriesId" @saved="afterBinding" />
            <VBtn variant="tonal" color="primary" prepend-icon="mdi-pencil" @click="openEdit">编辑元数据</VBtn>
            <VBtn variant="tonal" color="success" prepend-icon="mdi-file-xml-box" @click="syncAllComicInfo">
              回写全部 ComicInfo.xml
            </VBtn>
          </div>
        </VCol>
      </VRow>
    </VCard>

    <VAlert v-if="series?.scrape_error" type="info" variant="tonal" class="mb-3"
      >{{ series.scrape_error }}
      <span v-if="series.next_retry_at">
        · 下次可重试：{{ new Date(series.next_retry_at * 1000).toLocaleString() }}</span
      >
    </VAlert>
    <VAlert v-if="gaps.volumes.length || gaps.chapters.length" type="warning" variant="tonal" class="mb-3">
      <strong>编号缺口</strong>（按已收录的最大整数编号检查）
      <div v-if="gaps.volumes.length">缺卷：{{ gaps.volumes.join('、') }}</div>
      <div v-if="gaps.chapters.length">缺话：{{ gaps.chapters.join('、') }}</div>
    </VAlert>
    <VDialog v-model="historyDialog" max-width="660" scrollable>
      <VCard>
        <VCardTitle>修改历史</VCardTitle>
        <VCardText>
          <p class="text-medium-emphasis text-caption mb-3">还原后将锁定系列元数据，不会覆盖漫画文件。</p>
          <div v-if="!changes.length">暂无修改记录</div>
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
          <VAlert type="info" variant="tonal" density="compact" class="mb-3">
            将本系列可用本地文件上传到指定 115 目录，核验大小后删除本地文件以释放 NAS 空间。归档后可在「115
            云书架」取回。
          </VAlert>
          <VTextField
            v-model="archiveTarget"
            label="115 归档目录（网盘路径）"
            placeholder="/漫画归档"
            variant="outlined"
            density="compact"
            persistent-hint
            hint="实际会创建「目标目录 / 系列名」并保留原文件名。"
          />
          <VAlert v-if="archiveMessage" type="success" variant="tonal" density="compact" class="mt-3">
            {{ archiveMessage }}
          </VAlert>
          <VAlert v-if="archiveProgress" type="info" variant="tonal" density="compact" class="mt-2">
            {{ archiveProgress }}
          </VAlert>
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
    <!-- 卷/话列表 -->
    <VCard v-if="series">
      <div class="d-flex flex-wrap align-center justify-space-between pa-3 gap-2">
        <strong>卷 / 话清单（{{ items.length }}）</strong>
        <SeriesBinding :item-ids="selected" @saved="afterBinding" />
      </div>
      <VTable density="comfortable">
        <thead>
          <tr>
            <th>选择</th>
            <th>编号 / 标题</th>
            <th>文件名</th>
            <th>格式</th>
            <th>页数</th>
            <th>大小</th>
            <th>ComicInfo</th>
            <th>状态</th>
            <th class="text-right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id">
            <td><VCheckboxBtn v-model="selected" :aria-label="item.file_name" :value="item.id" /></td>
            <td>
              <div class="font-weight-medium">{{ item.number_label || item.title }}</div>
              <div class="text-caption text-medium-emphasis">{{ item.title }}</div>
            </td>
            <td class="text-caption">{{ item.file_name }}</td>
            <td>
              <VChip size="x-small">{{ item.file_format }}</VChip>
            </td>
            <td>{{ item.page_count }}</td>
            <td>{{ formatBytes(item.file_size) }}</td>
            <td>
              <VIcon
                :icon="item.has_comicinfo ? 'mdi-check-circle' : 'mdi-minus-circle-outline'"
                :color="item.has_comicinfo ? 'success' : 'grey'"
                size="18"
              />
            </td>
            <td>
              <VChip v-if="item.availability !== 'available' && !item.is_corrupt" size="x-small" color="warning">{{
                availabilityLabels[item.availability]
              }}</VChip>
              <VChip v-else-if="item.is_corrupt" size="x-small" color="error" :title="item.corrupt_reason || ''"
                >坏包</VChip
              >
              <VChip v-else-if="item.is_duplicate" size="x-small" color="warning">重复</VChip>
              <VChip v-else size="x-small" color="success">正常</VChip>
            </td>
            <td class="text-right">
              <VBtn
                v-if="!item.missing && !item.is_corrupt && item.availability === 'available'"
                size="small"
                color="primary"
                variant="tonal"
                prepend-icon="mdi-book-open-page-variant"
                :to="{ path: '/manga/reader', query: { id: item.id } }"
                >阅读</VBtn
              >
              <VBtn size="x-small" variant="text" color="primary" @click="openComicInfo(item)">ComicInfo</VBtn>
              <VBtn
                v-if="item.file_format !== 'cbz' && !item.missing"
                size="x-small"
                variant="text"
                color="secondary"
                @click="convertToCbz(item)"
              >
                转 CBZ
              </VBtn>
            </td>
          </tr>
        </tbody>
      </VTable>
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
                <VAvatar rounded size="72" class="mr-3">
                  <VImg v-if="cand.cover_url" :src="cand.cover_url" cover />
                  <VIcon v-else icon="mdi-book-open-variant" />
                </VAvatar>
              </template>
              <VListItemTitle class="font-weight-bold">
                <VChip color="primary" size="x-small" class="mr-1">{{ sourceLabels[cand.source] }}</VChip>
                <VChip
                  v-if="cand.cache_status"
                  size="x-small"
                  class="mr-1"
                  :color="cand.cache_status === 'stale' ? 'warning' : 'success'"
                >
                  {{ cand.cache_status === 'stale' ? '离线旧缓存' : '本地缓存' }}
                </VChip>
                {{ cand.title }}
                <VChip v-if="cand.year" size="x-small" class="ml-1">{{ cand.year }}</VChip>
                <VChip v-if="cand.status !== 'unknown'" size="x-small" class="ml-1">
                  {{ (MANGA_STATUS_LABELS[cand.status] || MANGA_STATUS_LABELS.unknown).label }}
                </VChip>
                <VChip v-if="cand.volumes" size="x-small" class="ml-1" variant="tonal">全 {{ cand.volumes }} 卷</VChip>
                <VChip v-if="cand.chapters" size="x-small" class="ml-1" variant="tonal">{{ cand.chapters }} 话</VChip>
                <VChip v-if="cand.rating" size="x-small" class="ml-1" color="amber-darken-2" variant="tonal">
                  ★ {{ cand.rating }}
                  <span v-if="cand.rating_rank"> · #{{ cand.rating_rank }}</span>
                </VChip>
              </VListItemTitle>
              <VListItemSubtitle>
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
                <div v-if="cand.tags.length" class="mt-1">
                  <VChip
                    v-for="tag in cand.tags.slice(0, 8)"
                    :key="tag"
                    size="x-small"
                    variant="outlined"
                    class="mr-1 mb-1"
                  >
                    {{ tag }}
                  </VChip>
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
              暂无匹配候选，可尝试日文原名/别名重试，或直接输入条目 ID 匹配。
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
          <VAlert type="info" variant="tonal" density="compact" class="mb-2">
            兼容 Komga / Kavita / LocalViewer。CBZ/ZIP 会直接写入归档根目录，RAR/PDF 会写入 sidecar 文件。
          </VAlert>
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
