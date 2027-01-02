import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type { MangaItem } from '@/api/manga'
import api from '@/api'
import { readerApi, type ReaderBook } from '@/api/mangaReader'
import { exactTag, groupWorks, toWork } from '@/components/manga/doujin'
import Doujin from '../doujin.vue'
import DoujinDetail from '../doujin-detail.vue'
import GlobalShelfOverlay from '@/components/manga3d/GlobalShelfOverlay.vue'

const push = vi.hoisted(() => vi.fn())
const route = vi.hoisted(() => ({ query: {} as Record<string, string> }))
vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({
    push,
    back: vi.fn(),
    options: { history: { state: { back: '/manga/doujin' } } },
    currentRoute: { value: { fullPath: '/manga/doujin' } },
    afterEach: () => vi.fn(),
  }),
}))
vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
vi.mock('@/stores', () => ({ useGlobalSettingsStore: () => ({ get: () => true }) }))
it('相同条目编号的页面、进度和书签请求使用独立前缀', async () => {
  const book = { id: 5, version: 'v' } as ReaderBook
  const source = { source: 'doujin' } as const
  expect(readerApi.page(book, 1)).toBe('/api/v1/manga/reader/5/pages/1?v=v')
  expect(readerApi.page(book, 1, source)).toBe('/api/v1/doujin/reader/5/pages/1?v=v')
  await readerApi.save(5, { page: 1, revision: 0, finished: false }, source)
  await readerApi.mark(5, 1, true, source)
  expect(vi.mocked(api.post).mock.calls.map(args => args[0])).toEqual([
    'doujin/reader/5/progress',
    'doujin/reader/5/bookmark',
  ])
})
function item(id: number, file_path: string) {
  return { id, file_path, series_id: 99, availability: 'available', file_size: 1024, page_count: 8 } as MangaItem
}
it('全屏书架默认展示全部作者，翻页后可筛选作者并按同人志作品 ID 直达阅读器', async () => {
  const rows = Array.from({ length: 24 }, (_, i) => item(i + 1, `/doujin/A/${i}.zip`))
  const autumn = { ...item(25, '/doujin/B/秋 (17091)/秋.CBZ'), favorite: true, finished: true }
  // 目录、作者和探索推荐并行加载，不能依赖请求顺序分配响应。
  vi.mocked(api.get).mockImplementation(async (path, config) => {
    if (path === 'manga/explore/list') return { items: [], total_pages: 1 }
    if (path === 'doujin/authors') {
      return {
        authors: [
          { author: 'A', count: 24 },
          { author: 'B', count: 1 },
        ],
      }
    }
    if (path !== 'doujin/items') throw new Error(`未预期的请求：${path}`)
    if (config?.params?.q === 'pages:>0 author:"A"$') return { items: rows, total: 24 }
    if (config?.params?.q === 'pages:>0 author:"B"$') return { items: [autumn], total: 1 }
    return { items: config?.params?.page === 2 ? [autumn] : rows, total: 25 }
  })
  const wrapper = shallowMount(GlobalShelfOverlay, {
    props: { initialSource: 'doujin' },
    global: {
      stubs: {
        teleport: true,
        VIcon: true,
        MangaShelf3D: { name: 'MangaShelf3D', props: ['books'], template: '<div />' },
        BookPreview: { name: 'BookPreview', props: ['book'], template: '<div />' },
      },
    },
  })
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('25 本')
    expect(wrapper.find('[aria-label="筛选同人志作者"]').exists()).toBe(false)
    await wrapper.get('[aria-label="搜索与筛选"]').trigger('click')
    const authorFilter = () => wrapper.get('[aria-label="筛选同人志作者"]')
    expect((authorFilter().element as HTMLSelectElement).value).toBe('')
    expect(
      authorFilter()
        .findAll('option')
        .map(option => option.text()),
    ).toEqual(['全部作者', 'A · 24', 'B · 1'])
    const shelf = () => wrapper.getComponent({ name: 'MangaShelf3D' })
    expect(shelf().props('books')).toHaveLength(24)
    await wrapper.get('[aria-label="下一页"]').trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('doujin/items', {
      params: { page: 2, count: 24, q: 'pages:>0', sort: 'title' },
    })
    expect(wrapper.text()).toContain('2/2')
    expect(shelf().props('books')[0].author).toBe('B')
    expect(shelf().props('books')[0].title).toBe('秋')
    await authorFilter().setValue('A')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('doujin/items', {
      params: { page: 1, count: 24, q: 'pages:>0 author:"A"$', sort: 'title' },
    })
    expect(shelf().props('books')).toHaveLength(24)
    await authorFilter().setValue('B')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('doujin/items', {
      params: { page: 1, count: 24, q: 'pages:>0 author:"B"$', sort: 'title' },
    })
    expect(shelf().props('books')).toHaveLength(1)
    expect(shelf().props('books')[0].volumeLabel).toBe('已收藏 · 已读')
    shelf().vm.$emit('select', shelf().props('books')[0], 0)
    await flushPromises()
    const preview = wrapper.getComponent({ name: 'BookPreview' })
    expect(preview.props('book').doujinId).toBe(25)
    preview.vm.$emit('navigate', { path: '/manga/reader', query: { id: '25', source: 'doujin' } })
    await flushPromises()
    expect(push).toHaveBeenCalledWith({ path: '/manga/reader', query: { id: '25', source: 'doujin' } })
    expect(wrapper.emitted('close')).toHaveLength(1)
  } finally {
    wrapper.unmount()
    vi.mocked(api.get).mockReset()
  }
})
it('按作者目录收录，排除相似根目录、散本与嵌套的普通压缩包', () => {
  const rows = ['甲/第10篇.zip', '甲/第2篇.cbz', '乙/冬.pdf', '单本.zip', '甲/合集/冬.zip', '../其他.zip'].map((p, i) =>
    item(i, `/本/${p}`),
  )
  rows.push(item(9, '/本子/甲/春.zip'))
  expect(groupWorks(rows, '/本/', '甲')[0].works.map(w => w.title)).toEqual(['第2篇', '第10篇'])
  expect(groupWorks(rows, '/本', '冬').map(g => g.author)).toEqual(['乙'])
  expect(groupWorks(rows, '/本', '').flatMap(g => g.works)).toHaveLength(3)
  expect(groupWorks([item(1, 'D:\\本\\甲\\春.1.ZIP')], 'd:/本', '')[0].works[0].title).toBe('春.1')
})
it('使用索引标题和作者，兼容 7z、cb7、图片文件夹，拒绝不可信封面和跨库路径', () => {
  const row = {
    ...item(1, '/doujin/匿名/春.cb7'),
    title: '春日',
    author: '作家',
    cover_url: 'https://other.invalid/a.jpg',
  }
  expect(toWork(row)).toMatchObject({ title: '春日', author: '作家', cover_url: null })
  expect(toWork(item(2, '/doujin/A/冬.7z'))?.title).toBe('冬')
  expect(toWork(item(3, '/doujin/A/图片.01'))?.title).toBe('图片.01')
  expect(toWork(item(4, '/doujin/A/..'))).toBeUndefined()
  expect(toWork(item(5, '/doujin/A/../春.cbz'))).toBeUndefined()
  expect(toWork(item(6, '/doujin/A/合集/春/春.cbz'))).toBeUndefined()
  expect(exactTag('artist', 'a "b"')).toBe('artist:"a \\"b\\""$')
})
it('切换作者后仅加载作者当前页，从作品条目而非系列进入阅读器', async () => {
  vi.mocked(api.get).mockClear()
  const second = { ...item(2, '/doujin/B/[B] 春 (17091)/[B] 春.cbz'), cover_url: '/api/v1/doujin/covers/2.jpg?v=123' }
  vi.mocked(api.get).mockImplementation(async (path, config) => {
    if (path === 'doujin/authors')
      return {
        authors: [
          { author: 'A', count: 50 },
          { author: 'B', count: 1 },
        ],
      }
    if (path === 'doujin/groups') return { collections: [], filters: [] }
    if (path === 'doujin/scan/status') return { running: false }
    if (path === 'doujin/items/2') return second
    if (path === 'doujin/reader/2') return { page: 3, total: 8 }
    if (config?.params?.q === 'author:"B"$') return { items: [second], total: 1 }
    return { items: [item(1, '/doujin/A/春.zip')], total: 50 }
  })
  const wrapper = shallowMount(Doujin, {
    global: {
      renderStubDefaultSlot: true,
      stubs: {
        DoujinWorkDetail: false,
        VSelect: true,
        VTextField: true,
        MangaShelf3D: { name: 'MangaShelf3D', props: ['books'], template: '<div />' },
      },
    },
  })
  try {
    await flushPromises()
    expect(vi.mocked(api.get).mock.calls.filter(([p]) => p === 'doujin/items')).toHaveLength(1)
    await wrapper.get('[data-author="B"]').trigger('click')
    await flushPromises()
    const shelf = wrapper.getComponent({ name: 'MangaShelf3D' })
    const book = shelf.props('books')[0]
    expect(book.author).toBe('B')
    shelf.vm.$emit('select', book, 0)
    await flushPromises()
    expect(push).toHaveBeenCalledWith({ path: '/manga/doujin/detail', query: { id: '2' } })
    expect(book.coverUrl).toBe('/api/v1/doujin/covers/2.jpg?v=123')
    expect(api.get).toHaveBeenCalledWith('doujin/items', {
      params: expect.objectContaining({ page: 1, count: 24, q: 'author:"B"$' }),
    })

    // 独立详情页支持直达阅读器
    route.query = { id: '2' }
    const detailWrapper = shallowMount(DoujinDetail, {
      global: {
        renderStubDefaultSlot: true,
        stubs: { DoujinWorkDetail: false },
      },
    })
    try {
      await flushPromises()
      expect(detailWrapper.text()).toContain('继续阅读')
      await detailWrapper.get('[data-read]').trigger('click')
      expect(vi.mocked(api.get).mock.calls.map(args => args[0])).toContain('doujin/reader/2')
      expect(push).toHaveBeenCalledWith({ path: '/manga/reader', query: { id: '2', source: 'doujin' } })
    } finally {
      detailWrapper.unmount()
      route.query = {}
    }
  } finally {
    wrapper.unmount()
  }
})
