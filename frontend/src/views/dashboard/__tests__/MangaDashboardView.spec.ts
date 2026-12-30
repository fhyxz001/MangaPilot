import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import MangaDashboardView from '../MangaDashboardView.vue'
import LibraryStats from '../LibraryStats.vue'

const requests = vi.hoisted(() => ({ dashboard: vi.fn(), follow: vi.fn(), picks: vi.fn(), recent: vi.fn() }))
vi.mock('@/api', () => ({ default: { get: requests.follow } }))
vi.mock('@/api/manga', () => ({ mangaApi: { getDashboard: requests.dashboard }, formatBytes: (n: number) => `${n} B` }))
vi.mock('@/api/mangaSocial', () => ({ social: { list: requests.picks } }))
vi.mock('@/api/mangaReader', () => ({ readerApi: { recent: requests.recent } }))
vi.mock('vuetify', () => ({ useTheme: () => ({ current: { value: { dark: false } } }) }))

const global = {
  stubs: {
    RouterLink: RouterLinkStub,
    VBtn: { template: '<button><slot /></button>' },
    VAlert: { template: '<div><slot /></div>' },
    VImg: true,
    VIcon: true,
    VProgressLinear: true,
    VApexChart: { name: 'VApexChart', props: ['series'], template: '<div />' },
  },
}
const stats = {
  daily: Array.from({ length: 8 }, (_, index) => ({ date: `2026-01-0${index + 1}`, count: index })),
  ranking: [{ id: 3, title: '空间排行作品', count: 2, size: 50 }],
  recent_series: [{ id: 12, title: '续卷', updated_at: Date.now() }],
  new_series: [{ id: 17, title: '入库首卷', created_at: Date.now() }],
  total_size: 100,
  series_count: 3,
  item_count: 5,
}
beforeEach(() => {
  requests.dashboard.mockResolvedValue(stats)
  requests.recent.mockResolvedValue([{ id: 34, title: '我的进度', page: 3, total: 8 }])
  requests.follow.mockResolvedValue([])
  requests.picks.mockResolvedValue({ items: [] })
})
afterEach(() => {
  vi.resetAllMocks()
})

it('区分更新与新入库，续读、历史及管理入口不等待慢推荐', async () => {
  requests.picks.mockReturnValueOnce(new Promise(() => {}))
  const wrapper = mount(MangaDashboardView, { global })
  try {
    await flushPromises()
    expect(wrapper.get('[aria-label="最近更新"]').text()).toContain('续卷')
    expect(wrapper.get('[aria-label="最近入库"]').text()).toContain('入库首卷')
    expect(wrapper.text()).not.toContain('空间排行作品')
    expect(wrapper.get('[aria-label="继续阅读"]').text()).toContain('我的进度')
    expect(wrapper.findAllComponents(RouterLinkStub).map(link => link.props('to'))).toEqual(
      expect.arrayContaining([
        '/manga/history',
        '/manga/history?view=recommend',
        '/manga/manage?tab=stats',
        '/manga/suwayomi',
        { path: '/manga/reader', query: { id: 34 } },
      ]),
    )
    expect(requests.follow).toHaveBeenCalledExactlyOnceWith('manga/follow/list', { feedback: 'silent' })
    expect(requests.picks).toHaveBeenCalledExactlyOnceWith('recommend', 1, 6)
  } finally {
    wrapper.unmount()
  }
})

it('追更失败时单独重试，展示本地缺号并过滤已移除系列', async () => {
  requests.follow.mockRejectedValueOnce(new Error()).mockResolvedValueOnce([
    { id: 1, title: '失效作品', removed: true },
    { id: 2, title: '本地作品', missing_count: 3, rule: { kind: 'chapter', enabled: true } },
  ])
  const wrapper = mount(MangaDashboardView, { global })
  try {
    await flushPromises()
    const feed = wrapper.get('[aria-label="追更动态"]')
    expect(feed.text()).not.toContain('暂无本地追更动态')
    await feed.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(feed.text()).toContain('缺 3 话')
    expect(feed.text()).not.toContain('失效作品')
    expect(requests.dashboard).toHaveBeenCalledTimes(1)
  } finally {
    wrapper.unmount()
  }
})

it('统计与推荐失败不误报空书库，推荐可独立恢复', async () => {
  requests.dashboard.mockRejectedValueOnce(new Error())
  requests.picks
    .mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce({ items: [{ id: 1, title: '未读漫画', reason: '相同作者' }] })
  const wrapper = mount(MangaDashboardView, { global })
  try {
    await flushPromises()
    expect(wrapper.text()).not.toContain('暂无最近更新')
    expect(wrapper.text()).toContain('暂无本地追更动态')
    const picks = wrapper.get('[aria-label="为你推荐"]')
    expect(picks.text()).not.toContain('暂无可推荐')
    await picks.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(picks.text()).toContain('相同作者')
    expect(requests.dashboard).toHaveBeenCalledTimes(1)
  } finally {
    wrapper.unmount()
  }
})

it('管理统计展示最后七日入库数量及排行，不加载阅读或推荐数据', async () => {
  const wrapper = mount(LibraryStats, { global })
  try {
    await flushPromises()
    expect(wrapper.getComponent({ name: 'VApexChart' }).props('series')).toEqual([
      { name: '入库条目', data: [1, 2, 3, 4, 5, 6, 7] },
    ])
    expect(wrapper.text()).toContain('空间排行作品')
    expect(wrapper.text()).toContain('50.0%')
    expect(requests.picks).not.toHaveBeenCalled()
    expect(requests.recent).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})
