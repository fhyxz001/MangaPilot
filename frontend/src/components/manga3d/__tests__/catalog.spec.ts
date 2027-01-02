import { beforeEach, describe, expect, it, vi } from 'vitest'
import api from '@/api'
import {
  clearShelfCatalogCache,
  hydrateShelfVolumes,
  loadAuthors,
  loadContinueBooks,
  loadExploreRecommendations,
  loadPinnedBooks,
  loadShelfPage,
  peekShelfPage,
  prefetchShelfPage,
} from '../catalog'
import type { ShelfBookData } from '../types'

vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
const get = vi.mocked(api.get)
const post = vi.mocked(api.post)
const filters = { page: 3, query: '  星海  ', author: '', sort: 'updated' } as const

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

beforeEach(() => {
  clearShelfCatalogCache()
  sessionStorage.clear()
  get.mockReset()
  post.mockReset()
})

it('在本地索引搜索第 49 部之后的系列，仅批量查询该页的阅读进度', async () => {
  get
    .mockResolvedValueOnce({
      items: [
        { id: 9, title: '星海' },
        { id: 11, title: '星海Ⅱ' },
        { id: 12, title: '星海Ⅲ' },
      ],
      total: 52,
    })
    .mockResolvedValueOnce({
      9: { readable_count: 2, finished_count: 1, volumes: [{ finished: true }, { page: 3, total: 6 }] },
      11: { readable_count: 1, finished_count: 1, volumes: [{ finished: true }] },
      12: { readable_count: 1, finished_count: 0, volumes: [] },
    })
  const result = await loadShelfPage({ ...filters, source: 'local' })
  expect(get).toHaveBeenCalledTimes(2)
  expect(get).toHaveBeenNthCalledWith(
    1,
    'manga/series',
    expect.objectContaining({ params: { page: 3, count: 24, q: '星海', sort: 'updated_at' } }),
  )
  expect(get).toHaveBeenNthCalledWith(
    2,
    'manga/reader/progress',
    expect.objectContaining({ params: { ids: '9,11,12' } }),
  )
  expect(result.total).toBe(52)
  expect(result.books.map(book => book.progress)).toEqual([0.75, 1, undefined])
  expect(await loadShelfPage({ ...filters, source: 'local' })).toEqual(result)
  expect(get).toHaveBeenCalledTimes(2)
})

it('进度接口异常不影响展示，空页无需查询进度', async () => {
  get
    .mockResolvedValueOnce({ items: [{ id: 1, title: '星海' }], total: 49 })
    .mockRejectedValueOnce(new Error('timeout'))
  const result = await loadShelfPage({ ...filters, source: 'local' })
  expect(result.books[0].title).toBe('星海')
  expect(result.books[0].progress).toBeUndefined()
  get.mockResolvedValueOnce({ items: [], total: 0 })
  expect(await loadShelfPage({ ...filters, source: 'local', page: 4 })).toEqual({ books: [], total: 0 })
  expect(get).toHaveBeenCalledTimes(3)
})

it('115 按标题排序且只读本地索引，保留直读参数', async () => {
  get.mockResolvedValueOnce({ items: [{ id: 3, title: '星海', first_book_id: 25, folder_cid: '8' }], total: 49 })
  const result = await loadShelfPage({ ...filters, source: '115', sort: 'title' })
  expect(get).toHaveBeenCalledTimes(1)
  expect(get).toHaveBeenCalledWith(
    'manga/115/index/series',
    expect.objectContaining({ params: { page: 3, count: 24, q: '星海', sort: 'title' } }),
  )
  expect(result.books[0]).toMatchObject({ cloudBookId: 25, cloudCid: '8', source: '115' })
})

it('同人志搜索合并作者精确匹配，过滤不可读文件，保持全局编号和索引总数', async () => {
  const work = { file_path: '/doujin/甲/星海.cbz', availability: 'available', page_count: 12, page: 3 }
  const authors = [{ author: '小 王', count: 60 }]
  get.mockResolvedValueOnce({ authors }).mockResolvedValueOnce({
    items: [
      { ...work, id: 1 },
      { ...work, id: 2, is_corrupt: true },
      { ...work, id: 3, availability: 'missing' },
      { ...work, id: 4, finished: true },
    ],
    total: 60,
  })
  expect(await loadAuthors()).toEqual(authors)
  expect(get).toHaveBeenNthCalledWith(1, 'doujin/authors', { params: { q: 'pages:>0' } })
  const result = await loadShelfPage({ ...filters, source: 'doujin', author: '小 王' })
  expect(get).toHaveBeenNthCalledWith(2, 'doujin/items', {
    params: { page: 3, count: 24, sort: 'created', q: 'pages:>0 author:"小 王"$ 星海' },
  })
  expect(result.total).toBe(60)
  expect(result.books.map(book => [book.doujinId, book.volumeNumber, book.progress])).toEqual([
    [1, '49', 0.25],
    [4, '52', 1],
  ])
})

it('支持筛选、分类、规则、facets 并隔离缓存键，random 排序不复用缓存', async () => {
  const facets = {
    bays: [3, 2, 1, 0] as [number, number, number, number],
    unscraped: 1,
    reading: 2,
    completed: 1,
    unread: 4,
    favorite: 1,
    has_updates: 0,
    has_gaps: 1,
  }
  get
    .mockResolvedValueOnce({
      items: [{ id: 1, title: '甲', reading_status: 'completed', favorite: true, gap_count: 2, bay_index: 2 }],
      total: 1,
      facets,
    })
    .mockResolvedValueOnce({})
  const input = {
    source: 'local' as const,
    page: 1,
    query: '',
    author: '',
    sort: 'last_read' as const,
    filter: 'reading' as const,
    category: 2,
    rules: ['恋爱', '绅士', '悬疑', '奇幻'],
    defaultBay: 1,
    withFacets: true,
  }
  const result = await loadShelfPage(input)
  expect(get).toHaveBeenNthCalledWith(
    1,
    'manga/series',
    expect.objectContaining({
      params: {
        page: 1,
        count: 24,
        q: undefined,
        sort: 'last_read',
        filter: 'reading',
        category: 2,
        rules: JSON.stringify(input.rules),
        default_bay: 1,
        with_facets: true,
      },
    }),
  )
  expect(result.facets).toEqual(facets)
  expect(result.books[0]).toMatchObject({ finished: true, favorite: true, gapCount: 2, bayIndex: 2 })
  expect(peekShelfPage(input)).toEqual(result)
  expect(peekShelfPage({ ...input, category: 3 })).toBeUndefined()
  expect(peekShelfPage({ ...input, withFacets: false })).toBeUndefined()

  get
    .mockResolvedValueOnce({ items: [{ id: 2, title: '乙' }], total: 1 })
    .mockResolvedValueOnce({})
    .mockResolvedValueOnce({ items: [{ id: 3, title: '丙' }], total: 1 })
    .mockResolvedValueOnce({})
  await loadShelfPage({ ...filters, source: 'local', sort: 'random' })
  await loadShelfPage({ ...filters, source: 'local', sort: 'random' })
  expect(get).toHaveBeenCalledTimes(6)
})

it('prefetchShelfPage 预热缓存且静默忽略失败', async () => {
  get.mockResolvedValueOnce({ items: [], total: 0 })
  prefetchShelfPage({ ...filters, source: '115', page: 2 })
  await Promise.resolve()
  await Promise.resolve()
  expect(peekShelfPage({ ...filters, source: '115', page: 2 })).toEqual({ books: [], total: 0 })

  get.mockRejectedValueOnce(new Error('offline'))
  expect(() => prefetchShelfPage({ ...filters, source: '115', page: 5 })).not.toThrow()
  await Promise.resolve()
})

it('clearShelfCatalogCache 推进 epoch，旧 inflight 响应不得回填缓存或覆盖新请求', async () => {
  const stalePage = deferred<{ items: { id: number; title: string }[]; total: number }>()
  const freshPage = deferred<{ items: { id: number; title: string }[]; total: number }>()
  const staleAuthors = deferred<{ authors: { author: string; count: number }[] }>()
  const staleExplore = deferred<{ items: { comic_id: string; title: string; authors: string[]; cover_url: string; last_update: string; score: null; status: string; language: string }[]; total_pages: number }>()
  const staleContinue = deferred<{ id: number; title: string; series: string | null; total: number; page: number; updated: number; cover: string | null }[]>()

  get
    .mockReturnValueOnce(stalePage.promise)
    .mockReturnValueOnce(staleAuthors.promise)
    .mockReturnValueOnce(staleExplore.promise)
    .mockReturnValueOnce(staleContinue.promise)
    .mockReturnValueOnce(freshPage.promise)
  post.mockResolvedValueOnce({})

  const pageInput = { source: '115' as const, page: 1, query: '', author: '', sort: 'updated' as const }
  const pOld = loadShelfPage(pageInput)
  const aOld = loadAuthors()
  const eOld = loadExploreRecommendations(12, 'score')
  const cOld = loadContinueBooks('local')

  clearShelfCatalogCache()

  const pNew = loadShelfPage(pageInput)
  stalePage.resolve({ items: [{ id: 1, title: '旧数据' }], total: 1 })
  staleAuthors.resolve({ authors: [{ author: '旧作者', count: 1 }] })
  staleExplore.resolve({
    items: [{ comic_id: 'c1', title: '旧推荐', authors: [], cover_url: '', last_update: '', score: null, status: '', language: '' }],
    total_pages: 1,
  })
  staleContinue.resolve([{ id: 1, title: '旧进度', series: null, total: 10, page: 2, updated: 100, cover: null }])
  await Promise.all([pOld, aOld, eOld, cOld])

  expect(peekShelfPage(pageInput)).toBeUndefined()
  expect(sessionStorage.getItem('mp-explore-cache-v1:score:12')).toBeNull()

  freshPage.resolve({ items: [{ id: 2, title: '新数据' }], total: 1 })
  expect((await pNew).books[0].title).toBe('新数据')
  expect(peekShelfPage(pageInput)?.books[0].title).toBe('新数据')

  // 作者与继续阅读缓存同样未被旧响应污染
  get.mockResolvedValueOnce({ authors: [{ author: '新作者', count: 2 }] })
  get.mockResolvedValueOnce([{ id: 2, title: '新进度', series: null, total: 10, page: 5, updated: 200, cover: null }])
  expect(await loadAuthors()).toEqual([{ author: '新作者', count: 2 }])
  expect((await loadContinueBooks('local'))[0].title).toBe('新进度')
})

describe('loadExploreRecommendations', () => {
  it('列表接口失败时必须 reject 且不写入缓存', async () => {
    get.mockRejectedValueOnce(new Error('503'))
    await expect(loadExploreRecommendations(12, 'sortpoint')).rejects.toThrow('503')
    expect(sessionStorage.getItem('mp-explore-cache-v1:sortpoint:12')).toBeNull()
  })

  it('成功后通过 exploreApi.match 回填 localMatch，匹配失败仍保留推荐列表', async () => {
    get.mockResolvedValueOnce({
      items: [
        {
          comic_id: 'ex-1',
          title: '星海',
          authors: ['张三'],
          cover_url: 'https://img/1.jpg',
          last_update: '2026-01-01',
          score: 8.5,
          status: '连载',
          language: '中文',
        },
      ],
      total_pages: 1,
    })
    post.mockResolvedValueOnce({
      'ex-1': {
        comic_id: 'ex-1',
        matched_by: 'title',
        series: { id: 9, title: '星海', item_count: 4 },
      },
    })
    const matched = await loadExploreRecommendations(12, 'sortpoint')
    expect(post).toHaveBeenCalledWith(
      'manga/explore/match',
      { items: [{ comic_id: 'ex-1', title: '星海', authors: ['张三'] }] },
      { feedback: 'silent' },
    )
    expect(matched[0].matchedBy).toBe('title')
    expect(matched[0].localMatch).toMatchObject({ id: 'series-9', seriesId: 9, title: '星海' })

    clearShelfCatalogCache()
    sessionStorage.clear()
    get.mockResolvedValueOnce({
      items: [
        {
          comic_id: 'ex-2',
          title: '风岚',
          authors: [],
          cover_url: '',
          last_update: '',
          score: null,
          status: '',
          language: '',
        },
      ],
      total_pages: 1,
    })
    post.mockRejectedValueOnce(new Error('match failed'))
    const fallback = await loadExploreRecommendations(12, 'score')
    expect(fallback).toHaveLength(1)
    expect(fallback[0].localMatch).toBeUndefined()
  })
})

it('loadContinueBooks 分别调用三种来源的真实 recent 接口并映射进度与下一话', async () => {
  get.mockResolvedValueOnce([
    {
      id: 101,
      series_id: 9,
      series: '星海',
      title: '第 1 卷',
      total: 20,
      page: 20,
      updated: 1700000000,
      cover: '/api/v1/cover/9',
      finished: true,
      next_item_id: 102,
      next_title: '第 2 卷',
    },
  ])
  const local = await loadContinueBooks('local')
  expect(get).toHaveBeenNthCalledWith(
    1,
    'manga/reader/recent',
    expect.objectContaining({ params: { limit: 24, include_next: true } }),
  )
  expect(local[0]).toMatchObject({
    id: 'series-9',
    seriesId: 9,
    progress: 1,
    finished: true,
    nextVolumeId: 102,
    nextVolumeLabel: '第 2 卷',
    lastReadAt: 1700000000,
  })

  get.mockResolvedValueOnce({
    items: [
      {
        id: 5,
        series_id: 5,
        title: '云端星海',
        cid: 'cid-1',
        page: 4,
        total: 10,
        updated: 1700000100,
        next_cid: 'cid-2',
        next_title: '第 2 话',
      },
    ],
  })
  const cloud = await loadContinueBooks('115')
  expect(get).toHaveBeenNthCalledWith(2, 'manga/115/index/recent', expect.objectContaining({ params: { limit: 24 } }))
  expect(cloud[0]).toMatchObject({
    id: 'u115-5',
    source: '115',
    progress: 0.4,
    nextVolumeCid: 'cid-2',
    nextVolumeLabel: '第 2 话',
  })

  get.mockResolvedValueOnce([
    {
      id: 7,
      file_path: '/doujin/甲/夜航.cbz',
      availability: 'available',
      page_count: 10,
      page: 3,
      last_read_at: 1700000200,
    },
  ])
  const doujin = await loadContinueBooks('doujin')
  expect(get).toHaveBeenNthCalledWith(3, 'doujin/recent', expect.objectContaining({ params: { limit: 24 } }))
  expect(doujin[0]).toMatchObject({ id: 'doujin-7', source: 'doujin', progress: 0.3, lastReadAt: 1700000200 })
})

it('loadPinnedBooks 批量刷新置顶条目，保持顺序并移除已失效条目', async () => {
  const base = {
    seriesId: 1,
    title: '',
    volumeLabel: '',
    volumeNumber: '01',
    author: '',
    publisher: '',
    summary: '',
    accent: '',
    secondaryAccent: '',
    bgPrimary: '',
    bgSecondary: '',
    artKind: 'eclipse',
  } as ShelfBookData
  const pins: ShelfBookData[] = [
    { ...base, id: 'series-2', seriesId: 2, source: 'local' },
    { ...base, id: 'series-99', seriesId: 99, source: 'local' },
    { ...base, id: 'series-1', seriesId: 1, source: 'local' },
    { ...base, id: 'u115-3', seriesId: 3, source: '115' },
  ]
  get
    .mockResolvedValueOnce({
      items: [
        { id: 1, title: '一' },
        { id: 2, title: '二' },
      ],
      total: 2,
    })
    .mockResolvedValueOnce({ 1: { readable_count: 1, finished_count: 1, volumes: [{ finished: true }] } })

  const refreshed = await loadPinnedBooks('local', pins)
  expect(get).toHaveBeenNthCalledWith(
    1,
    'manga/series',
    expect.objectContaining({ params: { page: 1, count: 3, ids: '2,99,1' } }),
  )
  expect(refreshed.map(book => [book.id, book.title, book.progress])).toEqual([
    ['series-2', '二', undefined],
    ['series-1', '一', 1],
  ])

  get.mockResolvedValueOnce({ items: [{ id: 3, title: '云三', first_book_id: 30, folder_cid: 'c3' }], total: 1 })
  const cloudPins = await loadPinnedBooks('115', pins)
  expect(get).toHaveBeenNthCalledWith(
    3,
    'manga/115/index/series',
    expect.objectContaining({ params: { page: 1, count: 1, ids: '3' } }),
  )
  expect(cloudPins.map(book => book.id)).toEqual(['u115-3'])

  get.mockResolvedValueOnce({
    items: [{ id: 8, file_path: '/doujin/乙/花.cbz', availability: 'available', page_count: 20 }],
    total: 1,
  })
  const doujinPins = await loadPinnedBooks('doujin', [{ ...base, id: 'doujin-8', doujinId: 8, source: 'doujin' }])
  expect(get).toHaveBeenNthCalledWith(4, 'doujin/items', {
    params: { page: 1, count: 1, q: '', sort: 'id', ids: '8' },
  })
  expect(doujinPins.map(book => book.id)).toEqual(['doujin-8'])
})

it('hydrateShelfVolumes 批量加载真实卷话与服务端缺卷，同人志派生单卷且不发起请求', async () => {
  const base = {
    seriesId: 1,
    title: '星海',
    volumeLabel: '',
    volumeNumber: '01',
    author: '',
    publisher: '',
    summary: '',
    accent: '',
    secondaryAccent: '',
    bgPrimary: '',
    bgSecondary: '',
    artKind: 'eclipse',
  } as ShelfBookData

  post
    .mockResolvedValueOnce({
      items: {
        '1': {
          volumes: [
            { id: 11, label: '第 1 卷', kind: 'volume', number: 1, finished: true },
            { id: 12, label: '第 2 卷', kind: 'volume', number: 2, page: 5, total: 10 },
            { label: '第 3 卷', kind: 'volume', gap: true, disabled: true },
          ],
          gap_count: 1,
        },
      },
    })
    .mockResolvedValueOnce({
      items: {
        '4': {
          volumes: [{ id: 41, cid: 'cid-41', title: '上卷', kind: 'volume', page: 2, total: 8 }],
          gap_count: 0,
        },
      },
    })

  const hydrated = await hydrateShelfVolumes([
    { ...base, id: 'series-1', seriesId: 1, source: 'local' },
    { ...base, id: 'u115-4', seriesId: 4, source: '115' },
    { ...base, id: 'doujin-7', seriesId: 0, doujinId: 7, source: 'doujin', title: '夜航', progress: 0.5 },
  ])

  expect(post).toHaveBeenNthCalledWith(1, 'manga/series/volumes-batch', { ids: [1] }, { feedback: 'silent' })
  expect(post).toHaveBeenNthCalledWith(2, 'manga/115/index/volumes-batch', { ids: [4] }, { feedback: 'silent', timeout: 45000 })
  expect(hydrated[0].shelfVolumes).toEqual([
    { id: 11, label: '第 1 卷', number: 1, kind: 'volume', finished: true, progress: 1 },
    { id: 12, label: '第 2 卷', number: 2, kind: 'volume', page: 5, total: 10, progress: 0.5 },
    { label: '第 3 卷', kind: 'volume', gap: true, disabled: true },
  ])
  expect(hydrated[0].selectedVolume?.id).toBe(12)
  expect(hydrated[1].shelfVolumes).toEqual([
    { id: 41, cid: 'cid-41', label: '上卷', kind: 'volume', page: 2, total: 8, progress: 0.25 },
  ])
  expect(hydrated[2].shelfVolumes).toEqual([
    { id: 7, label: '夜航', number: 1, kind: 'volume', progress: 0.5 },
  ])
})
