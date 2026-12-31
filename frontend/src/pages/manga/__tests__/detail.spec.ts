import { flushPromises, shallowMount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import api from '@/api'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import Detail from '../detail.vue'

vi.mock('@/api', () => ({ default: { get: vi.fn() } }))
vi.mock('@/stores', () => ({ useUserStore: () => ({ superUser: true }) }))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => router }))
const route = reactive({ query: { id: '1' } })
const router = { options: { history: { state: { back: '/manga?page=4' } } }, back: vi.fn(), push: vi.fn() }
const volume = (id: number, finished = false) => ({ id, page: finished ? 20 : 8, total: 20, updated: 100, finished })
const books = [1, 2, 3, 4].map(id => ({
  id,
  volume_no: id,
  title: `卷${id}`,
  file_name: `${id}.cbz`,
  file_format: 'cbz',
  availability: 'available',
  is_corrupt: id === 3,
}))
function detail(id: number, items = books) {
  return {
    series: { id, title: `系列${id}`, tags: [], aliases: [], authors: [], circles: [], status: 'unknown' },
    items,
    gaps: { volumes: [], chapters: [] },
  }
}
function progress(...volumes: ReturnType<typeof volume>[]) {
  return {
    1: { latest: volumes[0], volumes, finished_count: volumes.filter(v => v.finished).length, readable_count: 3 },
  }
}
function mountDetail() {
  return shallowMount(Detail, {
    attachTo: document.body,
    global: {
      renderStubDefaultSlot: true,
      stubs: {
        VTextField: true,
        VTextarea: true,
        VSelect: true,
        VSwitch: true,
        VDialog: { template: '<div />' },
        VBtn: { name: 'VBtn', props: ['to'], template: '<button><slot /></button>' },
      },
    },
  })
}
afterEach(() => {
  vi.clearAllMocks()
  route.query.id = '1'
  vi.restoreAllMocks()
})

it.each([
  ['开始阅读', {}, 1],
  ['继续阅读', progress(volume(2)), 2],
  ['阅读下一卷', progress(volume(2, true)), 4],
  ['继续阅读', progress(volume(4, true), volume(1, true)), 2],
  ['重新阅读', progress(volume(4, true), volume(1, true), volume(2, true)), 1],
] as const)('根据记录选择 %s（场景 %#）', async (label, records, id) => {
  vi.mocked(api.get).mockImplementation(async path => (path === 'manga/reader/progress' ? records : detail(1)))
  const wrapper = mountDetail()
  try {
    await flushPromises()
    const action = wrapper
      .findAllComponents({ name: 'VBtn' })
      .find(button => button.classes().includes('reading-action'))!
    expect(action.text()).toContain(label)
    expect(action.props('to')).toEqual({
      path: '/manga/reader',
      query: { id, restart: label === '重新阅读' ? '1' : undefined },
    })
  } finally {
    wrapper.unmount()
  }
})

it('目录倒序与跳转不改变续读对象；返回书架复用原历史记录', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'manga/reader/progress' ? progress(volume(2)) : detail(1),
  )
  const wrapper = mountDetail()
  try {
    await flushPromises()
    const button = (text: string) => wrapper.findAll('button').find(btn => btn.text() === text)!
    await button('正序').trigger('click')
    expect(wrapper.get('.chapter-row').attributes('data-volume')).toBe('4')
    const scroll = vi.fn()
    for (const row of wrapper.findAll('.chapter-row')) row.element.scrollIntoView = scroll
    await button('定位上次阅读').trigger('click')
    expect(document.activeElement?.getAttribute('data-volume')).toBe('2')
    await wrapper.get('.chapter-jump input').setValue('第 ０４ 卷')
    await wrapper.get('.chapter-jump').trigger('submit')
    expect(document.activeElement?.getAttribute('data-volume')).toBe('4')
    expect(wrapper.get('.reading-action').text()).toContain('第 2 卷')
    await button('返回书架').trigger('click')
    expect(router.back).toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})

it('切换系列后丢弃迟到进度；无可读文件时提供带书名的资源搜索', async () => {
  let finish!: (value: unknown) => void
  const pending = new Promise(resolve => {
    finish = resolve
  })
  vi.mocked(api.get).mockImplementation(async path => {
    if (path === 'manga/reader/progress') return route.query.id === '1' ? pending : {}
    return route.query.id === '1' ? detail(1) : detail(2)
  })
  const wrapper = mountDetail()
  try {
    await flushPromises()
    route.query.id = '2'
    await flushPromises()
    finish(progress(volume(2)))
    await flushPromises()
    expect(wrapper.get('.reading-action').text()).toContain('开始阅读')
    expect(wrapper.getComponent(MangaFollow).props('seriesId')).toBe(2)
    route.query.id = '3'
    vi.mocked(api.get).mockImplementation(async path => (path === 'manga/reader/progress' ? {} : detail(3, [])))
    await flushPromises()
    expect(wrapper.find('.reading-action').exists()).toBe(false)
    expect(wrapper.getComponent(MangaFollow).props('seriesId')).toBe(3)
    expect(
      wrapper
        .findAllComponents({ name: 'VBtn' })
        .find(btn => btn.text() === '查找资源')
        ?.props('to'),
    ).toEqual({ path: '/resource', query: { keyword: '系列3' } })
  } finally {
    wrapper.unmount()
  }
})

it('点击章节行任意非控件区域直接进入阅读，坏包行不误跳转', async () => {
  vi.mocked(api.get).mockImplementation(async path =>
    path === 'manga/reader/progress' ? progress(volume(2)) : detail(1),
  )
  const wrapper = mountDetail()
  try {
    await flushPromises()
    const rows = wrapper.findAll('.chapter-row')
    await rows[1].get('.chapter-name').trigger('click')
    expect(router.push).toHaveBeenCalledWith({
      path: '/manga/reader',
      query: { id: 2, restart: undefined },
    })
    router.push.mockClear()
    await rows[2].get('.chapter-name').trigger('click')
    expect(router.push).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})
