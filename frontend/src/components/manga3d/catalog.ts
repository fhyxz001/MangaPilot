import { doujinApi, type DoujinListItem } from '@/api/doujin'
import {
  exploreApi,
  mangaApi,
  type ExploreMatchResult,
  type ListSeriesParams,
  type MangaSeries,
  type SeriesVolumeSummary,
} from '@/api/manga'
import { readerApi, type ReadingEntry, type SeriesProgress } from '@/api/mangaReader'
import {
  mangaU115Api,
  type U115IndexSeriesListParams,
  type U115IndexVolumeSummary,
  type U115RecentEntry,
} from '@/api/mangaU115'
import { exactTag, toWork } from '@/components/manga/doujin'
import type { ExploreSort } from './shelfState'
import {
  mapExploreComicToShelfBook,
  mapSeriesToShelfBook,
  mapU115IndexToShelfBook,
  mapWorkToShelfBook,
  type ShelfBookData,
  type ShelfFacets,
  type ShelfFilter,
  type ShelfSort,
  type ShelfSource,
  type ShelfVolume,
} from './types'

/** 每次只构造一屏书衣，页码从 1 开始，搜索范围为当前来源的完整索引。 */
export interface ShelfPageInput {
  source: ShelfSource
  page: number
  query: string
  author: string
  sort: ShelfSort
  filter?: ShelfFilter
  category?: number | null
  rules?: string[]
  defaultBay?: number
  withFacets?: boolean
}

export interface ShelfPageResult {
  books: ShelfBookData[]
  total: number
  facets?: ShelfFacets
}

export const SHELF_PAGE_SIZE = 24
const readable = 'pages:>0'

const PAGE_TTL_MS = 60_000
const CONTINUE_TTL_MS = 30_000
const AUTHORS_TTL_MS = 5 * 60_000
const EXPLORE_MEM_TTL_MS = 10 * 60_000
const EXPLORE_SESSION_TTL_MS = 15 * 60_000
const MAX_PAGE_CACHE = 24
const EXPLORE_CACHE_PREFIX = 'mp-explore-cache-v1:'

interface CacheEntry<T> {
  data: T
  at: number
}

let cacheEpoch = 0
const pageCache = new Map<string, CacheEntry<ShelfPageResult>>()
const pageInflight = new Map<string, Promise<ShelfPageResult>>()
let authorsCache: CacheEntry<{ author: string; count: number }[]> | undefined
let authorsInflight: Promise<{ author: string; count: number }[]> | undefined
const exploreCache = new Map<string, CacheEntry<ShelfBookData[]>>()
const exploreInflight = new Map<string, Promise<ShelfBookData[]>>()
const continueCache = new Map<ShelfSource, CacheEntry<ShelfBookData[]>>()
const continueInflight = new Map<ShelfSource, Promise<ShelfBookData[]>>()

function pageKey(input: ShelfPageInput) {
  const page = Number.isSafeInteger(input.page) && input.page > 0 ? input.page : 1
  const filter = input.filter && input.filter !== 'all' ? input.filter : ''
  const category = input.category != null ? String(input.category) : ''
  const rules = input.rules?.length ? input.rules.join('\x1f') : ''
  const defaultBay = input.defaultBay != null ? String(input.defaultBay) : ''
  const withFacets = input.withFacets ? '1' : '0'
  return [
    input.source,
    page,
    input.sort,
    input.author,
    input.query.trim(),
    filter,
    category,
    rules,
    defaultBay,
    withFacets,
  ].join('|')
}

function setBounded<T>(map: Map<string, T>, key: string, value: T, max: number) {
  map.delete(key)
  map.set(key, value)
  if (map.size > max) {
    const oldest = map.keys().next().value
    if (oldest !== undefined) map.delete(oldest)
  }
}

/** 同步读取未过期的内存书页缓存（仅本会话内存，不跨会话保存云端签名或阅读进度）。 */
export function peekShelfPage(input: ShelfPageInput): ShelfPageResult | undefined {
  if (input.sort === 'random') return undefined
  const entry = pageCache.get(pageKey(input))
  if (!entry) return undefined
  if (Date.now() - entry.at > PAGE_TTL_MS) return undefined
  return entry.data
}

/** 作者筛选独立于翻页与关键词；带 TTL 内存缓存、并发请求去重与 epoch 失效保护。 */
export async function loadAuthors(): Promise<{ author: string; count: number }[]> {
  if (authorsCache && Date.now() - authorsCache.at <= AUTHORS_TTL_MS) {
    return authorsCache.data
  }
  if (!authorsInflight) {
    const epoch = cacheEpoch
    authorsInflight = doujinApi
      .authors(readable)
      .then(result => {
        if (epoch === cacheEpoch) authorsCache = { data: result.authors, at: Date.now() }
        return result.authors
      })
      .finally(() => {
        if (epoch === cacheEpoch) authorsInflight = undefined
      })
  }
  return authorsInflight
}

/** 与普通书架一致，每卷等权；最后一页未确认完成时不标记已读。 */
function seriesProgress(progress?: SeriesProgress) {
  if (!progress?.readable_count || !Array.isArray(progress.volumes)) return
  const { finished_count, readable_count, volumes } = progress
  if (finished_count >= readable_count) return 1
  const partial = volumes.reduce((sum, v) => sum + (v.finished ? 0 : Math.min(1, v.page / Math.max(1, v.total))), 0)
  if (!(finished_count + partial > 0)) return
  return Math.min(0.99, Math.max(0.01, (finished_count + partial) / readable_count))
}

function mapSortParam(sort: ShelfSort): string {
  if (sort === 'title') return 'title'
  if (sort === 'created') return 'created_at'
  if (sort === 'last_read') return 'last_read'
  if (sort === 'favorite_at') return 'favorite_at'
  if (sort === 'random') return 'random'
  return 'updated_at'
}

function mapDoujinSortParam(sort: ShelfSort): string {
  if (sort === 'title') return 'title'
  if (sort === 'last_read') return 'recent'
  return 'created'
}

function mapDoujinFilterToken(filter?: ShelfPageInput['filter']): string {
  if (filter === 'unread') return 'is:unread'
  if (filter === 'reading') return 'is:reading'
  if (filter === 'completed') return 'is:read'
  if (filter === 'favorite') return 'is:favorite'
  return ''
}

function mapDoujinItems(items: DoujinListItem[], offset = 0): ShelfBookData[] {
  return items.flatMap((item, index) => {
    const work = toWork(item)
    if (!work || work.is_corrupt || work.availability !== 'available' || !(work.page_count > 0)) return []
    const progress = work.finished ? 1 : work.page ? Math.min(0.99, work.page / work.page_count) : undefined
    return [{ ...mapWorkToShelfBook({ ...work, last_read_at: item.last_read_at }, offset + index), progress }]
  })
}

async function fetchShelfPageFresh(input: ShelfPageInput): Promise<ShelfPageResult> {
  const page = Number.isSafeInteger(input.page) && input.page > 0 ? input.page : 1
  const offset = (page - 1) * SHELF_PAGE_SIZE
  const q = input.query.trim()
  if (input.source === 'doujin') {
    const predicate = [readable, mapDoujinFilterToken(input.filter), input.author && exactTag('author', input.author), q]
      .filter(Boolean)
      .join(' ')
    const result = await doujinApi.listItems(page, predicate, mapDoujinSortParam(input.sort), SHELF_PAGE_SIZE)
    return { books: mapDoujinItems(result.items, offset), total: result.total }
  }

  const params: ListSeriesParams & U115IndexSeriesListParams = {
    page,
    count: SHELF_PAGE_SIZE,
    q: q || undefined,
    sort: mapSortParam(input.sort),
  }
  if (input.filter && input.filter !== 'all') params.filter = input.filter
  if (input.category != null) params.category = input.category
  if (input.rules?.length) params.rules = JSON.stringify(input.rules)
  if (input.defaultBay != null) params.default_bay = input.defaultBay
  if (input.withFacets) params.with_facets = true

  if (input.source === '115') {
    const result = await mangaU115Api.listIndexSeries(params)
    const books = result.items.map((item, index) => mapU115IndexToShelfBook(item, offset + index))
    return result.facets ? { books, total: result.total, facets: result.facets } : { books, total: result.total }
  }

  const result = await mangaApi.listSeries(params)
  const progress: Record<number, SeriesProgress> = await readerApi
    .progress(result.items.map(item => item.id))
    .catch(() => ({}))
  const books = result.items.map((item, index) => ({
    ...mapSeriesToShelfBook(item, offset + index),
    progress: seriesProgress(progress?.[item.id]),
  }))
  return result.facets ? { books, total: result.total, facets: result.facets } : { books, total: result.total }
}

/** 仅本地系列批量查询阅读记录；115 只访问本地索引，同人志使用条目自带进度。带内存 TTL 缓存、并发去重与 epoch 失效保护。 */
export async function loadShelfPage(input: ShelfPageInput): Promise<ShelfPageResult> {
  const cacheable = input.sort !== 'random'
  const key = pageKey(input)
  if (cacheable) {
    const cached = pageCache.get(key)
    if (cached && Date.now() - cached.at <= PAGE_TTL_MS) {
      setBounded(pageCache, key, cached, MAX_PAGE_CACHE)
      return cached.data
    }
    const inflight = pageInflight.get(key)
    if (inflight) return inflight
  }
  const epoch = cacheEpoch
  const promise = fetchShelfPageFresh(input)
    .then(data => {
      if (cacheable && epoch === cacheEpoch) {
        setBounded(pageCache, key, { data, at: Date.now() }, MAX_PAGE_CACHE)
      }
      return data
    })
    .finally(() => {
      if (cacheable && epoch === cacheEpoch) pageInflight.delete(key)
    })
  if (cacheable) pageInflight.set(key, promise)
  return promise
}

/** 后台预取书页元数据，静默吞掉错误以免干扰当前交互。 */
export function prefetchShelfPage(input: ShelfPageInput): void {
  if (input.sort === 'random') return
  void loadShelfPage(input).catch(() => {})
}

function readExploreSession(key: string): CacheEntry<ShelfBookData[]> | undefined {
  try {
    const raw = sessionStorage.getItem(EXPLORE_CACHE_PREFIX + key)
    if (!raw) return undefined
    const parsed = JSON.parse(raw) as CacheEntry<ShelfBookData[]>
    if (!parsed || !Array.isArray(parsed.data) || typeof parsed.at !== 'number') return undefined
    if (Date.now() - parsed.at > EXPLORE_SESSION_TTL_MS) {
      sessionStorage.removeItem(EXPLORE_CACHE_PREFIX + key)
      return undefined
    }
    return parsed
  } catch {
    return undefined
  }
}

function writeExploreSession(key: string, entry: CacheEntry<ShelfBookData[]>) {
  try {
    sessionStorage.setItem(EXPLORE_CACHE_PREFIX + key, JSON.stringify(entry))
  } catch {
    /* 隐私模式或配额满时忽略 */
  }
}

/** 同步读取探索推荐缓存（非随机排序同时支持内存与 sessionStorage），用于首帧无闪烁秒开。 */
export function peekExploreRecommendations(
  limit = 24,
  sort: ExploreSort = 'sortpoint',
): ShelfBookData[] | undefined {
  if (sort === 'random') return undefined
  const key = `${sort}:${limit}`
  const mem = exploreCache.get(key)
  if (mem && Date.now() - mem.at <= EXPLORE_MEM_TTL_MS) return mem.data
  const sess = readExploreSession(key)
  if (sess && sess.data.length) {
    exploreCache.set(key, sess)
    return sess.data
  }
  return undefined
}

async function attachExploreLocalMatches(books: ShelfBookData[]): Promise<void> {
  const queryItems = books
    .filter(book => Boolean(book.exploreComicId))
    .map(book => ({
      comic_id: book.exploreComicId!,
      title: book.title,
      authors: book.author && book.author !== '未知作者' ? book.author.split(' / ') : undefined,
    }))
  if (!queryItems.length) return
  const response = await exploreApi.match(queryItems).catch(() => null)
  if (!response || typeof response !== 'object') return
  const envelope = response as Record<string, unknown>
  const nested = envelope.matches
  const table = (nested && typeof nested === 'object' ? nested : envelope) as Record<
    string,
    ExploreMatchResult | null | undefined
  >
  books.forEach((book, index) => {
    const match = book.exploreComicId ? table[book.exploreComicId] : undefined
    if (match?.series) {
      book.matchedBy = match.matched_by
      const rawProgress = (match as { progress?: SeriesProgress | null }).progress
      const rawGapCount = (match as { gap_count?: number }).gap_count
      book.localMatch = {
        ...mapSeriesToShelfBook(match.series, index),
        ...(rawProgress ? { progress: seriesProgress(rawProgress) } : {}),
        ...(typeof rawGapCount === 'number' ? { gapCount: rawGapCount } : {}),
      }
    }
  })
}

/** 加载探索模块指定排序榜单（非随机排序带内存 + sessionStorage 双层缓存与并发去重）；列表请求失败时直接 reject，本地匹配失败则降级保留推荐列表。 */
export async function loadExploreRecommendations(
  limit = 24,
  sort: ExploreSort = 'sortpoint',
): Promise<ShelfBookData[]> {
  const cacheable = sort !== 'random'
  const key = `${sort}:${limit}`
  if (cacheable) {
    const mem = exploreCache.get(key)
    if (mem && Date.now() - mem.at <= EXPLORE_MEM_TTL_MS) return mem.data
    const sess = readExploreSession(key)
    if (sess && sess.data.length) {
      exploreCache.set(key, sess)
      return sess.data
    }
    const inflight = exploreInflight.get(key)
    if (inflight) return inflight
  }
  const epoch = cacheEpoch
  const promise = (async () => {
    const result = await exploreApi.list({ page: 1, sort })
    const items = [...(result.items ?? [])]
    // 若首页条数不足 limit 且存在下一页，再静默补拉一页真实推荐数据以铺满展台。
    if (items.length < limit && (result.total_pages ?? 1) > 1) {
      const next = await exploreApi.list({ page: 2, sort }).catch(() => null)
      if (next?.items?.length) items.push(...next.items)
    }
    const mapped = items.slice(0, limit).map(mapExploreComicToShelfBook)
    await attachExploreLocalMatches(mapped)
    if (cacheable && mapped.length && epoch === cacheEpoch) {
      const entry = { data: mapped, at: Date.now() }
      exploreCache.set(key, entry)
      writeExploreSession(key, entry)
    }
    return mapped
  })().finally(() => {
    if (cacheable && epoch === cacheEpoch) exploreInflight.delete(key)
  })
  if (cacheable) exploreInflight.set(key, promise)
  return promise
}

function mapLocalRecentEntry(entry: ReadingEntry, index: number): ShelfBookData {
  const seriesId = entry.series_id ?? entry.id
  const total = Math.max(1, entry.total || 1)
  const progress =
    typeof entry.progress === 'number'
      ? entry.progress
      : entry.finished
        ? 1
        : entry.page > 0
          ? Math.min(0.99, Math.max(0.01, entry.page / total))
          : undefined
  const stubSeries: MangaSeries = {
    id: seriesId,
    title: entry.series || entry.title,
    aliases: [],
    authors: [],
    circles: [],
    tags: [],
    status: '',
    cover_url: entry.cover,
    metadata_locked: false,
    item_count: entry.readable_count ?? 1,
    corrupt_count: 0,
    duplicate_count: 0,
    total_size: 0,
    reading_status: entry.finished ? 'completed' : 'reading',
    last_read_at: entry.updated,
    created_at: entry.updated,
    updated_at: entry.updated,
  }
  const base = mapSeriesToShelfBook(stubSeries, index)
  return {
    ...base,
    subtitle: entry.series && entry.title !== entry.series ? entry.title : undefined,
    volumeLabel: entry.finished
      ? entry.next_title
        ? `下一话：${entry.next_title}`
        : '已读完'
      : `读至 ${entry.page}/${entry.total} 页`,
    progress,
    lastReadAt: entry.updated,
    ...(entry.finished !== undefined ? { finished: entry.finished } : {}),
    ...(entry.next_item_id != null ? { nextVolumeId: entry.next_item_id } : {}),
    ...(entry.next_title ? { nextVolumeLabel: entry.next_title } : {}),
  }
}

function mapU115RecentEntry(entry: U115RecentEntry, index: number): ShelfBookData {
  const seriesId = entry.series_id ?? entry.id
  const updated = entry.last_read_at ?? entry.updated ?? 0
  const base = mapU115IndexToShelfBook(
    {
      id: seriesId,
      cover_url: entry.cover_url ?? null,
      root_cid: '',
      root_name: entry.root_name ?? '',
      folder_cid: entry.folder_cid ?? entry.cid ?? '',
      title: entry.series || entry.title,
      raw_name: entry.title,
      path: entry.path ?? '',
      author: entry.author ?? '',
      year: null,
      tags: [],
      book_count: entry.book_count ?? 1,
      picture_count: entry.picture_count ?? 0,
      total_size: 0,
      first_book_id: entry.first_book_id ?? entry.book_id ?? entry.id,
      first_book_cid: entry.first_book_cid ?? entry.cid ?? entry.folder_cid ?? '',
      bay_index: entry.bay_index,
      last_read_at: updated || null,
      updated_at: updated,
      indexed_at: updated,
    },
    index,
  )
  const total = Math.max(1, entry.total ?? 1)
  const progress =
    typeof entry.progress === 'number'
      ? entry.progress
      : entry.finished
        ? 1
        : entry.page && entry.page > 0
          ? Math.min(0.99, Math.max(0.01, entry.page / total))
          : undefined
  return {
    ...base,
    ...(progress !== undefined ? { progress } : {}),
    ...(entry.finished !== undefined ? { finished: entry.finished } : {}),
    ...(entry.next_item_id != null ? { nextVolumeId: entry.next_item_id } : {}),
    ...(entry.next_cid ? { nextVolumeCid: entry.next_cid } : {}),
    ...(entry.next_title ? { nextVolumeLabel: entry.next_title } : {}),
    ...(entry.finished
      ? { volumeLabel: entry.next_title ? `下一话：${entry.next_title}` : '已读完' }
      : entry.page && entry.total
        ? { volumeLabel: `读至 ${entry.page}/${entry.total} 页` }
        : {}),
  }
}

/** 加载各来源的真实最近阅读条目，带 TTL 内存缓存、并发去重与 epoch 失效保护。 */
export async function loadContinueBooks(source: ShelfSource): Promise<ShelfBookData[]> {
  const cached = continueCache.get(source)
  if (cached && Date.now() - cached.at <= CONTINUE_TTL_MS) return cached.data
  const inflight = continueInflight.get(source)
  if (inflight) return inflight

  const epoch = cacheEpoch
  const promise = (async () => {
    let books: ShelfBookData[]
    if (source === 'local') {
      const entries = await readerApi.recent({ limit: 24, include_next: true })
      books = (entries ?? []).map(mapLocalRecentEntry)
    } else if (source === '115') {
      const response = await mangaU115Api.getIndexRecent(24)
      const entries = Array.isArray(response)
        ? response
        : ((response as { items?: U115RecentEntry[] } | null)?.items ?? [])
      books = entries.map(mapU115RecentEntry)
    } else {
      const response = await doujinApi.recent(24)
      const items = Array.isArray(response)
        ? response
        : ((response as { items?: DoujinListItem[] } | null)?.items ?? [])
      books = mapDoujinItems(items)
    }
    if (epoch === cacheEpoch) continueCache.set(source, { data: books, at: Date.now() })
    return books
  })().finally(() => {
    if (epoch === cacheEpoch) continueInflight.delete(source)
  })
  continueInflight.set(source, promise)
  return promise
}

/** 批量向当前来源刷新置顶书目（按 ids），保持置顶顺序并剔除已不存在的条目。 */
export async function loadPinnedBooks(source: ShelfSource, pins: ShelfBookData[]): Promise<ShelfBookData[]> {
  const scoped = pins.filter(pin => pin.source === source && !pin.exploreComicId)
  if (!scoped.length) return []

  const ids = [
    ...new Set(
      scoped
        .map(pin => (source === 'doujin' ? pin.doujinId : pin.seriesId))
        .filter((id): id is number => typeof id === 'number' && Number.isSafeInteger(id) && id > 0),
    ),
  ]
  if (!ids.length) return []

  let fetched: ShelfBookData[]
  if (source === 'local') {
    const result = await mangaApi.listSeries({ page: 1, count: ids.length, ids: ids.join(',') })
    const progress: Record<number, SeriesProgress> = await readerApi
      .progress(result.items.map(item => item.id))
      .catch(() => ({}))
    fetched = result.items.map((item, index) => ({
      ...mapSeriesToShelfBook(item, index),
      progress: seriesProgress(progress?.[item.id]),
    }))
  } else if (source === '115') {
    const result = await mangaU115Api.listIndexSeries({ page: 1, count: ids.length, ids: ids.join(',') })
    fetched = result.items.map(mapU115IndexToShelfBook)
  } else {
    const result = await doujinApi.listItems(1, '', 'id', ids.length, ids)
    fetched = mapDoujinItems(result.items)
  }

  const byId = new Map(fetched.map(book => [book.id, book]))
  return scoped.flatMap(pin => {
    const match = byId.get(pin.id)
    return match ? [match] : []
  })
}

function mapSummaryToShelfVolume(item: SeriesVolumeSummary | U115IndexVolumeSummary): ShelfVolume {
  const fileName = 'file_name' in item ? item.file_name : undefined
  const label = item.label || item.number_label || item.title || item.name || fileName || `#${item.id ?? ''}`
  const number = item.number ?? item.volume_no ?? item.chapter_no ?? undefined
  const kind: ShelfVolume['kind'] = item.kind === 'volume' || item.kind === 'chapter' ? item.kind : 'other'
  const page = item.page
  const total = item.total ?? ('page_count' in item ? item.page_count : undefined)
  const progress =
    typeof item.progress === 'number'
      ? item.progress
      : item.finished
        ? 1
        : page && total
          ? Math.min(0.99, page / Math.max(1, total))
          : undefined
  const isCorrupt = 'is_corrupt' in item ? item.is_corrupt : undefined
  const isMissing = 'missing' in item ? item.missing : undefined
  const availability = 'availability' in item ? item.availability : undefined
  const issue =
    item.issue ??
    (isCorrupt
      ? 'corrupt'
      : isMissing
        ? 'missing'
        : availability && availability !== 'available'
          ? availability
          : undefined)
  const disabled = Boolean(
    item.disabled ?? item.gap ?? isCorrupt ?? isMissing ?? (availability && availability !== 'available'),
  )
  return {
    ...(item.id != null ? { id: item.id } : {}),
    ...(item.cid ? { cid: item.cid } : {}),
    label,
    ...(number != null ? { number } : {}),
    kind,
    ...(item.gap ? { gap: true } : {}),
    ...(disabled ? { disabled: true } : {}),
    ...(issue ? { issue } : {}),
    ...(page != null ? { page } : {}),
    ...(total != null ? { total } : {}),
    ...(item.finished != null ? { finished: item.finished } : {}),
    ...(progress != null ? { progress } : {}),
  }
}

function extractVolumesFromBatchEntry(
  entry:
    | {
        volumes?: (SeriesVolumeSummary | U115IndexVolumeSummary)[]
        items?: (SeriesVolumeSummary | U115IndexVolumeSummary)[]
        gaps?: { volumes?: string[]; chapters?: string[] }
      }
    | (SeriesVolumeSummary | U115IndexVolumeSummary)[]
    | undefined,
): ShelfVolume[] {
  if (!entry) return []
  const items = Array.isArray(entry) ? entry : (entry.volumes ?? entry.items ?? [])
  const volumes = items.map(mapSummaryToShelfVolume)
  if (!Array.isArray(entry) && entry.gaps) {
    for (const label of entry.gaps.volumes ?? []) {
      volumes.push({ label, kind: 'volume', gap: true, disabled: true })
    }
    for (const label of entry.gaps.chapters ?? []) {
      volumes.push({ label, kind: 'chapter', gap: true, disabled: true })
    }
  }
  return volumes
}

function unwrapBatchEntries<T>(response: unknown): Record<string, T> {
  if (!response || typeof response !== 'object') return {}
  const record = response as Record<string, unknown>
  if (record.items && typeof record.items === 'object' && !Array.isArray(record.items)) {
    return record.items as Record<string, T>
  }
  return record as Record<string, T>
}

function pickSelectedVolume(book: ShelfBookData, volumes: ShelfVolume[]): ShelfVolume | undefined {
  if (book.selectedVolume) return book.selectedVolume
  if (book.nextVolumeId != null) {
    const byNextId = volumes.find(vol => !vol.disabled && vol.id === book.nextVolumeId)
    if (byNextId) return byNextId
  }
  if (book.nextVolumeCid) {
    const byNextCid = volumes.find(vol => !vol.disabled && vol.cid === book.nextVolumeCid)
    if (byNextCid) return byNextCid
  }
  return volumes.find(vol => !vol.disabled && !vol.finished) ?? volumes.find(vol => !vol.disabled)
}

/** 批量补齐书目的真实卷话列表；本地走 volumesBatch，115 走 indexVolumesBatch，同人志直接派生单卷，绝不伪造卷册。 */
export async function hydrateShelfVolumes(books: ShelfBookData[]): Promise<ShelfBookData[]> {
  if (!books.length) return []

  const localIds = [
    ...new Set(
      books
        .filter(book => !book.exploreComicId && (book.source === 'local' || !book.source) && book.seriesId > 0)
        .map(book => book.seriesId),
    ),
  ]
  const cloudIds = [
    ...new Set(books.filter(book => book.source === '115' && book.seriesId > 0).map(book => book.seriesId)),
  ]

  const [localMap, cloudMap] = await Promise.all([
    localIds.length ? mangaApi.volumesBatch(localIds).catch(() => ({})) : Promise.resolve({}),
    cloudIds.length ? mangaU115Api.indexVolumesBatch(cloudIds).catch(() => ({})) : Promise.resolve({}),
  ])

  const localEntries = unwrapBatchEntries<
    | {
        volumes?: SeriesVolumeSummary[]
        items?: SeriesVolumeSummary[]
        gaps?: { volumes?: string[]; chapters?: string[] }
        gap_count?: number
      }
    | SeriesVolumeSummary[]
  >(localMap)
  const cloudEntries = unwrapBatchEntries<
    | {
        volumes?: U115IndexVolumeSummary[]
        items?: U115IndexVolumeSummary[]
        gaps?: { volumes?: string[]; chapters?: string[] }
      }
    | U115IndexVolumeSummary[]
  >(cloudMap)

  return books.map(book => {
    if (book.exploreComicId) return book
    if (book.source === 'doujin') {
      if (!book.doujinId) return book
      const vol: ShelfVolume = {
        id: book.doujinId,
        label: book.title,
        number: 1,
        kind: 'volume',
        ...(book.finished != null ? { finished: book.finished } : {}),
        ...(book.progress != null ? { progress: book.progress } : {}),
      }
      return { ...book, shelfVolumes: [vol], selectedVolume: book.selectedVolume ?? vol }
    }
    const raw =
      book.source === '115' ? cloudEntries[String(book.seriesId)] : localEntries[String(book.seriesId)]
    if (!raw) return book
    const volumes = extractVolumesFromBatchEntry(raw)
    if (!volumes.length) return { ...book, shelfVolumes: [] }
    return {
      ...book,
      shelfVolumes: volumes,
      selectedVolume: pickSelectedVolume(book, volumes),
    }
  })
}

/** 清理本会话书架目录缓存并推进 epoch，阻止过期 inflight 响应回填缓存。 */
export function clearShelfCatalogCache() {
  cacheEpoch += 1
  pageCache.clear()
  pageInflight.clear()
  authorsCache = undefined
  authorsInflight = undefined
  exploreCache.clear()
  exploreInflight.clear()
  continueCache.clear()
  continueInflight.clear()
}
