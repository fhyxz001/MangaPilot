<script setup lang="ts">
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

const activeTab = ref<'shelf' | 'corrupt' | 'duplicates'>('shelf')
const loading = ref(false)
const stats = ref<MangaStats | null>(null)
const seriesList = ref<MangaSeries[]>([])
const totalSeries = ref(0)
const page = ref(1)
const pageSize = 24

const searchQuery = ref('')
const statusFilter = ref('all')
const sortBy = ref('updated_at')

const corruptItems = ref<MangaItem[]>([])
const duplicateGroups = ref<DuplicateGroup[]>([])

const settingsDialog = ref(false)
const settingsForm = ref<MangaSettings | null>(null)
const libraryDirsText = ref('')
const targetTagsText = ref('')
const scrapingAll = ref(false)

let pollTimer: ReturnType<typeof setInterval> | null = null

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

async function loadStats() {
  try {
    stats.value = await mangaApi.getStats()
    if (isBusy.value && !pollTimer) {
      startPolling()
    } else if (!isBusy.value && pollTimer) {
      stopPolling()
      await loadActiveTab()
    }
  } catch {
    // 忽略静默轮询异常
  }
}

async function loadSeries() {
  loading.value = true
  try {
    const res = await mangaApi.listSeries({
      q: searchQuery.value || undefined,
      status: statusFilter.value,
      sort: sortBy.value,
      page: page.value,
      count: pageSize,
    })
    seriesList.value = res.items
    totalSeries.value = res.total
  } finally {
    loading.value = false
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
  else await loadDuplicates()
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(loadStats, 2000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function triggerScan(force = false) {
  await mangaApi.triggerScan({ force })
  await loadStats()
  startPolling()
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
    await mangaApi.scrapeAll(20)
    await loadStats()
    if (isScraping.value) startPolling()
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

function openSeries(id: number) {
  router.push({ path: '/manga/detail', query: { id: String(id) } })
}

async function convertSingleToCbz(itemId: number) {
  await mangaApi.convertItemToCbz(itemId)
  await loadActiveTab()
  await loadStats()
}

watch(activeTab, () => {
  loadActiveTab()
})

watch([statusFilter, sortBy], () => {
  page.value = 1
  loadSeries()
})

watch(page, () => {
  loadSeries()
})

onMounted(async () => {
  await loadStats()
  await loadSeries()
})

onBeforeUnmount(() => {
  stopPolling()
})
</script>

<template>
  <div class="manga-shelf-page pa-2 pa-md-4">
    <!-- 统计卡片 -->
    <VRow class="mb-3" dense>
      <VCol cols="6" sm="4" md="2">
        <VCard variant="tonal" color="primary" class="pa-3">
          <div class="text-caption text-medium-emphasis">系列总数</div>
          <div class="text-h5 font-weight-bold">{{ stats?.series_count ?? 0 }}</div>
        </VCard>
      </VCol>
      <VCol cols="6" sm="4" md="2">
        <VCard variant="tonal" color="info" class="pa-3">
          <div class="text-caption text-medium-emphasis">卷 / 话总数</div>
          <div class="text-h5 font-weight-bold">{{ stats?.item_count ?? 0 }}</div>
        </VCard>
      </VCol>
      <VCol cols="6" sm="4" md="2">
        <VCard variant="tonal" color="success" class="pa-3">
          <div class="text-caption text-medium-emphasis">ComicInfo</div>
          <div class="text-h5 font-weight-bold">{{ stats?.comicinfo_count ?? 0 }}</div>
        </VCard>
      </VCol>
      <VCol cols="6" sm="4" md="2">
        <VCard variant="tonal" color="error" class="pa-3">
          <div class="text-caption text-medium-emphasis">坏包</div>
          <div class="text-h5 font-weight-bold">{{ stats?.corrupt_count ?? 0 }}</div>
        </VCard>
      </VCol>
      <VCol cols="6" sm="4" md="2">
        <VCard variant="tonal" color="warning" class="pa-3">
          <div class="text-caption text-medium-emphasis">重复条目</div>
          <div class="text-h5 font-weight-bold">{{ stats?.duplicate_count ?? 0 }}</div>
        </VCard>
      </VCol>
      <VCol cols="6" sm="4" md="2">
        <VCard variant="tonal" color="secondary" class="pa-3">
          <div class="text-caption text-medium-emphasis">总容量</div>
          <div class="text-h6 font-weight-bold">{{ formatBytes(stats?.total_size ?? 0) }}</div>
        </VCard>
      </VCol>
    </VRow>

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
            {{ (stats?.scan?.scanned ?? 0) + (stats?.scan?.skipped ?? 0) }} / {{ stats?.scan?.total_discovered ?? 0 }}
            （新增 {{ stats?.scan?.added ?? 0 }} / 跳过 {{ stats?.scan?.skipped ?? 0 }} / 坏包 {{ stats?.scan?.corrupt ?? 0 }}）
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
          <span>正在从 Bangumi 刮削：{{ stats?.scrape?.current_title || '准备中...' }}</span>
          <span>
            {{ stats?.scrape?.processed ?? 0 }} / {{ stats?.scrape?.total ?? 0 }}
            （匹配 {{ stats?.scrape?.matched ?? 0 }} / 未命中 {{ stats?.scrape?.missed ?? 0 }}）
          </span>
        </div>
        <VProgressLinear :model-value="scrapeProgressPercent" color="secondary" rounded height="6" />
      </div>
      <div v-else>最近刮削错误：{{ stats?.scrape?.error }}</div>
    </VAlert>

    <!-- 操作栏 -->
    <VCard class="mb-4 pa-3">
      <div class="d-flex flex-wrap align-center gap-2">
        <VTextField
          v-model="searchQuery"
          placeholder="搜索系列 / 中日英别名 / 作者 / 标签"
          prepend-inner-icon="mdi-magnify"
          density="compact"
          hide-details
          clearable
          style="min-width: 240px; max-width: 340px"
          @keyup.enter="page = 1; loadSeries()"
          @click:clear="searchQuery = ''; page = 1; loadSeries()"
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
          style="max-width: 140px"
        />
        <VSelect
          v-model="sortBy"
          :items="[
            { title: '最近更新', value: 'updated_at' },
            { title: '标题 A-Z', value: 'title' },
            { title: '年份', value: 'year' },
            { title: '评分', value: 'rating' },
          ]"
          density="compact"
          hide-details
          style="max-width: 130px"
        />
        <VSpacer />
        <VBtn color="primary" prepend-icon="mdi-refresh" :loading="isScanning" @click="triggerScan(false)">
          增量扫描
        </VBtn>
        <VBtn variant="tonal" color="primary" prepend-icon="mdi-radar" :disabled="isScanning" @click="triggerScan(true)">
          全量扫描
        </VBtn>
        <VBtn
          variant="tonal"
          color="secondary"
          prepend-icon="mdi-auto-fix"
          :loading="scrapingAll || isScraping"
          :disabled="isScraping"
          @click="scrapeAllUnmatched"
        >
          刮削未匹配（Bangumi）
        </VBtn>
        <VBtn variant="tonal" color="info" prepend-icon="mdi-inbox-arrow-down" to="/manga/ingest">
          下载入库
        </VBtn>
        <VBtn variant="outlined" icon="mdi-cog-outline" title="漫画设置" @click="openSettings" />
      </div>

      <div class="d-flex align-center justify-space-between mt-3">
        <VTabs v-model="activeTab" density="compact" color="primary">
          <VTab value="shelf">书架（{{ totalSeries }}）</VTab>
          <VTab value="corrupt">坏包（{{ stats?.corrupt_count ?? 0 }}）</VTab>
          <VTab value="duplicates">重复（{{ stats?.duplicate_count ?? 0 }}）</VTab>
        </VTabs>
        <VBtn
          v-if="(stats?.missing_count ?? 0) > 0"
          size="small"
          variant="text"
          color="warning"
          prepend-icon="mdi-broom"
          @click="purgeMissing"
        >
          清理缺失记录（{{ stats?.missing_count }}）
        </VBtn>
      </div>
    </VCard>

    <!-- 书架网格 -->
    <div v-if="activeTab === 'shelf'">
      <VProgressLinear v-if="loading" indeterminate color="primary" class="mb-3" />
      <VRow v-if="seriesList.length > 0" dense>
        <VCol v-for="series in seriesList" :key="series.id" cols="6" sm="4" md="3" lg="2">
          <VCard class="h-100 cursor-pointer manga-card" hover @click="openSeries(series.id)">
            <div class="manga-cover-wrap">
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
                <span>{{ series.item_count }} 卷/话</span>
                <span v-if="series.rating" class="text-amber-darken-2">★ {{ series.rating }}</span>
              </div>
            </VCardText>
          </VCard>
        </VCol>
      </VRow>
      <VAlert v-else-if="!loading" type="info" variant="tonal">
        书架暂无漫画。点击右上角齿轮配置 NAS 的 Manga 目录后，点「增量扫描」开始索引。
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
            <td><VChip size="x-small">{{ item.file_format }}</VChip></td>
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
              <td><VChip size="x-small">{{ item.file_format }}</VChip></td>
              <td>{{ item.page_count }} 页</td>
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
            placeholder="/manga"
            rows="3"
            variant="outlined"
            class="mb-3"
          />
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
              <VSwitch v-model="settingsForm.extract_covers" label="自动抽封面" color="primary" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.verify_zip_crc" label="完整 CRC 校验" color="warning" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.auto_sync_comicinfo" label="自动回写 ComicInfo" color="success" density="compact" />
            </VCol>
          </VRow>

          <VDivider class="my-3" />
          <div class="text-subtitle-2 mb-2">qBittorrent 下载整理入库</div>
          <VRow dense>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.auto_ingest_enabled" label="启用自动入库" color="primary" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.ingest_convert_cbz" label="自动转 CBZ" color="primary" density="compact" />
            </VCol>
            <VCol cols="6" sm="4">
              <VSwitch v-model="settingsForm.ingest_write_comicinfo" label="入库写 ComicInfo" color="success" density="compact" />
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
                placeholder="/downloads"
                variant="outlined"
                density="compact"
              />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField
                v-model="settingsForm.local_path_prefix"
                label="本机/容器实际路径前缀"
                placeholder="/downloads"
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
.manga-cover-wrap {
  position: relative;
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
