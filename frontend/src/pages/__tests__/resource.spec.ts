import { flushPromises, shallowMount } from '@vue/test-utils'
import { nextTick, reactive } from 'vue'
import { beforeEach, expect, it, vi } from 'vitest'
import { useRoute, useRouter } from 'vue-router'
import api from '@/api'
import { mangaApi } from '@/api/manga'
import Resource from '../resource.vue'

vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
vi.mock('@/api/manga', async importOriginal => {
  const actual = await importOriginal<typeof import('@/api/manga')>()
  return {
    ...actual,
    mangaApi: {
      ...actual.mangaApi,
      searchMetadata: vi.fn(),
      getBangumiSubject: vi.fn(),
    },
  }
})
vi.mock('vue-router', () => ({ useRoute: vi.fn(), useRouter: vi.fn() }))

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockReset().mockResolvedValue([])
  vi.mocked(api.post).mockResolvedValue([])
  vi.mocked(mangaApi.searchMetadata).mockResolvedValue({ candidates: [], errors: {} })
})

it('从探索详情切换关键词后重新搜索，而不是保留上一次结果', async () => {
  const route = reactive({ path: '/resource', query: { keyword: '漫画一' } as Record<string, string> })
  const router = { push: vi.fn(), replace: vi.fn() }
  vi.mocked(useRoute).mockReturnValue(route as never)
  vi.mocked(useRouter).mockReturnValue(router as never)

  const wrapper = shallowMount(Resource, {
    global: {
      renderStubDefaultSlot: true,
      stubs: { VTextField: true, VSelect: true, VBtn: true, VCard: true, VChip: true },
    },
  })

  try {
    await flushPromises()
    expect(mangaApi.searchMetadata).toHaveBeenCalledWith('漫画一', 12, undefined, 'bangumi')

    route.query.keyword = '漫画二'
    await nextTick()
    await flushPromises()

    expect(mangaApi.searchMetadata).toHaveBeenCalledWith('漫画二', 12, undefined, 'bangumi')
    expect(api.get).toHaveBeenCalledWith(
      'search/title',
      expect.objectContaining({ params: { keyword: '漫画二', page: 0 } }),
    )
    expect(api.get).not.toHaveBeenCalledWith('manga/suwayomi/sources', expect.anything())
  } finally {
    wrapper.unmount()
  }
})

function mountSearch() {
  const route = reactive({ path: '/resource', query: { keyword: '星海' } })
  vi.mocked(useRoute).mockReturnValue(route as never)
  vi.mocked(useRouter).mockReturnValue({ replace: vi.fn() } as never)
  const wrapper = shallowMount(Resource, {
    global: {
      renderStubDefaultSlot: true,
      stubs: { VTextField: true, VSelect: true, VBtn: true, VCard: true, VChip: true },
    },
  })
  return { wrapper, route }
}

const siteResult = [{ torrent_info: { site_name: '漫画站', title: '星海 Vol.01.cbz', size: 20 } }]

it('站点先返回，慢扩展和失败扩展不阻塞；在线漫画按扩展去重且不参与站点查重', async () => {
  let release!: (data: unknown) => void
  const slow = new Promise(resolve => {
    release = resolve
  })
  vi.mocked(api.get).mockImplementation(async (path, config) => {
    if (path === 'search/title') return siteResult
    if (path === 'manga/suwayomi/settings') return { enabled: true, base_url: 'http://suwayomi.local' }
    if (path === 'manga/suwayomi/sources')
      return [
        { id: '1', name: '甲源' },
        { id: '2', name: '乙源' },
      ]
    if (config?.params.source_id === '2') throw new Error('扩展未连接')
    return slow
  })
  const { wrapper } = mountSearch()
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('星海 Vol.01.cbz')
    expect(wrapper.text()).toContain('漫画站')
    expect(api.get).toHaveBeenCalledWith(
      'manga/suwayomi/search',
      expect.objectContaining({
        params: { q: '星海', source_id: '1', mode: 'search', page: 1 },
        feedback: 'silent',
        skipConnectionTracking: true,
      }),
    )
    release({
      items: [
        { id: 1, title: '星海在线' },
        { id: 1, title: '星海在线' },
      ],
    })
    await flushPromises()
    expect(wrapper.text()).not.toContain('星海在线')
    await wrapper.findAll('.result-tabs button')[1].trigger('click')
    expect(wrapper.text()).toContain('甲源')
    expect(wrapper.text().match(/星海在线/g)).toHaveLength(1)
    expect(api.post).toHaveBeenCalledTimes(1)
    expect(api.post).toHaveBeenCalledWith(
      'manga/updates/check',
      { resources: [{ title: '星海 Vol.01.cbz', magnet: '' }] },
      expect.anything(),
    )
  } finally {
    wrapper.unmount()
  }
})

it('站点资源可按做种和大小排序，切换分类后保留排序，新搜索恢复默认', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'search/title'
      ? [
          { torrent_info: { title: '甲', seeders: 1, size: 20 } },
          { torrent_info: { title: '乙', seeders: 4, size: 10 } },
        ]
      : [],
  )
  const { wrapper, route } = mountSearch()
  try {
    await flushPromises()
    const first = () => wrapper.get('article h3').text()
    expect(first()).toBe('甲')
    await wrapper.get('select').setValue('seeders')
    expect(first()).toBe('乙')
    const tabs = wrapper.findAll('.result-tabs button')
    await tabs[2].trigger('click')
    expect(wrapper.find('article').exists()).toBe(false)
    await tabs[0].trigger('click')
    expect(first()).toBe('乙')
    await wrapper.get('select').setValue('size')
    expect(first()).toBe('甲')
    route.query.keyword = '森林'
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe('default')
  } finally {
    wrapper.unmount()
  }
})

it('Suwayomi 连接失败时站点资源仍然可见且不显示连接异常', async () => {
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'search/title') return siteResult
    throw new Error('Suwayomi 连接失败')
  })
  const { wrapper } = mountSearch()
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('星海 Vol.01.cbz')
    expect(wrapper.text()).not.toContain('连接失败')
  } finally {
    wrapper.unmount()
  }
})

it('切换关键词后忽略上一轮在线结果，站点无命中仍显示新漫画', async () => {
  let release!: (data: unknown) => void
  const old = new Promise(resolve => {
    release = resolve
  })
  vi.mocked(api.get).mockImplementation(async (path, config) => {
    if (path === 'search/title') return []
    if (path === 'manga/suwayomi/settings') return { enabled: true, base_url: 'http://suwayomi.local' }
    if (path === 'manga/suwayomi/sources') return [{ id: '1', name: '甲源' }]
    return config?.params.q === '星海' ? old : { items: [{ id: 2, title: '新的结果' }] }
  })
  const { wrapper, route } = mountSearch()
  try {
    await flushPromises()
    route.query.keyword = '森林'
    await flushPromises()
    release({ items: [{ id: 1, title: '旧的结果' }] })
    await flushPromises()
    expect(wrapper.text()).toContain('新的结果')
    expect(wrapper.text()).not.toContain('旧的结果')
  } finally {
    wrapper.unmount()
  }
})
