import { beforeEach, expect, it, vi } from 'vitest'
import api from '@/api'
import { clearShelfCatalogCache, loadAuthors, loadShelfPage } from '../catalog'

vi.mock('@/api', () => ({ default: { get: vi.fn() } }))
const get = vi.mocked(api.get)
const filters = { page: 3, query: '  星海  ', author: '', sort: 'updated' } as const
beforeEach(() => {
  clearShelfCatalogCache()
  get.mockReset()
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
