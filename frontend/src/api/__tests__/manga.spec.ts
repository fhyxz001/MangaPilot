import { expect, it, vi } from 'vitest'
import api from '@/api'
import { compareMetadata, mangaApi, metadataPageId } from '../manga'

vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

it('按跨源置信度排序，同分优先 Bangumi，外链使用来源页面编号', () => {
  const candidates = [
    { source: 'mangadex', confidence: 0.4 },
    { source: 'kitsu', confidence: 1 },
    { source: 'bangumi', confidence: 1 },
  ]
  expect(candidates.sort(compareMetadata).map(item => item.source)).toEqual(['bangumi', 'kitsu', 'mangadex'])
  expect(metadataPageId('mangaupdates', '36')).toBe('0000010')
  expect(metadataPageId('kitsu', '36')).toBe('36')
})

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
