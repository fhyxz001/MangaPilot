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
// 保留用户选择，避免较慢的来源返回时切换已展示的内容。
type ResultKind = 'site' | 'online' | 'metadata'
const chosen = ref<ResultKind | null>(null)
const sections = computed(() => {
  const items: { id: ResultKind; label: string; count: number; busy: boolean }[] = [
    { id: 'site', label: '站点下载', count: resources.value.length, busy: resourcesLoading.value },
    { id: 'online', label: '在线阅读', count: books.value.length, busy: onlineLoading.value },
  ]
  if (!selectedCandidate.value)
    items.push({ id: 'metadata', label: '作品资料', count: candidates.value.length, busy: searchLoading.value })
  return items
})
const current = computed<ResultKind>(() => {
  if (chosen.value) return chosen.value
  if (resourcesLoading.value) return 'site'
  return sections.value.find(section => section.count)?.id ?? 'site'
})
watch(current, kind => {
  if (kind !== 'site' && !chosen.value) chosen.value = kind
})
const order = ref('default')
const sortedResources = computed(() => {
  const key = order.value
  if (key !== 'seeders' && key !== 'size') return resources.value
  return [...resources.value].sort((a, b) => b[key] - a[key])
})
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
  chosen.value = null
  order.value = 'default'
  void searchOnline(keywords[0])
  resourcesLoading.value = true
  resourcesSearched.value = false
  resourcesError.value = ''
  resources.value = []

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
          break
        }
      } catch (err) {
        lastError = err instanceof Error ? err.message : String(err)
      }
    }
    if (token === resourceToken) {
      resourcesSearched.value = true
      if (!resources.value.length && lastError) resourcesError.value = `站点搜索失败：${lastError}`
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
    <header class="search-header" :class="{ 'search-start': !hasSearched && !selectedCandidate }">
      <VBtn v-if="selectedCandidate" variant="text" prepend-icon="mdi-arrow-left" @click="backToResults">返回搜索</VBtn>
      <h1 v-else class="text-h5 font-weight-bold">资源搜索</h1>
      <form role="search" class="search-form" @submit.prevent="submitSearch">
        <VTextField
          v-model="searchQuery"
          placeholder="输入漫画名或别名"
          aria-label="漫画名或别名"
          prepend-inner-icon="mdi-magnify"
          variant="outlined"
          density="comfortable"
          hide-details
          clearable
          class="search-input"
        />
        <VBtn type="submit" color="primary" height="48" :disabled="!searchQuery?.trim()">搜索</VBtn>
      </form>
      <p v-if="!hasSearched && !selectedCandidate" class="text-body-2 text-medium-emphasis">
        支持中文、日文和英文书名，可查找下载资源、在线漫画和作品资料。
      </p>
    </header>

    <!-- 详情视图 -->
    <template v-if="selectedCandidate">
      <VProgressLinear v-if="detailLoading" indeterminate color="primary" class="mb-3" />

      <VCard class="detail-hero mb-4" elevation="0">
        <div class="d-flex flex-column flex-md-row gap-5">
          <div class="detail-cover mp-cover-frame">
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

    <VCard v-if="resourcesLoading || resourcesSearched" class="results" elevation="0">
      <div role="group" aria-label="结果分类" class="result-tabs">
        <button
          v-for="section in sections"
          :key="section.id"
          type="button"
          :aria-pressed="current === section.id"
          @click="chosen = section.id"
        >
          {{ section.label }} <span>{{ section.busy && !section.count ? '…' : section.count }}</span>
        </button>
      </div>
      <section v-if="current === 'online'" class="pa-4">
        <div class="text-caption text-medium-emphasis mb-2">Suwayomi 扩展源</div>
        <div v-if="!onlineLoading && !books.length" class="pa-6 text-center">
          {{ partial ? '扩展源未响应，请稍后重试' : '未找到在线漫画，请确认已启用扩展源' }}
        </div>
        <div v-if="onlineLoading || (partial && books.length)" class="px-4 pb-2 text-caption text-medium-emphasis">
          {{ onlineLoading ? '正在检索 Suwayomi 扩展源…' : '部分扩展源未响应，已显示可用结果' }}
        </div>
        <VList v-if="books.length" class="pa-0" aria-label="Suwayomi 漫画">
          <VListItem
            v-for="book in books"
            :key="`${book.source_id}:${book.id}`"
            class="resource-item"
            @click="openOnline(book)"
          >
            <VListItemTitle class="resource-title">{{ book.title }}</VListItemTitle>
            <div class="d-flex align-center flex-wrap gap-2 mt-1 text-caption">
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
      </section>
      <section v-else-if="current === 'site'">
        <div v-if="resourcesLoading" class="pa-5 text-body-2">
          正在搜索「{{ resourceKeyword }}」…<VProgressLinear indeterminate color="primary" class="mt-3" />
        </div>
        <VAlert v-else-if="resourcesError" type="error" variant="tonal" class="ma-4">
          {{ resourcesError }}
        </VAlert>

        <div v-else-if="!resources.length" class="pa-8 text-center">
          <strong>未找到站点资源</strong>
          <p class="text-body-2 text-medium-emphasis mt-2">试试更短的书名，或检查站点是否已启用。</p>
        </div>
        <template v-else>
          <div class="result-tools">
            <span class="text-truncate">「{{ resourceKeyword }}」的下载资源</span>
            <select v-if="resources.length > 1" v-model="order" aria-label="资源排序">
              <option value="default">默认排序</option>
              <option value="seeders">做种最多</option>
              <option value="size">体积最大</option>
            </select>
          </div>
          <article v-for="res in sortedResources" :key="res.key" class="resource-item download-row">
            <div>
              <h3 class="resource-title">{{ res.title }}</h3>
              <div class="resource-stats text-medium-emphasis">
                <span>{{ res.site }}</span
                ><strong v-if="res.volumeHint" class="text-primary">{{ res.volumeHint }}</strong>
                <span v-if="res.format">{{ res.format }}</span
                ><span>{{ formatBytes(res.size) }}</span
                ><span>做种 {{ res.seeders }}</span>
              </div>
              <details class="text-caption text-medium-emphasis">
                <summary>更多信息</summary>
                <div>{{ res.pubdate || res.elapsed || '时间未知' }} · 下载 {{ res.peers }} · 完成 {{ res.grabs }}</div>
                <div v-if="res.labels.length">{{ res.labels.join(' · ') }}</div>
                <div>{{ res.description }}</div>
              </details>
            </div>
            <div class="resource-actions">
              <div
                v-if="res.enclosure"
                class="text-caption"
                :class="res.check?.warning === false ? 'text-medium-emphasis' : 'text-warning'"
              >
                {{ res.checking ? '查重中…' : res.check?.label || '查重失败' }}
              </div>
              <div class="d-flex gap-1">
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
          </article>
        </template>
      </section>
      <section v-else class="pa-4">
        <VProgressLinear v-if="searchLoading" indeterminate color="primary" />
        <div v-else class="text-body-2 text-medium-emphasis mb-3">Bangumi · 选择作品查看详情，或按别名查找资源</div>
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
              <div class="candidate-cover mp-cover-frame">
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
              </div>
            </VCard>
          </VCol>
        </VRow>

        <div v-else-if="!searchLoading && !Object.keys(searchErrors).length" class="empty-resource pa-8 text-center">
          <VIcon icon="mdi-book-search-outline" size="54" color="grey" />
          <div class="text-h6 font-weight-medium mt-2">Bangumi 未匹配到作品资料</div>
          <div class="text-body-2 text-medium-emphasis mt-1">
            可以尝试日文原名、英文名或更短的关键词，例如「进击的巨人」「葬送的芙莉莲」。
          </div>
        </div>
      </section>
    </VCard>
  </div>
</template>

<style scoped>
.manga-search-page {
  max-width: 1160px;
  margin: 0 auto;
}

.search-header,
.search-form,
.result-tools,
.resource-stats,
.result-tabs {
  display: flex;
  align-items: center;
  gap: 12px;
}
.search-header {
  margin: 12px 0 24px;
  gap: 24px;
}
.search-form {
  flex: 1;
  width: 100%;
  min-width: 0;
  max-width: 760px;
}
.search-input {
  min-width: 0;
}
.search-start {
  flex-direction: column;
  text-align: center;
  padding: min(12vh, 120px) 0;
  gap: 16px;
}
.result-tabs {
  padding: 0 16px;
  gap: 24px;
  border-bottom: 1px solid rgba(var(--v-border-color), 0.16);
}
.result-tabs button {
  padding: 16px 0;
  font-weight: 600;
  color: rgba(var(--v-theme-on-surface), 0.68);
  border-bottom: 3px solid transparent;
}
.result-tabs button[aria-pressed='true'] {
  color: rgb(var(--v-theme-primary));
  border-color: currentColor;
}
.result-tabs span {
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.result-tools {
  justify-content: space-between;
  padding: 12px 20px;
  font-size: 13px;
  color: rgba(var(--v-theme-on-surface), 0.75);
  background: rgba(var(--v-theme-on-surface), 0.035);
}
.result-tools select {
  appearance: auto;
  cursor: pointer;
  color: inherit;
  padding: 4px;
}
.result-tools option {
  background: rgb(var(--v-theme-surface));
}
.search-input :deep(.v-field) {
  background: rgb(var(--v-theme-surface));
}

.detail-hero {
  border: 1px solid rgba(var(--v-border-color), 0.16);
  padding: 18px;
}

.detail-cover {
  width: 190px;
  flex: 0 0 190px;
  align-self: flex-start;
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
  cursor: pointer;
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    border-color 0.18s ease;
  background: rgb(var(--v-theme-surface));
}

.candidate-card:hover {
  transform: translateY(-2px);
  box-shadow: 3px 3px 0 var(--mp-ink);
  border-color: rgba(var(--v-theme-primary), 0.45);
}

.candidate-cover {
  position: relative;
  width: 112px;
  flex: 0 0 112px;
  align-self: flex-start;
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
  border: 1px solid white;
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

.resource-item + .resource-item {
  border-top: 1px solid rgba(var(--v-border-color), 0.14);
}
.download-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(160px, 25%);
  gap: 16px;
  padding: 18px 20px;
  align-items: center;
  overflow-wrap: anywhere;
}
.resource-title {
  font-size: 15px;
  font-weight: 600;
  white-space: normal;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.resource-stats {
  font-size: 13px;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: 6px 0;
}
.resource-actions {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  text-align: right;
  gap: 8px;
}
summary {
  cursor: pointer;
  width: fit-content;
}
@media (max-width: 700px) {
  .search-header {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
    margin-bottom: 16px;
  }
  .search-header > .v-btn {
    align-self: flex-start;
  }
  .search-form {
    gap: 8px;
  }
  .result-tabs {
    padding: 0 8px;
    gap: 4px;
    justify-content: space-around;
    font-size: 13px;
  }
  .download-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
    padding: 16px;
  }
  .result-tools {
    padding: 10px 12px;
  }
  .resource-actions {
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
    text-align: left;
    flex-wrap: wrap;
  }
  .detail-cover {
    width: 140px;
    flex-basis: auto;
  }
  .candidate-cover {
    width: 78px;
    flex-basis: 78px;
  }
}
</style>
