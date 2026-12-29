<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import {
  MANGA_STATUS_LABELS,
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

// 元数据编辑
const editDialog = ref(false)
const editForm = ref<Record<string, any>>({})

// 在线刮削与手动纠错
const scrapeDialog = ref(false)
const scrapeQuery = ref('')
const scrapeSources = ref(['bangumi', 'mangadex', 'anilist'])
const scrapeLoading = ref(false)
const candidates = ref<MetadataCandidate[]>([])
const scrapeErrors = ref<Record<string, string>>({})

// ComicInfo.xml 编辑
const ciDialog = ref(false)
const ciItem = ref<MangaItem | null>(null)
const ciJsonText = ref('')
const ciError = ref('')

async function loadDetail() {
  if (!seriesId.value) return
  loading.value = true
  try {
    const res = await mangaApi.getSeriesDetail(seriesId.value)
    series.value = res.series
    items.value = res.items
  } finally {
    loading.value = false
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

function splitCsv(text: string): string[] {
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
  scrapeDialog.value = true
  runScrapeSearch()
}

async function runScrapeSearch() {
  if (!scrapeQuery.value.trim() || scrapeLoading.value) return
  scrapeLoading.value = true
  try {
    const res = await mangaApi.searchMetadata(scrapeQuery.value.trim(), scrapeSources.value.join(','))
    candidates.value = res.candidates
    scrapeErrors.value = res.errors || {}
  } finally {
    scrapeLoading.value = false
  }
}

async function applyCandidate(cand: MetadataCandidate) {
  if (!series.value) return
  await mangaApi.matchSeriesMetadata(series.value.id, cand, true, true)
  scrapeDialog.value = false
  await loadDetail()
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
  let parsed: Record<string, any>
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
    <VBtn variant="text" prepend-icon="mdi-arrow-left" class="mb-3" @click="router.push('/manga')">
      返回书架
    </VBtn>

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
            <VBtn color="primary" prepend-icon="mdi-magnify-scan" @click="openScrape">刮削 / 手动纠错匹配</VBtn>
            <VBtn variant="tonal" color="primary" prepend-icon="mdi-pencil" @click="openEdit">编辑元数据</VBtn>
            <VBtn variant="tonal" color="success" prepend-icon="mdi-file-xml-box" @click="syncAllComicInfo">
              回写全部 ComicInfo.xml
            </VBtn>
          </div>
        </VCol>
      </VRow>
    </VCard>

    <!-- 卷/话列表 -->
    <VCard v-if="series">
      <VCardTitle class="text-subtitle-1">卷 / 话清单（{{ items.length }}）</VCardTitle>
      <VTable density="comfortable">
        <thead>
          <tr>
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
            <td>
              <div class="font-weight-medium">{{ item.number_label || item.title }}</div>
              <div class="text-caption text-medium-emphasis">{{ item.title }}</div>
            </td>
            <td class="text-caption">{{ item.file_name }}</td>
            <td><VChip size="x-small">{{ item.file_format }}</VChip></td>
            <td>{{ item.page_count }}</td>
            <td>{{ formatBytes(item.file_size) }}</td>
            <td>
              <VIcon :icon="item.has_comicinfo ? 'mdi-check-circle' : 'mdi-minus-circle-outline'" :color="item.has_comicinfo ? 'success' : 'grey'" size="18" />
            </td>
            <td>
              <VChip v-if="item.missing" size="x-small" color="grey">已缺失</VChip>
              <VChip v-else-if="item.is_corrupt" size="x-small" color="error" :title="item.corrupt_reason || ''">坏包</VChip>
              <VChip v-else-if="item.is_duplicate" size="x-small" color="warning">重复</VChip>
              <VChip v-else size="x-small" color="success">正常</VChip>
            </td>
            <td class="text-right">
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
              <VTextarea v-model="editForm.aliasesText" label="别名（每行或逗号分隔）" rows="2" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.authorsText" label="作者（逗号分隔）" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.circlesText" label="社团（逗号分隔）" variant="outlined" density="compact" />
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
              <VTextField v-model="editForm.rating" type="number" step="0.1" label="评分" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.publisher" label="出版社 / 连载杂志" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12" sm="6">
              <VTextField v-model="editForm.language" label="语言 ISO (zh/ja/en)" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="12">
              <VTextarea v-model="editForm.summary" label="简介" rows="3" variant="outlined" density="compact" />
            </VCol>
            <VCol cols="6">
              <VSwitch v-model="editForm.metadata_locked" label="锁定（自动刮削不覆盖）" color="primary" density="compact" />
            </VCol>
            <VCol cols="6">
              <VSwitch v-model="editForm.sync_comicinfo" label="保存时回写 ComicInfo.xml" color="success" density="compact" />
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
    <VDialog v-model="scrapeDialog" max-width="820" scrollable>
      <VCard>
        <VCardTitle>刮削与手动纠错匹配</VCardTitle>
        <VDivider />
        <VCardText>
          <div class="d-flex flex-wrap gap-2 mb-3 align-center">
            <VTextField
              v-model="scrapeQuery"
              label="搜索关键词（支持中日英标题）"
              variant="outlined"
              density="compact"
              hide-details
              class="flex-grow-1"
              @keyup.enter="runScrapeSearch"
            />
            <VBtn color="primary" :loading="scrapeLoading" @click="runScrapeSearch">检索</VBtn>
          </div>
          <VAlert v-for="(msg, src) in scrapeErrors" :key="src" type="warning" variant="tonal" density="compact" class="mb-2">
            {{ src }} 查询失败：{{ msg }}
          </VAlert>
          <VList lines="three">
            <VListItem v-for="cand in candidates" :key="`${cand.source}-${cand.id}`" class="border rounded mb-2">
              <template #prepend>
                <VAvatar rounded size="56" class="mr-3">
                  <VImg v-if="cand.cover_url" :src="cand.cover_url" cover />
                  <VIcon v-else icon="mdi-book-open-variant" />
                </VAvatar>
              </template>
              <VListItemTitle class="font-weight-bold">
                {{ cand.title }}
                <VChip size="x-small" class="ml-1" color="primary" variant="tonal">{{ cand.source }}</VChip>
                <VChip v-if="cand.year" size="x-small" class="ml-1">{{ cand.year }}</VChip>
                <VChip v-if="cand.status !== 'unknown'" size="x-small" class="ml-1">
                  {{ (MANGA_STATUS_LABELS[cand.status] || MANGA_STATUS_LABELS.unknown).label }}
                </VChip>
              </VListItemTitle>
              <VListItemSubtitle>
                <div v-if="cand.authors.length">作者：{{ cand.authors.join(' / ') }}</div>
                <div v-if="cand.aliases.length" class="text-truncate">别名：{{ cand.aliases.slice(0, 5).join(' / ') }}</div>
                <div v-if="cand.summary" class="text-truncate">{{ cand.summary }}</div>
              </VListItemSubtitle>
              <template #append>
                <VBtn color="success" size="small" @click="applyCandidate(cand)">使用并回写</VBtn>
              </template>
            </VListItem>
            <div v-if="!candidates.length && !scrapeLoading" class="text-center text-medium-emphasis py-6">
              暂无候选结果，可更换日文原名/英文名重试。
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
