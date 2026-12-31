import { flushPromises, shallowMount } from '@vue/test-utils'
import { reactive } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import api from '@/api'
import ReadingHub from '@/components/manga/ReadingHub.vue'
import ReadingSettings from '@/views/setting/ReadingSettings.vue'
import { prefKey, readPreferences } from '@/components/manga/readerPreferences'
import AllShelves from '../all.vue'

vi.mock('@/api', () => ({ default: { get: vi.fn() } }))
const route = reactive({ path: '/manga/history', query: {} as Record<string, string> })
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ replace: vi.fn() }) }))
const global = {
  renderStubDefaultSlot: true,
  stubs: {
    VTextField: true,
    VSelect: { name: 'VSelect', props: ['modelValue', 'items'], template: '<select />' },
    VSwitch: true,
    RouterLink: { name: 'RouterLink', props: ['to'], template: '<a><slot /></a>' },
  },
}
afterEach(() => {
  vi.resetAllMocks()
  route.query = {}
  localStorage.clear()
})

it('同编号本地和云书分开呈现，只有本地封面应用阅读进度', async () => {
  const volume = { id: 3, page: 2, total: 10, finished: false, updated: 100 }
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'manga/reader/progress')
      return { 1: { latest: volume, volumes: [volume], finished_count: 0, readable_count: 1 } }
    const item =
      path === 'manga/series'
        ? { id: 1, title: '本地', authors: [], item_count: 1 }
        : { id: 1, title: '云端', author: '作者', book_count: 3 }
    return { items: [item], total: 1 }
  })
  const wrapper = shallowMount(AllShelves, { global })
  await flushPromises()
  expect(wrapper.findAll('.book')).toHaveLength(2)
  expect(wrapper.findAll('.reading-label').map(el => el.text())).toEqual(['阅读中 20%'])
  expect(wrapper.findAllComponents({ name: 'RouterLink' }).map(link => link.props('to'))).toEqual([
    { path: '/manga/detail', query: { id: 1 } },
    { path: '/manga/115', query: { series: 1 } },
  ])
  wrapper.unmount()
})

it('云索引加载失败时仍可打开本地结果', async () => {
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'manga/115/index/series') throw new Error('offline')
    if (path === 'manga/reader/progress') return {}
    return { items: [{ id: 9, title: '岛', authors: [], item_count: 1 }], total: 1 }
  })
  const wrapper = shallowMount(AllShelves, { global })
  await flushPromises()
  expect(wrapper.get('.book').text()).toContain('岛')
  expect(wrapper.text()).toContain('115 云书架加载失败')
  wrapper.unmount()
})

it('独立历史入口默认查看历史，切换到推荐时作废上一页的响应', async () => {
  let finish!: (value: unknown) => void
  vi.mocked(api.get)
    .mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve
        }),
    )
    .mockResolvedValueOnce({ items: [{ id: 6, title: '推荐漫画', authors: [] }], total: 1 })
  const wrapper = shallowMount(ReadingHub, { global })
  expect(api.get).toHaveBeenCalledWith(
    'manga/social/shelf',
    expect.objectContaining({ params: { view: 'history', page: 1, count: 24 } }),
  )
  route.query.view = 'recommend'
  await flushPromises()
  finish({ items: [], total: 0 })
  await flushPromises()
  expect(wrapper.text()).toContain('推荐漫画')
  wrapper.unmount()
})

it('旧书单深链在阅读状态筛选中回显，外部阅读器仍可通过深链访问', async () => {
  route.query.view = 'paused'
  vi.mocked(api.get).mockResolvedValue({ items: [], total: 0 })
  const wrapper = shallowMount(ReadingHub, { global })
  await flushPromises()
  expect(wrapper.get('[aria-current="page"]').text()).toBe('我的书单')
  expect(wrapper.getComponent({ name: 'VSelect' }).props('modelValue')).toBe('paused')
  route.query.view = 'opds'
  await flushPromises()
  expect(wrapper.text()).toContain('在其他阅读器打开本地漫画')
  wrapper.unmount()
})

it('更新默认阅读方式不覆盖独立系列偏好', async () => {
  const key = `${prefKey}:series:1`
  localStorage.setItem(key, JSON.stringify({ mode: 'single' }))
  const wrapper = shallowMount(ReadingSettings, { props: { active: true }, global })
  wrapper.getComponent({ name: 'VSelect' }).vm.$emit('update:modelValue', 'double')
  await wrapper.findAllComponents({ name: 'VBtn' })[0].trigger('click')
  expect(readPreferences(prefKey)?.mode).toBe('double')
  expect(readPreferences(key)?.mode).toBe('single')
  wrapper.unmount()
})
