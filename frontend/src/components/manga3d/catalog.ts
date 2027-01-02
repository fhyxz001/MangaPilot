import { doujinApi } from '@/api/doujin'
import { exploreApi, mangaApi } from '@/api/manga'
import { readerApi, type SeriesProgress } from '@/api/mangaReader'
import { mangaU115Api } from '@/api/mangaU115'
import { exactTag, toWork } from '@/components/manga/doujin'
import type { ExploreSort } from './shelfState'
import {
  mapExploreComicToShelfBook,
  mapSeriesToShelfBook,
  mapU115IndexToShelfBook,
  mapWorkToShelfBook,
  type ShelfBookData,
  type ShelfSource,
} from './types'

/** 每次只构造一屏书衣，页码从 1 开始，搜索范围为当前来源的完整索引。 */
interface ShelfPageInput {
  source: ShelfSource
  page: number
  query: string
  author: string
  sort: 'updated' | 'title'
}

export const SHELF_PAGE_SIZE = 24
const readable = 'pages:>0'

const PAGE_TTL_MS = 60_000
const AUTHORS_TTL_MS = 5 * 60_000
const EXPLORE_MEM_TTL_MS = 10 * 60_000
const EXPLORE_SESSION_TTL_MS = 15 * 60_000
const MAX_PAGE_CACHE = 24
const EXPLORE_CACHE_PREFIX = 'mp-explore-cache-v1:'

interface CacheEntry<T> {
  data: T
  at: number
}

const pageCache = new Map<string, CacheEntry<{ books: ShelfBookData[]; total: number }>>()
const pageInflight = new Map<string, Promise<{ books: ShelfBookData[]; total: number }>>()
let authorsCache: CacheEntry<{ author: string; count: number }[]> | undefined
let authorsInflight: Promise<{ author: string; count: number }[]> | undefined
const exploreCache = new Map<string, CacheEntry<ShelfBookData[]>>()
const exploreInflight = new Map<string, Promise<ShelfBookData[]>>()

function pageKey(input: ShelfPageInput) {
  const page = Number.isSafeInteger(input.page) && input.page > 0 ? input.page : 1
  return `${input.source}|${page}|${input.sort}|${input.author}|${input.query.trim()}`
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
export function peekShelfPage(input: ShelfPageInput): { books: ShelfBookData[]; total: number } | undefined {
  const entry = pageCache.get(pageKey(input))
  if (!entry) return undefined
  if (Date.now() - entry.at > PAGE_TTL_MS) return undefined
  return entry.data
}

/** 作者筛选独立于翻页与关键词；带 TTL 内存缓存与并发请求去重。 */
export async function loadAuthors(): Promise<{ author: string; count: number }[]> {
  if (authorsCache && Date.now() - authorsCache.at <= AUTHORS_TTL_MS) {
    return authorsCache.data
  }
  if (!authorsInflight) {
    authorsInflight = doujinApi
      .authors(readable)
      .then(result => {
        authorsCache = { data: result.authors, at: Date.now() }
        return result.authors
      })
      .finally(() => {
        authorsInflight = undefined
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

async function fetchShelfPageFresh(input: ShelfPageInput): Promise<{ books: ShelfBookData[]; total: number }> {
  const page = Number.isSafeInteger(input.page) && input.page > 0 ? input.page : 1
  const offset = (page - 1) * SHELF_PAGE_SIZE
  const q = input.query.trim()
  if (input.source === 'doujin') {
    const predicate = [readable, input.author && exactTag('author', input.author), q].filter(Boolean).join(' ')
    const result = await doujinApi.listItems(
      page,
      predicate,
      input.sort === 'title' ? 'title' : 'created',
      SHELF_PAGE_SIZE,
    )
    const books = result.items.flatMap((item, index) => {
      const work = toWork(item)
      if (!work || work.is_corrupt || work.availability !== 'available' || !(work.page_count > 0)) return []
      const progress = work.finished ? 1 : work.page ? Math.min(0.99, work.page / work.page_count) : undefined
      return [{ ...mapWorkToShelfBook(work, offset + index), progress }]
    })
    return { books, total: result.total }
  }

  const params = {
    page,
    count: SHELF_PAGE_SIZE,
    q: q || undefined,
    sort: input.sort === 'title' ? 'title' : 'updated_at',
  }
  if (input.source === '115') {
    const result = await mangaU115Api.listIndexSeries(params)
    return {
      books: result.items.map((item, index) => mapU115IndexToShelfBook(item, offset + index)),
      total: result.total,
    }
  }

  const result = await mangaApi.listSeries(params)
  const progress: Record<number, SeriesProgress> = await readerApi
    .progress(result.items.map(item => item.id))
    .catch(() => ({}))
  const books = result.items.map((item, index) => ({
    ...mapSeriesToShelfBook(item, offset + index),
    progress: seriesProgress(progress?.[item.id]),
  }))
  return { books, total: result.total }
}

/** 仅本地系列批量查询阅读记录；115 只访问本地索引，同人志使用条目自带进度。带内存 TTL 缓存与并发去重。 */
export async function loadShelfPage(input: ShelfPageInput): Promise<{ books: ShelfBookData[]; total: number }> {
  const key = pageKey(input)
  const cached = pageCache.get(key)
  if (cached && Date.now() - cached.at <= PAGE_TTL_MS) {
    // 命中 LRU 移至队尾
    setBounded(pageCache, key, cached, MAX_PAGE_CACHE)
    return cached.data
  }
  let promise = pageInflight.get(key)
  if (!promise) {
    promise = fetchShelfPageFresh(input)
      .then(data => {
        setBounded(pageCache, key, { data, at: Date.now() }, MAX_PAGE_CACHE)
        return data
      })
      .finally(() => {
        pageInflight.delete(key)
      })
    pageInflight.set(key, promise)
  }
  return promise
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

/** 加载探索模块指定排序榜单（非随机排序带内存 + sessionStorage 双层缓存与并发去重）；失败时返回空数组而不制造假数据。 */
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
  }
  let promise = cacheable ? exploreInflight.get(key) : undefined
  if (!promise) {
    promise = (async () => {
      try {
        const result = await exploreApi.list({ page: 1, sort })
        const items = [...(result.items ?? [])]
        // 若首页条数不足 limit 且存在下一页，再静默补拉一页真实推荐数据以铺满展台。
        if (items.length < limit && (result.total_pages ?? 1) > 1) {
          const next = await exploreApi.list({ page: 2, sort }).catch(() => null)
          if (next?.items?.length) items.push(...next.items)
        }
        const mapped = items.slice(0, limit).map(mapExploreComicToShelfBook)
        if (cacheable && mapped.length) {
          const entry = { data: mapped, at: Date.now() }
          exploreCache.set(key, entry)
          writeExploreSession(key, entry)
        }
        return mapped
      } catch {
        return []
      } finally {
        if (cacheable) exploreInflight.delete(key)
      }
    })()
    if (cacheable) exploreInflight.set(key, promise)
  }
  return promise
}

/** 清理本会话书架目录缓存（如在书库扫描/刮削变更后主动刷新）。 */
export function clearShelfCatalogCache() {
  pageCache.clear()
  authorsCache = undefined
  exploreCache.clear()
}
