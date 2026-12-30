import { expect, it, vi } from 'vitest'
import api from '@/api'
import { mangaApi } from '../manga'

vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

it('保留中文查询、分页和排序参数，分离扫描与刮削状态请求', async () => {
  const params = { q: '羽毛%', page: 2, count: 24, sort: 'title' }
  await mangaApi.listSeries(params)
  expect(api.get).toHaveBeenCalledWith('manga/series', { params })
  await mangaApi.getScanStatus()
  await mangaApi.getScrapeStatus()
  expect(vi.mocked(api.get).mock.calls.map(([path]) => path)).toEqual([
    'manga/series',
    'manga/scan/status',
    'manga/metadata/scrape/status',
  ])
})

it('重检和强制副本是不同指令', async () => {
  await mangaApi.runIngest({ source_path: '/books/test.zip', force: true, create_copy: false })
  expect(api.post).toHaveBeenCalledWith(
    'manga/ingest/run',
    expect.objectContaining({ force: true, create_copy: false }),
    expect.anything(),
  )
})
