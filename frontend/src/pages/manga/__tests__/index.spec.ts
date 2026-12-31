import { flushPromises, shallowMount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import api from '@/api'
import Shelf from '../index.vue'

vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
const currentRoute = ref({ path: '/manga', query: {} as { tab?: string } })
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn(), currentRoute }) }))

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.clearAllMocks()
  sessionStorage.removeItem('mangapilot.shelf-filters.v1')
  localStorage.removeItem('mangapilot.shelf-cover-size.v1')
  window.history.replaceState(null, '')
  currentRoute.value = { path: '/manga', query: {} }
})

function mountShelf() {
  return shallowMount(Shelf, {
    global: {
      renderStubDefaultSlot: true,
      stubs: { VTextField: true, VSelect: true, VCombobox: true, VSwitch: true, VTextarea: true },
    },
  })
}

const series = [1, 2, 3].map(id => ({ id, title: `漫画${id}`, authors: [], item_count: 2, total_size: 128 }))
const volume = { id: 1, page: 12, total: 24, finished: false, updated: 100 }
const finished = { ...volume, page: 24, finished: true }
const progress = {
  1: { latest: volume, volumes: [volume], finished_count: 0, readable_count: 2 },
  2: { latest: finished, volumes: [finished], finished_count: 1, readable_count: 1 },
}

it('书架每页合并请求进度，展示已读和系列百分比，未读不添加进度条；封面尺寸跨挂载保存', async () => {
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'manga/series') return { items: series, total: 3 }
    if (path === 'manga/reader/progress') return progress
    return { series_count: 3 }
  })
  const wrapper = mountShelf()
  await flushPromises()
  expect(vi.mocked(api.get).mock.calls.filter(([path]) => path === 'manga/reader/progress')).toEqual([
    ['manga/reader/progress', expect.objectContaining({ params: { ids: '1,2,3' } })],
  ])
  expect(wrapper.findAll('.reading-label').map(el => el.text())).toEqual(['阅读中 25%', '已读完'])
  expect(wrapper.findAll('.reading-track').map(el => el.attributes('aria-valuenow'))).toEqual(['25', '100'])
  await wrapper.get('input[aria-label="封面大小"]').setValue('2')
  wrapper.unmount()
  const restored = mountShelf()
  await flushPromises()
  expect(restored.get('.shelf-grid').classes()).toContain('shelf-size-2')
  restored.unmount()
})

it('从详情返回加载原分页，过期的进度响应不覆盖新页', async () => {
  const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  window.history.replaceState({ mpShelfPosition: { page: 2, top: 600 } }, '')
  let resolveOld!: (value: typeof progress) => void
  const pending = new Promise<typeof progress>(resolve => {
    resolveOld = resolve
  })
  let num = 0
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'manga/series') return { items: series, total: 60 }
    if (path === 'manga/reader/progress') return ++num === 1 ? pending : {}
    return { series_count: 60 }
  })
  const wrapper = mountShelf()
  await flushPromises()
  expect(api.get).toHaveBeenCalledWith('manga/series', { params: expect.objectContaining({ page: 2 }) })
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 600 }))
  wrapper.getComponent({ name: 'VPagination' }).vm.$emit('update:modelValue', 1)
  await flushPromises()
  resolveOld(progress)
  await flushPromises()
  expect(wrapper.find('.reading-track').exists()).toBe(false)
  wrapper.unmount()
})

it('空书架提供配置目录、扫描和整理入库入口，不请求空进度', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'manga/series' ? { items: [], total: 0 } : { series_count: 0 },
  )
  const wrapper = mountShelf()
  await flushPromises()
  expect(wrapper.get('.shelf-empty').text()).toContain('扫描已有目录')
  expect(wrapper.get('.shelf-empty [to="/setting?tab=library"]').text()).toBe('配置书架目录')
  expect(wrapper.get('.shelf-empty [to="/manga/ingest"]').text()).toBe('整理入库')
  expect(api.get).toHaveBeenCalledTimes(2)
  wrapper.unmount()
})

it('书架翻页后搜索回到首页，扫描结束前仅轮询状态，结束后刷新列表与统计', async () => {
  vi.useFakeTimers()
  const calls: string[] = []
  let scans = 0
  vi.mocked(api.get).mockImplementation(async path => {
    calls.push(path)
    if (path === 'manga/stats') return { scan: { running: false }, scrape: { running: false } }
    if (path === 'manga/series') return { items: [], total: 60 }
    if (path === 'manga/scan/status') return { running: ++scans === 1 }
    throw new Error(`意外请求：${path}`)
  })
  vi.mocked(api.post).mockResolvedValue({ running: true })
  const wrapper = mountShelf()
  try {
    await flushPromises()
    wrapper.getComponent({ name: 'VPagination' }).vm.$emit('update:modelValue', 2)
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('manga/series', { params: expect.objectContaining({ page: 2 }) })
    const field = wrapper.getComponent({ name: 'VTextField' })
    field.vm.$emit('update:modelValue', '测试')
    await field.trigger('keyup.enter')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('manga/series', {
      params: expect.objectContaining({ page: 1, q: '测试' }),
    })
    const scan = wrapper.findAllComponents({ name: 'VListItem' }).find(item => item.attributes('title') === '增量扫描')
    expect(scan).toBeDefined()
    calls.length = 0
    scan!.vm.$emit('click')
    await vi.advanceTimersByTimeAsync(2000)
    expect(calls).toEqual(['manga/scan/status'])
    await vi.advanceTimersByTimeAsync(4000)
    expect(calls).toEqual(['manga/scan/status', 'manga/scan/status', 'manga/stats', 'manga/series'])
  } finally {
    wrapper.unmount()
  }
})

it('从管理中心直达任务，返回书架后按需展开筛选与显示', async () => {
  currentRoute.value = { path: '/manga', query: { tab: 'tasks' } }
  vi.mocked(api.get).mockImplementation(async path => (path === 'manga/series' ? { items: series, total: 3 } : {}))
  const wrapper = mountShelf()
  try {
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('任务中心')
    expect(wrapper.find('.shelf-grid').exists()).toBe(false)
    currentRoute.value = { path: '/manga', query: {} }
    await flushPromises()
    expect(wrapper.find('.shelf-grid').exists()).toBe(true)
    const toggle = wrapper.get('[aria-controls="shelf-options"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('#shelf-options').attributes('style')).not.toContain('display: none')
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.get('#shelf-options').attributes('style')).toContain('display: none')
  } finally {
    wrapper.unmount()
  }
})
