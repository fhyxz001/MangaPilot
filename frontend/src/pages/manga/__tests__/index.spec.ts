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
      stubs: {
        VTextField: true,
        VSelect: true,
        VCombobox: true,
        VSwitch: true,
        VTextarea: true,
        CoverSizeControl: false,
        MangaCoverCard: false,
        ShelfGrid: false,
        ShelfPager: false,
        RouterLink: { name: 'RouterLink', props: ['to'], template: '<a><slot /></a>' },
      },
    },
  })
}

function findButton(wrapper: ReturnType<typeof mountShelf>, text: string) {
  return wrapper.findAllComponents({ name: 'VBtn' }).find(item => item.text() === text)
}
function findMenuItem(wrapper: ReturnType<typeof mountShelf>, title: string) {
  return wrapper.findAllComponents({ name: 'VListItem' }).find(item => item.attributes('title') === title)
}

const series = [1, 2, 3].map(id => ({ id, title: `漫画${id}`, authors: [], item_count: 2, total_size: 128 }))
const volume = { id: 1, page: 12, total: 24, finished: false, updated: 100 }
const finished = { ...volume, page: 24, finished: true }
const progress = {
  1: { latest: volume, volumes: [volume], finished_count: 0, readable_count: 2 },
  2: { latest: finished, volumes: [finished], finished_count: 1, readable_count: 1 },
}

it('书架每页合并请求进度，未读完的最近一卷可继续阅读，未读不添加进度条；封面尺寸跨挂载保存', async () => {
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
  expect(wrapper.findAll('.cover-card__progress-label').map(el => el.text())).toEqual(['阅读中 25%', '已读完'])
  expect(wrapper.findAll('.cover-card__track').map(el => el.attributes('aria-valuenow'))).toEqual(['25', '100'])
  expect(wrapper.findAllComponents({ name: 'RouterLink' }).map(link => link.props('to'))).toEqual([
    { path: '/manga/reader', query: { id: '1' } },
    ...[1, 2, 3].map(id => ({ path: '/manga/detail', query: { id: String(id) } })),
  ])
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
  expect(api.get).toHaveBeenCalledWith('manga/series', {
    params: expect.objectContaining({ page: 2 }),
    feedback: 'silent',
  })
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 600 }))
  wrapper.getComponent({ name: 'VPagination' }).vm.$emit('update:modelValue', 1)
  await flushPromises()
  resolveOld(progress)
  await flushPromises()
  expect(wrapper.find('.cover-card__track').exists()).toBe(false)
  wrapper.unmount()
})

it('空书架提供配置目录和扫描入口，不请求空进度', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'manga/series' ? { items: [], total: 0 } : { series_count: 0 },
  )
  const wrapper = mountShelf()
  await flushPromises()
  expect(wrapper.get('.shelf-empty').text()).toContain('扫描已有目录')
  expect(wrapper.get('.shelf-empty [to="/setting?tab=library"]').text()).toBe('配置书架目录')
  expect(wrapper.find('[to="/manga/ingest"]').exists()).toBe(false)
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
    expect(api.get).toHaveBeenLastCalledWith('manga/series', {
      params: expect.objectContaining({ page: 2 }),
      feedback: 'silent',
    })
    const field = wrapper.getComponent({ name: 'VTextField' })
    field.vm.$emit('update:modelValue', '测试')
    await field.trigger('keyup.enter')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('manga/series', {
      params: expect.objectContaining({ page: 1, q: '测试' }),
      feedback: 'silent',
    })
    const scan = findButton(wrapper, '增量扫描')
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

it('列表首次加载失败不显示成空书架，重试成功后再次失败仍保留已有漫画', async () => {
  let failed = true
  vi.mocked(api.get).mockImplementation(async path => {
    if (path !== 'manga/series') return path === 'manga/stats' ? { series_count: 3 } : {}
    if (failed) throw new Error('连接中断')
    return { items: series, total: 3 }
  })
  const wrapper = mountShelf()
  await flushPromises()
  expect(wrapper.get('.shelf-empty').text()).toContain('书架加载失败')
  expect(wrapper.text()).not.toContain('书架暂无漫画')
  failed = false
  findButton(wrapper, '重试')!.vm.$emit('click')
  await flushPromises()
  expect(wrapper.find('.shelf-empty').exists()).toBe(false)
  expect(wrapper.findAll('.cover-card')).toHaveLength(3)
  failed = true
  const field = wrapper.getComponent({ name: 'VTextField' })
  await field.trigger('keyup.enter')
  await flushPromises()
  expect(wrapper.text()).toContain('书架刷新失败')
  expect(wrapper.findAll('.cover-card')).toHaveLength(3)
  wrapper.unmount()
})

it('统计读取失败时不断言书架为空', async () => {
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'manga/series') return { items: [], total: 0 }
    throw new Error('连接中断')
  })
  const wrapper = mountShelf()
  await flushPromises()
  expect(wrapper.text()).toContain('书架统计读取失败')
  expect(wrapper.get('.shelf-empty').text()).toContain('暂时无法确认书架是否为空')
  expect(wrapper.text()).not.toContain('书架暂无漫画')
  wrapper.unmount()
})

it('强制刷新须在页内确认后才提交，取消则不执行', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'manga/series' ? { items: series, total: 3 } : { series_count: 3 },
  )
  vi.mocked(api.post).mockResolvedValue({ running: false })
  const wrapper = mountShelf()
  await flushPromises()
  const refresh = findMenuItem(wrapper, '强制刷新封面与元数据')!
  refresh.vm.$emit('click')
  await flushPromises()
  expect(wrapper.get('.shelf-confirm').text()).toContain('最多处理 200 部')
  findButton(wrapper, '取消')!.vm.$emit('click')
  await flushPromises()
  expect(wrapper.find('.shelf-confirm').exists()).toBe(false)
  expect(api.post).not.toHaveBeenCalled()
  refresh.vm.$emit('click')
  await flushPromises()
  findButton(wrapper, '确认执行')!.vm.$emit('click')
  await flushPromises()
  expect(api.post).toHaveBeenCalledWith(
    'manga/metadata/scrape-all',
    { limit: 200, force: true, use_ai: false },
    expect.anything(),
  )
  wrapper.unmount()
})

it('仅在当前标签页打开详情时保存分页与滚动位置', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'manga/series' ? { items: series, total: 3 } : { series_count: 3 },
  )
  const wrapper = mountShelf()
  await flushPromises()
  const link = wrapper.get('.cover-card__link')
  await link.trigger('click', { ctrlKey: true })
  expect(window.history.state?.mpShelfPosition).toBeUndefined()
  await link.trigger('click')
  expect(window.history.state.mpShelfPosition).toEqual({ page: 1, top: window.scrollY })
  wrapper.unmount()
})
