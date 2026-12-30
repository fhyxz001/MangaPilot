<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '@/api'
import { MANGA_STATUS_LABELS, formatBytes, mangaApi, type MetadataCandidate } from '@/api/manga'
import type { SuwayomiManga } from '@/api/mangaSuwayomi'
import SuwayomiDetail from '@/components/manga/SuwayomiDetail.vue'
import { useSuwayomiSearch } from '@/composables/useSuwayomiSearch'

interface TorrentPayload {
  site_name?: string
  title?: string
  description?: string
  enclosure?: string
  page_url?: string
  size?: number
  seeders?: number
  peers?: number
  grabs?: number
  pubdate?: string | null
  date_elapsed?: string | null
  labels?: string[]
  category?: string
}

interface SearchContextPayload {
  meta_info?: {
    title?: string
    org_string?: string
    subtitle?: string
  }
  torrent_info?: TorrentPayload
}

/** 确认时原样回传服务端提示，供取种后复核。 */
interface Preflight {
  label: string
  warning: boolean
  blocked: boolean
}

interface MangaResource {
  check?: Preflight
  checking?: boolean
  submitted?: boolean
  key: string
  title: string
  description: string
  site: string
  enclosure: string
  pageUrl: string
  size: number
  seeders: number
  peers: number
  grabs: number
  pubdate: string
  elapsed: string
  labels: string[]
  format: string
  volumeHint: string
}

const route = useRoute()
const router = useRouter()

const searchQuery = ref(String(route.query.keyword || ''))
const submittedKeyword = ref('')
const { books, loading: onlineLoading, partial, search: searchOnline, clear: clearOnline } = useSuwayomiSearch()
const onlineDetail = ref<InstanceType<typeof SuwayomiDetail>>()
const onlineQueued = ref<number[]>([])
function followChanged(id: number, inLibrary: boolean) {
  for (const book of books.value) if (book.id === id) book.in_library = inLibrary
}
function openOnline(book: SuwayomiManga) {
  onlineDetail.value?.open(book)
}
const hasSearched = ref(false)
const searchLoading = ref(false)
const candidates = ref<MetadataCandidate[]>([])
const searchErrors = ref<Record<string, string>>({})

const selectedCandidate = ref<MetadataCandidate | null>(null)
const detail = ref<MetadataCandidate | null>(null)
const detailLoading = ref(false)
const detailError = ref('')

const resources = ref<MangaResource[]>([])
const resourcesLoading = ref(false)
const resourcesSearched = ref(false)
const resourcesError = ref('')
const resourceKeyword = ref('')
const resourceHint = ref('')
const selectedDownload = ref<MangaResource | null>(null)
const submitting = ref(false)
const downloadError = ref('')

function resourceIdentity({ title, enclosure }: MangaResource) {
  return { title, magnet: /^magnet:/i.test(enclosure) ? enclosure : '' }
}

// 将结果写回所属批次的对象，避免过期响应覆盖新搜索。
async function checkResources(rows: MangaResource[]) {
  rows.forEach(row => {
    row.checking = true
  })
  for (let i = 0; i < rows.length; i += 500) {
    const batch = rows.slice(i, i + 500)
    try {
      const checks = await api.post<Preflight[]>(
        'manga/updates/check',
        {
          resources: batch.map(resourceIdentity),
        },
        { feedback: 'silent' },
      )
      batch.forEach((row, index) => {
        row.check = checks[index]
      })
    } catch {
      batch.forEach(row => {
        row.check = undefined
      })
    } finally {
      batch.forEach(row => {
        row.checking = false
      })
    }
  }
}

function openDownload(row: MangaResource) {
  if (!row.check) return checkResources([row])
  downloadError.value = ''
  selectedDownload.value = row
}

async function confirmDownload() {
  const row = selectedDownload.value
  if (!row?.check || row.check.blocked || row.checking || row.submitted || submitting.value) return
  submitting.value = true
  downloadError.value = ''
  try {
    await api.post(
      'manga/updates/download',
      {
        resource: resourceIdentity(row),
        keyword: resourceKeyword.value,
        site: row.site,
        size: row.size,
        enclosure: row.enclosure,
        confirmed: row.check.label,
      },
      { feedback: 'all' },
    )
    row.submitted = true
    selectedDownload.value = null
  } catch (err) {
    downloadError.value = err instanceof Error ? err.message : '提交未确认，请先核对下载器任务。'
  } finally {
    submitting.value = false
    if (resources.value.includes(row)) void checkResources(resources.value.filter(item => !item.checking))
  }
}

watch(
  selectedCandidate,
  () => {
    resourceToken++
    clearOnline()
    resourcesLoading.value = false
    selectedDownload.value = null
  },
  { flush: 'sync' },
)

let detailToken = 0
let resourceToken = 0
let metadataToken = 0

const statusMeta = (status?: string | null) => MANGA_STATUS_LABELS[status || 'unknown'] || MANGA_STATUS_LABELS.unknown

const displayTitle = computed(() => {
  const item = detail.value || selectedCandidate.value
  return item?.title_zh || item?.title || '漫画详情'
})

const aliasKeywords = computed(() => {
  const item = detail.value || selectedCandidate.value
  if (!item) return []
  const values = [item.title_zh, item.title, item.title_ja, item.title_en, ...(item.aliases || [])]
  const seen = new Set<string>()
  const out: string[] = []
  for (const value of values) {
    const kw = String(value || '').trim()
    if (!kw || kw.length < 2) continue
    const key = kw.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    out.push(kw)
  }
  return out
})

function detectFormat(title: string, description: string) {
  const text = `${title} ${description}`.toLowerCase()
  const match = text.match(/\b(cbz|cbr|zip|rar|7z|pdf|epub)\b/)
  return match ? match[1].toUpperCase() : ''
}

function detectVolumes(title: string, description: string) {
  const text = `${title} ${description}`
  const range = text.match(/(\d{1,3})\s*[-~～—至]\s*(\d{1,3})/i)
  if (range) return `第 ${range[1]}-${range[2]} 卷`
  const single = text.match(/vol\.?\s*(\d{1,3})/i)
  if (single) return `第 ${single[1]} 卷`
  const cn = text.match(/全\s*(\d{1,3})\s*[卷册冊]/)
  if (cn) return `全 ${cn[1]} 卷`
  const vol = text.match(/(\d{1,3})\s*[卷册冊]/)
  if (vol) return `${vol[1]} 卷`
  const chapter = text.match(/(\d{1,4})\s*[话話]/)
  if (chapter) return `${chapter[1]} 话`
  return ''
}

function normalizeContexts(list: SearchContextPayload[]): MangaResource[] {
  const seen = new Set<string>()
  const result: MangaResource[] = []
  for (const ctx of list || []) {
    const torrent = ctx?.torrent_info
    if (!torrent) continue
    const title = String(torrent.title || ctx?.meta_info?.title || '').trim()
    if (!title) continue
    const key = torrent.enclosure || torrent.page_url || title
    if (seen.has(key)) continue
    seen.add(key)
    const description = String(torrent.description || ctx?.meta_info?.subtitle || '').trim()
    result.push({
      key,
      title,
      description,
      site: String(torrent.site_name || '未知站点'),
      enclosure: String(torrent.enclosure || ''),
      pageUrl: String(torrent.page_url || ''),
      size: Number(torrent.size || 0),
      seeders: Number(torrent.seeders || 0),
      peers: Number(torrent.peers || 0),
      grabs: Number(torrent.grabs || 0),
      pubdate: String(torrent.pubdate || ''),
      elapsed: String(torrent.date_elapsed || ''),
      labels: Array.isArray(torrent.labels) ? torrent.labels.filter(Boolean) : [],
      format: detectFormat(title, description),
      volumeHint: detectVolumes(title, description),
    })
  }
  return result
}

async function runSearch(keyword?: string) {
  const kw = String(keyword ?? searchQuery.value ?? '').trim()
  searchQuery.value = kw
  if (!kw) return
  const token = ++metadataToken
  detailToken++
  detailLoading.value = false
  submittedKeyword.value = kw
  searchLoading.value = true
  hasSearched.value = true
  candidates.value = []
  searchErrors.value = {}
  selectedCandidate.value = null
  detail.value = null
  detailError.value = ''
  resources.value = []
  resourcesSearched.value = false
  resourcesError.value = ''
  resourceHint.value = ''
  void searchResources([kw])
  try {
    const res = await mangaApi.searchMetadata(kw, 12, undefined, 'bangumi')
    if (token !== metadataToken) return
    candidates.value = res.candidates || []
    searchErrors.value = res.errors || {}
  } catch (err) {
    if (token === metadataToken) searchErrors.value = { bangumi: err instanceof Error ? err.message : String(err) }
  } finally {
    if (token === metadataToken) searchLoading.value = false
  }
}

async function submitSearch() {
  const kw = (searchQuery.value || '').trim()
  if (!kw) return
  if (!route.query.subject && route.query.keyword === kw) void runSearch(kw)
  else await router.replace({ path: '/resource', query: { keyword: kw } })
}

function backToResults() {
  detail.value = null
  selectedCandidate.value = null
  detailError.value = ''
  resources.value = []
  resourcesSearched.value = false
  resourcesError.value = ''
  const kw = submittedKeyword.value || (searchQuery.value || '').trim()
  router.replace({ path: '/resource', query: kw ? { keyword: kw } : {} })
}

async function openCandidate(candidate: MetadataCandidate) {
  const token = ++detailToken
  selectedCandidate.value = candidate
  detail.value = candidate
  detailLoading.value = true
  detailError.value = ''
  resources.value = []
  resourcesSearched.value = false
  resourcesError.value = ''
  resourceHint.value = ''
  if (route.query.subject !== candidate.id) {
    await router.replace({
      path: '/resource',
      query: { keyword: submittedKeyword.value || undefined, subject: candidate.id },
    })
    if (token !== detailToken) return
  }
  try {
    const res = await mangaApi.getBangumiSubject(candidate.id)
    if (token !== detailToken) return
    if (res?.candidate) detail.value = { ...candidate, ...res.candidate }
  } catch (err) {
    if (token !== detailToken) return
    detailError.value = `Bangumi 详情刷新失败，已显示搜索结果中的信息：${err instanceof Error ? err.message : String(err)}`
  } finally {
    if (token === detailToken) detailLoading.value = false
  }
}

function searchSelected() {
  if (resourcesLoading.value || detailLoading.value) return
  void searchResources(aliasKeywords.value.length ? aliasKeywords.value.slice(0, 4) : [displayTitle.value])
}

async function searchResources(keywords: string[]) {
  const token = ++resourceToken
  selectedDownload.value = null
  onlineQueued.value = []
  void searchOnline(keywords[0])
  resourcesLoading.value = true
  resourcesSearched.value = false
  resourcesError.value = ''
  resources.value = []
  resourceHint.value = ''

  let lastError = ''
  try {
    for (const kw of keywords) {
      if (token !== resourceToken) return
      resourceKeyword.value = kw
      try {
        const data = await api.get<SearchContextPayload[]>('search/title', {
          params: { keyword: kw, page: 0 },
          feedback: 'silent',
        })
        const normalized = normalizeContexts(Array.isArray(data) ? data : [])
        if (token !== resourceToken) return
        if (normalized.length) {
          resources.value = normalized
          void checkResources(resources.value)
          resourceHint.value = `按关键词「${kw}」匹配到 ${normalized.length} 个站点资源`
          break
        }
      } catch (err) {
        lastError = err instanceof Error ? err.message : String(err)
      }
    }
    if (token === resourceToken) {
      resourcesSearched.value = true
      if (!resources.value.length && lastError) resourcesError.value = `站点搜索失败：${lastError}`
      else if (!resources.value.length) resourceHint.value = `已尝试关键词：${keywords.join(' / ')}，未找到站点资源`
    }
  } finally {
    if (token === resourceToken) resourcesLoading.value = false
  }
}

function onRouteQueryChange() {
  const subject = String(route.query.subject || '')
  const keyword = String(route.query.keyword || '')
  if (subject && subject !== selectedCandidate.value?.id) {
    const local = candidates.value.find(c => c.id === subject)
    void openCandidate(local || ({ id: subject, title: '' } as MetadataCandidate))
    return
  }
  if (!subject && keyword) {
    void runSearch(keyword)
  }
}

onMounted(() => {
  const subject = String(route.query.subject || '')
  const keyword = String(route.query.keyword || '')
  if (subject) {
    submittedKeyword.value = keyword
    void openCandidate({ id: subject, title: keyword || `Bangumi #${subject}` } as MetadataCandidate)
    if (keyword) searchQuery.value = keyword
  } else if (keyword) {
    void runSearch(keyword)
  }
})

watch(
  () => [route.query.subject, route.query.keyword] as const,
  ([subject, keyword], [oldSubject, oldKeyword]) => {
    if (route.path !== '/resource') return
    if (subject !== oldSubject || keyword !== oldKeyword) onRouteQueryChange()
  },
)
</script>

<template>
  <div class="pa-2 pa-md-4 manga-search-page">
    <VDialog
      :model-value="!!selectedDownload"
      max-width="510"
      :persistent="submitting"
      @update:model-value="!$event && (selectedDownload = null)"
    >
      <VCard v-if="selectedDownload" title="确认提交至 qBittorrent">
        <VCardText>
          <strong style="overflow-wrap: anywhere">{{ selectedDownload.title }}</strong>
          <div class="mb-3 text-medium-emphasis">
            {{ selectedDownload.site }} · {{ formatBytes(selectedDownload.size) }}
          </div>
          <VAlert v-if="downloadError" type="error" class="mb-2">{{ downloadError }}</VAlert>
          <VProgressLinear v-if="selectedDownload.checking" indeterminate />
          <VAlert v-else :type="selectedDownload.check?.warning === false ? 'success' : 'warning'">
            {{ selectedDownload.check?.label || '查重失败，请返回重试' }}
          </VAlert>
        </VCardText>
        <VCardActions>
          <VSpacer />
          <VBtn :disabled="submitting" @click="selectedDownload = null">取消</VBtn>
          <VBtn
            color="primary"
            variant="flat"
            :loading="submitting"
            :disabled="selectedDownload.checking || !selectedDownload.check || selectedDownload.check.blocked"
            @click="confirmDownload"
            >确认下载</VBtn
          >
        </VCardActions>
      </VCard>
    </VDialog>
    <!-- 顶部搜索区 -->
    <VCard class="search-hero mb-4" elevation="0">
      <div class="d-flex flex-wrap align-center justify-space-between gap-3 mb-3">
        <div class="d-flex align-center gap-3">
          <VBtn icon="mdi-arrow-left" variant="text" size="small" @click="backToResults" v-if="selectedCandidate" />
          <VAvatar color="primary" variant="tonal" size="42">
            <VIcon :icon="selectedCandidate ? 'mdi-book-open-page-variant' : 'mdi-bookshelf'" />
          </VAvatar>
          <div>
            <div class="text-h6 font-weight-bold">漫画资源检索</div>
            <div class="text-caption text-medium-emphasis">
              同时检索站点与已启用的 Suwayomi，可通过 Bangumi 作品详情按别名再搜
            </div>
          </div>
        </div>
      </div>
      <div class="d-flex flex-wrap gap-2 align-center">
        <VTextField
          v-model="searchQuery"
          placeholder="输入漫画名，支持中文 / 日文 / 英文，例如：一拳超人、葬送的芙莉莲"
          prepend-inner-icon="mdi-magnify"
          variant="outlined"
          density="comfortable"
          hide-details
          clearable
          class="flex-grow-1 search-input"
          @keyup.enter="submitSearch"
        />
        <VBtn
          color="primary"
          size="large"
          prepend-icon="mdi-magnify-scan"
          :disabled="!searchQuery?.trim()"
          @click="submitSearch"
        >
          搜索漫画
        </VBtn>
      </div>
    </VCard>

    <!-- 详情视图 -->
    <template v-if="selectedCandidate">
      <VProgressLinear v-if="detailLoading" indeterminate color="primary" class="mb-3" />

      <VCard class="detail-hero mb-4" elevation="0">
        <div class="d-flex flex-column flex-md-row gap-5">
          <div class="detail-cover">
            <VImg
              v-if="detail?.cover_url || selectedCandidate.cover_url"
              :src="detail?.cover_url || selectedCandidate.cover_url || ''"
              cover
            >
              <template #placeholder>
                <div class="d-flex align-center justify-center fill-height bg-surface-variant">
                  <VIcon icon="mdi-book-open-page-variant-outline" size="48" color="grey" />
                </div>
              </template>
            </VImg>
            <div v-else class="d-flex align-center justify-center fill-height bg-surface-variant">
              <VIcon icon="mdi-book-open-page-variant-outline" size="56" color="grey" />
            </div>
          </div>

          <div class="flex-grow-1 min-width-0">
            <div class="d-flex flex-wrap align-center gap-2 mb-2">
              <h2 class="text-h5 font-weight-bold">{{ displayTitle }}</h2>
              <VChip :color="statusMeta(detail?.status || selectedCandidate.status).color" size="small" variant="tonal">
                {{ statusMeta(detail?.status || selectedCandidate.status).label }}
              </VChip>
              <VChip v-if="detail?.year || selectedCandidate.year" size="small" variant="outlined">
                {{ detail?.year || selectedCandidate.year }} 年
              </VChip>
              <VChip v-if="detail?.volumes || selectedCandidate.volumes" size="small" color="primary" variant="tonal">
                全 {{ detail?.volumes || selectedCandidate.volumes }} 卷
              </VChip>
              <VChip v-if="detail?.chapters || selectedCandidate.chapters" size="small" variant="tonal">
                {{ detail?.chapters || selectedCandidate.chapters }} 话
              </VChip>
              <VChip
                v-if="detail?.rating || selectedCandidate.rating"
                size="small"
                color="amber-darken-2"
                variant="tonal"
              >
                ★ {{ detail?.rating || selectedCandidate.rating }}
                <span v-if="detail?.rating_rank || selectedCandidate.rating_rank" class="ml-1">
                  · 排名 #{{ detail?.rating_rank || selectedCandidate.rating_rank }}
                </span>
              </VChip>
            </div>

            <div class="text-body-2 detail-subtitle mb-2">
              <span
                v-if="
                  (detail?.title_zh || selectedCandidate.title_zh) &&
                  (detail?.title_zh || selectedCandidate.title_zh) !== displayTitle
                "
                class="mr-3"
              >
                中文：{{ detail?.title_zh || selectedCandidate.title_zh }}
              </span>
              <span v-if="detail?.title" class="mr-3">原名：{{ detail.title }}</span>
              <span v-if="detail?.title_ja && detail.title_ja !== detail.title" class="mr-3"
                >日文：{{ detail.title_ja }}</span
              >
              <span v-if="detail?.title_en && detail.title_en !== detail.title" class="mr-3"
                >英文：{{ detail.title_en }}</span
              >
            </div>

            <div class="d-flex flex-wrap gap-2 mb-3">
              <VChip
                v-for="author in detail?.authors?.length ? detail.authors : selectedCandidate.authors"
                :key="author"
                size="small"
                color="primary"
                variant="tonal"
                prepend-icon="mdi-account-edit-outline"
              >
                {{ author }}
              </VChip>
              <VChip
                v-if="detail?.publisher || selectedCandidate.publisher"
                size="small"
                variant="outlined"
                prepend-icon="mdi-office-building-outline"
              >
                {{ detail?.publisher || selectedCandidate.publisher }}
              </VChip>
              <VChip
                v-if="detail?.rating_total || selectedCandidate.rating_total"
                size="small"
                variant="outlined"
                prepend-icon="mdi-account-group-outline"
              >
                {{ detail?.rating_total || selectedCandidate.rating_total }} 人评分
              </VChip>
            </div>

            <div
              v-if="detail?.aliases?.length || selectedCandidate.aliases?.length"
              class="text-caption text-medium-emphasis mb-2"
            >
              别名：{{ (detail?.aliases?.length ? detail.aliases : selectedCandidate.aliases).slice(0, 8).join(' / ') }}
            </div>

            <p class="detail-summary text-body-2 mb-3">
              {{ detail?.summary || selectedCandidate.summary || '暂无简介' }}
            </p>

            <div v-if="detail?.tags?.length || selectedCandidate.tags?.length" class="d-flex flex-wrap gap-1 mb-4">
              <VChip
                v-for="tag in (detail?.tags?.length ? detail.tags : selectedCandidate.tags).slice(0, 18)"
                :key="tag"
                size="x-small"
                variant="outlined"
              >
                {{ tag }}
              </VChip>
            </div>

            <div class="d-flex flex-wrap align-center gap-2">
              <VBtn
                color="primary"
                prepend-icon="mdi-magnify"
                :disabled="detailLoading"
                :loading="resourcesLoading"
                @click="searchSelected"
              >
                {{ resourcesLoading ? '正在搜索资源…' : resourcesSearched ? '重新搜索资源' : '搜索漫画资源' }}
              </VBtn>
              <VBtn
                v-if="detail?.url || selectedCandidate.url"
                variant="tonal"
                color="secondary"
                prepend-icon="mdi-open-in-new"
                :href="detail?.url || selectedCandidate.url || ''"
                target="_blank"
                rel="noopener noreferrer"
              >
                Bangumi 页面
              </VBtn>
              <VChip v-if="detail?.id || selectedCandidate.id" size="small" variant="outlined">
                Bangumi #{{ detail?.id || selectedCandidate.id }}
              </VChip>
            </div>
            <VAlert v-if="detailError" type="warning" variant="tonal" density="compact" class="mt-3">
              {{ detailError }}
            </VAlert>
          </div>
        </div>
      </VCard>
    </template>

    <template v-if="resourcesLoading || resourcesSearched || selectedCandidate">
      <VCard class="resources-card mb-4" elevation="0">
        <div class="d-flex flex-wrap align-center justify-space-between gap-2 pa-4 pb-2">
          <div class="d-flex align-center gap-2">
            <VIcon icon="mdi-server-network" color="primary" />
            <span class="text-subtitle-1 font-weight-bold">漫画资源</span>
            <span v-if="resourcesLoading || resourcesSearched" class="text-caption num"
              >站点 {{ resources.length }} · Suwayomi {{ books.length }}</span
            >
          </div>
          <span v-if="resourceHint" class="text-caption text-medium-emphasis">{{ resourceHint }}</span>
        </div>

        <div v-if="onlineLoading || (partial && books.length)" class="px-4 pb-2 text-caption text-medium-emphasis">
          {{ onlineLoading ? '正在检索 Suwayomi 扩展源…' : '部分扩展源未响应，已显示可用结果' }}
        </div>
        <VList v-if="books.length" class="online-results pa-2" aria-label="Suwayomi 漫画">
          <VListItem
            v-for="book in books"
            :key="`${book.source_id}:${book.id}`"
            class="resource-item rounded mb-2"
            @click="openOnline(book)"
          >
            <VListItemTitle class="resource-title">{{ book.title }}</VListItemTitle>
            <div class="d-flex align-center flex-wrap gap-2 mt-1 text-caption">
              <VChip color="primary" size="x-small">Suwayomi</VChip>
              <span class="text-truncate">{{ book.source_name }}{{ book.author ? ` · ${book.author}` : '' }}</span>
              <span v-if="book.in_library" class="text-success">已追更</span>
            </div>
            <template #append><VIcon icon="mdi-chevron-right" /></template>
          </VListItem>
        </VList>
        <SuwayomiDetail
          ref="onlineDetail"
          :queued-ids="onlineQueued"
          @follow="followChanged"
          @queued="onlineQueued.push($event)"
        />
        <VProgressLinear v-if="resourcesLoading" indeterminate color="primary" class="mb-2" />

        <div v-if="resourcesLoading" class="pa-4 pt-2">
          <div class="text-body-2 text-medium-emphasis mb-2">
            正在站点搜索：<strong>{{ resourceKeyword || displayTitle }}</strong>
          </div>
          <div class="resource-skeleton mb-2" v-for="i in 3" :key="i">
            <div class="skeleton-line w-60" />
            <div class="skeleton-line w-40" />
          </div>
        </div>

        <VAlert v-else-if="resourcesError" type="error" variant="tonal" class="mx-4 mb-4">
          {{ resourcesError }}
        </VAlert>

        <div v-else-if="!resourcesSearched" class="empty-resource pa-6 text-center">
          <VIcon icon="mdi-file-search-outline" size="46" color="grey" />
          <div class="text-body-1 font-weight-medium mt-2">还未搜索漫画资源</div>
          <div class="text-caption text-medium-emphasis mt-1">
            点击上方「搜索漫画资源」，在站点和 Suwayomi 中查找这部漫画。
          </div>
        </div>

        <div v-else-if="!resources.length && !books.length && !onlineLoading" class="empty-resource pa-6 text-center">
          <VIcon icon="mdi-book-search-outline" size="46" color="grey" />
          <div class="text-body-1 font-weight-medium mt-2">没有找到相关资源</div>
          <div class="text-caption text-medium-emphasis mt-1">
            可尝试更换更短的标题关键词，或在站点管理中确认已启用站点和 Cookie。
          </div>
        </div>

        <VList v-else-if="resources.length" class="resource-list pa-2">
          <VListItem v-for="res in resources" :key="res.key" class="resource-item rounded mb-2" lines="three">
            <template #prepend>
              <VAvatar rounded="lg" color="primary" variant="tonal" size="54" class="mr-3">
                <VIcon icon="mdi-book-open-page-variant" size="28" />
              </VAvatar>
            </template>
            <VListItemTitle class="resource-title">
              {{ res.title }}
            </VListItemTitle>
            <VListItemSubtitle>
              <div v-if="res.description" class="text-body-2 text-medium-emphasis mb-1 resource-desc">
                {{ res.description }}
              </div>
              <div class="d-flex flex-wrap align-center gap-1">
                <VChip size="x-small" color="secondary" variant="tonal">站点资源 · {{ res.site }}</VChip>
                <VChip v-if="res.volumeHint" size="x-small" color="primary" variant="tonal">
                  <VIcon start icon="mdi-book-multiple-outline" size="12" />{{ res.volumeHint }}
                </VChip>
                <VChip v-if="res.format" size="x-small" color="info" variant="tonal">{{ res.format }}</VChip>
                <VChip v-for="label in res.labels.slice(0, 4)" :key="label" size="x-small" variant="outlined">
                  {{ label }}
                </VChip>
              </div>
            </VListItemSubtitle>
            <template #append>
              <div class="resource-actions">
                <div class="resource-stats">
                  <span class="stat stat-size">{{ formatBytes(res.size) }}</span>
                  <span class="stat stat-seed" title="做种数"
                    ><VIcon icon="mdi-arrow-up-bold" size="12" />{{ res.seeders }}</span
                  >
                  <span class="stat stat-peer" title="下载数"
                    ><VIcon icon="mdi-arrow-down-bold" size="12" />{{ res.peers }}</span
                  >
                  <span class="stat stat-grab" title="完成数"
                    ><VIcon icon="mdi-check-circle-outline" size="12" />{{ res.grabs }}</span
                  >
                </div>
                <div class="text-caption text-medium-emphasis mt-1">
                  {{ res.pubdate || res.elapsed || '时间未知' }}
                </div>
                <div
                  class="text-caption mt-1"
                  style="max-width: 18rem; white-space: normal"
                  :class="res.check?.warning === false ? 'text-success' : 'text-warning'"
                >
                  {{ res.checking ? '查重中…' : res.check?.label || '查重失败' }}
                </div>
                <div class="d-flex gap-1 mt-2 justify-end">
                  <VBtn
                    v-if="res.enclosure"
                    size="small"
                    color="primary"
                    variant="tonal"
                    prepend-icon="mdi-download"
                    :disabled="submitting || res.checking || res.submitted || res.check?.blocked"
                    @click="openDownload(res)"
                  >
                    {{
                      res.submitted
                        ? '已提交'
                        : res.check?.blocked
                          ? '已存在'
                          : res.check || res.checking
                            ? '下载'
                            : '重试查重'
                    }}
                  </VBtn>
                  <VBtn
                    v-if="res.pageUrl"
                    size="small"
                    variant="text"
                    prepend-icon="mdi-open-in-new"
                    :href="res.pageUrl"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    详情
                  </VBtn>
                </div>
              </div>
            </template>
          </VListItem>
        </VList>
      </VCard>
    </template>

    <!-- 搜索结果列表（漫画视图） -->
    <template v-if="!selectedCandidate">
      <div v-if="searchLoading" class="pa-4">
        <VProgressLinear indeterminate color="primary" class="mb-4" />
        <div class="text-body-2 text-medium-emphasis mb-3">正在 Bangumi 检索漫画…</div>
        <VRow dense>
          <VCol v-for="i in 6" :key="i" cols="12" sm="6" lg="4">
            <div class="candidate-skeleton">
              <div class="skeleton-cover" />
              <div class="flex-grow-1">
                <div class="skeleton-line w-80" />
                <div class="skeleton-line w-50" />
                <div class="skeleton-line w-100" />
                <div class="skeleton-line w-90" />
              </div>
            </div>
          </VCol>
        </VRow>
      </div>

      <template v-else-if="hasSearched">
        <div class="d-flex flex-wrap align-center justify-space-between gap-2 mb-3">
          <div class="text-body-2">
            在 <strong>Bangumi</strong> 中找到
            <strong class="text-primary">{{ candidates.length }}</strong>
            部与「{{ submittedKeyword }}」相关的漫画，点击卡片查看详情
          </div>
          <VChip v-if="candidates.length" size="x-small" variant="tonal" prepend-icon="mdi-gesture-tap">
            点击进入详情
          </VChip>
        </div>

        <VAlert
          v-for="(msg, src) in searchErrors"
          :key="src"
          type="warning"
          variant="tonal"
          density="compact"
          class="mb-3"
        >
          {{ src === 'bangumi' ? 'Bangumi' : src }} 查询失败：{{ msg }}
        </VAlert>

        <VRow v-if="candidates.length" dense>
          <VCol v-for="cand in candidates" :key="`${cand.source}-${cand.id}`" cols="12" sm="6" lg="4">
            <VCard class="candidate-card h-100" elevation="0" hover @click="openCandidate(cand)">
              <div class="candidate-cover">
                <VImg v-if="cand.cover_url" :src="cand.cover_url" cover>
                  <template #placeholder>
                    <div class="d-flex align-center justify-center fill-height bg-surface-variant">
                      <VIcon icon="mdi-book-open-page-variant-outline" size="38" color="grey" />
                    </div>
                  </template>
                </VImg>
                <div v-else class="d-flex align-center justify-center fill-height bg-surface-variant">
                  <VIcon icon="mdi-book-open-page-variant-outline" size="42" color="grey" />
                </div>
                <div class="candidate-rank" v-if="cand.rating">★ {{ cand.rating }}</div>
              </div>
              <div class="candidate-body">
                <div class="d-flex align-start justify-space-between gap-2 mb-1">
                  <div class="candidate-title" :title="cand.title">
                    {{ cand.title_zh || cand.title }}
                  </div>
                  <VChip :color="statusMeta(cand.status).color" size="x-small" variant="tonal" class="flex-shrink-0">
                    {{ statusMeta(cand.status).label }}
                  </VChip>
                </div>
                <div
                  v-if="cand.title_zh && cand.title_zh !== cand.title"
                  class="text-caption text-medium-emphasis text-truncate mb-1"
                >
                  {{ cand.title }}
                </div>
                <div class="text-caption candidate-meta mb-2">
                  <span v-if="cand.authors.length"
                    ><VIcon icon="mdi-account-edit-outline" size="13" /> {{ cand.authors.join(' / ') }}</span
                  >
                  <span v-else class="text-medium-emphasis">作者未知</span>
                </div>
                <div class="d-flex flex-wrap gap-1 mb-2">
                  <VChip v-if="cand.year" size="x-small" variant="outlined">{{ cand.year }}</VChip>
                  <VChip v-if="cand.volumes" size="x-small" variant="outlined">全 {{ cand.volumes }} 卷</VChip>
                  <VChip v-if="cand.chapters" size="x-small" variant="outlined">{{ cand.chapters }} 话</VChip>
                  <VChip v-if="cand.publisher" size="x-small" variant="outlined" class="text-truncate">
                    {{ cand.publisher }}
                  </VChip>
                </div>
                <p class="candidate-summary text-caption text-medium-emphasis mb-2">
                  {{ cand.summary || '暂无简介' }}
                </p>
                <div class="d-flex flex-wrap gap-1 candidate-tags">
                  <VChip
                    v-for="tag in cand.tags.slice(0, 4)"
                    :key="tag"
                    size="x-small"
                    variant="tonal"
                    color="grey-darken-1"
                  >
                    {{ tag }}
                  </VChip>
                </div>
              </div>
            </VCard>
          </VCol>
        </VRow>

        <div v-else-if="!Object.keys(searchErrors).length" class="empty-resource pa-8 text-center">
          <VIcon icon="mdi-book-search-outline" size="54" color="grey" />
          <div class="text-h6 font-weight-medium mt-2">Bangumi 未匹配到作品资料</div>
          <div class="text-body-2 text-medium-emphasis mt-1">
            可以尝试日文原名、英文名或更短的关键词，例如「进击的巨人」「葬送的芙莉莲」。
          </div>
        </div>
      </template>

      <!-- 初始引导 -->
      <div v-else class="search-guide">
        <div class="guide-card">
          <VIcon icon="mdi-book-search-outline" size="42" color="primary" />
          <div class="text-subtitle-1 font-weight-medium mt-2">一次搜索，多种来源</div>
          <div class="text-caption text-medium-emphasis mt-1">
            输入作品名即可查找站点资源、Suwayomi 在线漫画与 Bangumi 资料。
          </div>
        </div>
        <div class="guide-step">
          <span class="step-index">1</span>
          <div>
            <div class="font-weight-medium">Bangumi 匹配</div>
            <div class="text-caption text-medium-emphasis">按标题、作者、别名和简介展示漫画卡片</div>
          </div>
        </div>
        <div class="guide-step">
          <span class="step-index">2</span>
          <div>
            <div class="font-weight-medium">查看漫画详情</div>
            <div class="text-caption text-medium-emphasis">封面、卷话数、评分排名、出版社、标签与简介</div>
          </div>
        </div>
        <div class="guide-step">
          <span class="step-index">3</span>
          <div>
            <div class="font-weight-medium">按作品搜索资源</div>
            <div class="text-caption text-medium-emphasis">用作品名同步检索 Suwayomi 和站点，站点无结果时尝试别名</div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.manga-search-page {
  max-width: 1440px;
  margin: 0 auto;
}

.search-hero {
  background: linear-gradient(135deg, rgba(var(--v-theme-primary), 0.08), rgba(var(--v-theme-secondary), 0.05));
  border: 1px solid rgba(var(--v-theme-primary), 0.14);
  border-radius: 14px;
  padding: 20px;
}

.search-input :deep(.v-field) {
  background: rgb(var(--v-theme-surface));
  border-radius: 12px;
}

.detail-hero,
.resources-card {
  border: 1px solid rgba(var(--v-border-color), 0.16);
  border-radius: 14px;
  padding: 18px;
}

.detail-cover {
  width: 190px;
  flex: 0 0 190px;
  aspect-ratio: 0.7;
  border-radius: 10px;
  overflow: hidden;
  background: rgba(var(--v-theme-on-surface), 0.05);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.detail-cover :deep(.v-img) {
  width: 100%;
  height: 100%;
}

.detail-subtitle {
  color: rgba(var(--v-theme-on-surface), 0.72);
  line-height: 1.7;
}

.detail-summary {
  white-space: pre-line;
  line-height: 1.85;
  color: rgba(var(--v-theme-on-surface), 0.85);
}

.min-width-0 {
  min-width: 0;
}

.candidate-card {
  display: flex;
  gap: 14px;
  padding: 12px;
  border: 1px solid rgba(var(--v-border-color), 0.16);
  border-radius: 14px;
  cursor: pointer;
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    border-color 0.18s ease;
  background: rgb(var(--v-theme-surface));
}

.candidate-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 26px rgba(0, 0, 0, 0.1);
  border-color: rgba(var(--v-theme-primary), 0.45);
}

.candidate-cover {
  position: relative;
  width: 112px;
  flex: 0 0 112px;
  aspect-ratio: 0.7;
  border-radius: 9px;
  overflow: hidden;
  background: rgba(var(--v-theme-on-surface), 0.05);
}

.candidate-cover :deep(.v-img) {
  width: 100%;
  height: 100%;
}

.candidate-rank {
  position: absolute;
  left: 6px;
  bottom: 6px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  color: #fff;
  background: rgba(0, 0, 0, 0.62);
  backdrop-filter: blur(4px);
}

.candidate-body {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
}

.candidate-title {
  font-weight: 600;
  font-size: 15px;
  line-height: 1.4;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.candidate-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  color: rgba(var(--v-theme-on-surface), 0.7);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.candidate-summary {
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  line-height: 1.6;
}

.candidate-tags {
  margin-top: auto;
}

.resource-item {
  border: 1px solid rgba(var(--v-border-color), 0.14) !important;
  background: rgba(var(--v-theme-surface), 0.7);
  padding-top: 10px;
  padding-bottom: 10px;
}

.resource-title {
  overflow-wrap: anywhere;
  font-size: 14px !important;
  white-space: normal !important;
  line-height: 1.5;
  font-weight: 600;
}

.online-results {
  max-height: 22rem;
  overflow-y: auto;
}

.resource-desc {
  white-space: normal;
  line-height: 1.6;
}

.resource-actions {
  min-width: 205px;
  text-align: right;
}

.resource-stats {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px 10px;
  font-size: 12px;
}

.stat {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  font-weight: 600;
}

.stat-size {
  color: rgb(var(--v-theme-primary));
}

.stat-seed {
  color: #2e7d32;
}

.stat-peer {
  color: #c62828;
}

.stat-grab {
  color: rgba(var(--v-theme-on-surface), 0.65);
}

.empty-resource {
  color: rgba(var(--v-theme-on-surface), 0.7);
}

.search-guide {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 14px;
}

.guide-card,
.guide-step {
  border: 1px dashed rgba(var(--v-border-color), 0.35);
  border-radius: 14px;
  padding: 18px;
  background: rgba(var(--v-theme-surface), 0.65);
}

.guide-step {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.step-index {
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.12);
}

.candidate-skeleton {
  display: flex;
  gap: 12px;
  padding: 12px;
  border: 1px solid rgba(var(--v-border-color), 0.12);
  border-radius: 14px;
}

.skeleton-cover {
  width: 112px;
  height: 158px;
  flex: 0 0 112px;
  border-radius: 9px;
  background: rgba(var(--v-theme-on-surface), 0.07);
  animation: pulse 1.2s ease-in-out infinite;
}

.skeleton-line {
  height: 12px;
  border-radius: 6px;
  background: rgba(var(--v-theme-on-surface), 0.08);
  margin-bottom: 10px;
  animation: pulse 1.2s ease-in-out infinite;
}

.resource-skeleton {
  border: 1px solid rgba(var(--v-border-color), 0.12);
  border-radius: 10px;
  padding: 12px;
}

.w-40 {
  width: 40%;
}
.w-50 {
  width: 50%;
}
.w-60 {
  width: 60%;
}
.w-80 {
  width: 80%;
}
.w-90 {
  width: 90%;
}
.w-100 {
  width: 100%;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 0.5;
  }
  50% {
    opacity: 1;
  }
}

@media (max-width: 600px) {
  .resource-list :deep(.v-list-item) {
    display: block;
  }
  .resource-list :deep(.v-list-item__prepend) {
    display: none;
  }
  .resource-list :deep(.v-list-item__append) {
    justify-content: flex-end;
    margin-top: 0.5rem;
  }
  .detail-cover {
    width: 140px;
    flex-basis: 140px;
  }
  .candidate-cover {
    width: 88px;
    flex-basis: 88px;
  }
  .skeleton-cover {
    width: 88px;
    flex-basis: 88px;
    height: 126px;
  }
  .resource-actions {
    min-width: 160px;
  }
}
</style>
