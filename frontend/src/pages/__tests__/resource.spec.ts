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
    expect(api.get).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})
