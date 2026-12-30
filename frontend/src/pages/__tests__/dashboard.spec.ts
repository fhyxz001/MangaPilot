import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { mangaApi, type MangaSeries } from '@/api/manga'
import Dashboard from '../dashboard.vue'

const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/utils/loadingStateManager', () => ({ globalLoadingStateManager: { setLoadingState: vi.fn() } }))
vi.mock('@/api/manga', () => ({ mangaApi: { listSeries: vi.fn(), getSeriesDetail: vi.fn() } }))

function mountDashboard() {
  const wrapper = shallowMount(Dashboard, {
    global: {
      renderStubDefaultSlot: true,
      stubs: {
        teleport: true,
        MangaDashboardView: {
          name: 'MangaDashboardView',
          template: '<button @click="$emit(\'shelf\')">3D 书架</button>',
        },
        MangaShelf3D: { name: 'MangaShelf3D', props: ['books'], template: '<div />' },
      },
    },
  })
  return wrapper
}

it('空书库显示扫描引导，不挂载 3D 场景并可返回看板', async () => {
  vi.mocked(mangaApi.listSeries).mockResolvedValueOnce({ items: [], page: 1, count: 24, total: 0 })
  const wrapper = mountDashboard()
  try {
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('书架暂无漫画')
    expect(wrapper.findComponent({ name: 'MangaShelf3D' }).exists()).toBe(false)
    await wrapper.getComponent({ name: 'VBtn' }).trigger('click')
    expect(wrapper.text()).toContain('3D 书架')
  } finally {
    wrapper.unmount()
  }
})

it('加载失败后可重试，仅一部漫画也只展示该系列并跳转到实际详情', async () => {
  const series = { id: 38, title: '测试系列', item_count: 2 } as MangaSeries
  vi.mocked(mangaApi.listSeries)
    .mockRejectedValueOnce(new Error('离线'))
    .mockResolvedValueOnce({ items: [series], page: 1, count: 24, total: 1 })
  vi.mocked(mangaApi.getSeriesDetail).mockResolvedValueOnce({
    series,
    items: [{ id: 99, missing: false, is_corrupt: false, availability: 'available' }] as never,
    gaps: { volumes: [], chapters: [] },
  })
  const wrapper = mountDashboard()
  try {
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('书架加载失败')
    await wrapper
      .findAllComponents({ name: 'VBtn' })
      .find(btn => btn.text() === '重试')!
      .trigger('click')
    await flushPromises()
    const shelf = wrapper.getComponent({ name: 'MangaShelf3D' })
    expect(shelf.props('books')).toEqual([expect.objectContaining({ seriesId: 38, title: '测试系列' })])
    shelf.vm.$emit('select', shelf.props('books')[0])
    await flushPromises()
    expect(push).toHaveBeenCalledWith({ path: '/manga/reader', query: { id: '99' } })
  } finally {
    wrapper.unmount()
  }
})
