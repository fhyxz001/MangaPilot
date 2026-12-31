import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type { MangaItem } from '@/api/manga'
import api from '@/api'
import { readerApi, type ReaderBook } from '@/api/mangaReader'
import { groupWorks } from '@/components/manga/doujin'
import Doujin from '../doujin.vue'

const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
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
it('只按直属作者目录收录，排除相似根目录、散本与更深的子目录', () => {
  const rows = ['甲/第10篇.zip', '甲/第2篇.cbz', '乙/冬.pdf', '单本.zip', '甲/合集/冬.zip', '../其他.zip'].map((p, i) =>
    item(i, `/本/${p}`),
  )
  rows.push(item(9, '/本子/甲/春.zip'))
  expect(groupWorks(rows, '/本/', '甲')[0].works.map(w => w.title)).toEqual(['第2篇', '第10篇'])
  expect(groupWorks(rows, '/本', '冬').map(g => g.author)).toEqual(['乙'])
  expect(groupWorks(rows, '/本', '').flatMap(g => g.works)).toHaveLength(3)
  expect(groupWorks([item(1, 'D:\\本\\甲\\春.1.ZIP')], 'd:/本', '')[0].works[0].title).toBe('春.1')
})
it('合并分页索引，切换作者后从作品条目而非系列进入阅读器', async () => {
  vi.mocked(api.get)
    .mockResolvedValueOnce({ items: [item(1, '/data/library/A/春.zip')], total: 2 })
    .mockResolvedValueOnce({ running: false })
    .mockResolvedValueOnce({
      items: [{ ...item(2, '/data/library/B/春.zip'), cover_url: '/api/v1/manga/covers/abc.jpg' }],
      total: 2,
    })
    .mockResolvedValueOnce({ page: 3, total: 8 })
  const wrapper = shallowMount(Doujin, {
    global: {
      renderStubDefaultSlot: true,
      stubs: {
        VSelect: true,
        VTextField: true,
        MangaShelf3D: { name: 'MangaShelf3D', props: ['books'], template: '<div />' },
      },
    },
  })
  try {
    await flushPromises()
    await wrapper.get('[data-author="B"]').trigger('click')
    const shelf = wrapper.getComponent({ name: 'MangaShelf3D' })
    const book = shelf.props('books')[0]
    expect(book.author).toBe('B')
    shelf.vm.$emit('select', book, 0)
    await flushPromises()
    expect(wrapper.text()).toContain('继续阅读')
    await wrapper.get('[data-read]').trigger('click')
    expect(book.coverUrl).toBe('/api/v1/doujin/covers/abc.jpg')
    expect(vi.mocked(api.get).mock.calls.map(args => args[0])).toEqual([
      'doujin/items',
      'doujin/scan/status',
      'doujin/items',
      'doujin/reader/2',
    ])
    expect(push).toHaveBeenCalledWith({ path: '/manga/reader', query: { id: '2', source: 'doujin' } })
  } finally {
    wrapper.unmount()
  }
})
