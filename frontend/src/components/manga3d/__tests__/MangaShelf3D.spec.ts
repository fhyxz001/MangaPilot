import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { expect, it, vi } from 'vitest'
import MangaShelf3D from '../MangaShelf3D.vue'
import type { ShelfBookData } from '../types'

vi.mock('../coverArt', () => ({
  generateSpineCanvas: () => document.createElement('canvas'),
  generateFrontCoverCanvas: () => document.createElement('canvas'),
  isUnreadBook: () => false,
}))

it('降级书脊仅抬升当前书并显示介绍，点击才选书，离开或切换模式时收起', async () => {
  const context = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView')
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() })
  const local: ShelfBookData = {
    id: '1',
    seriesId: 1,
    title: '灯塔',
    author: '林川',
    volumeLabel: '3 卷',
    volumeNumber: '03',
    summary: '一次海边旅行',
    publisher: '出版社',
    progress: 0.5,
    artKind: 'wave',
    accent: '#aaa',
    secondaryAccent: '#bbb',
    bgPrimary: '#ccc',
    bgSecondary: '#ddd',
  }
  const books: ShelfBookData[] = [
    local,
    {
      ...local,
      id: '2',
      seriesId: 2,
      title: '海风',
      source: '115',
      summary: '/private/library/book.zip',
      publisher: '云书架',
    },
  ]
  const wrapper = mount(MangaShelf3D, { props: { books, layoutMode: 'spine' } })
  try {
    await nextTick()
    const [first, second] = wrapper.findAll('.fallback-book')
    await first.trigger('mouseenter')
    expect(first.classes()).toContain('is-peak')
    expect(wrapper.get('.spine-card').text()).toContain('一次海边旅行')
    expect(wrapper.get('.spine-card').text()).toContain('已读 50%')
    expect(wrapper.emitted('select')).toBeUndefined()
    await first.trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual([books[0], 0])
    await first.trigger('mouseleave')
    expect(wrapper.find('.spine-card').exists()).toBe(false)
    await second.trigger('focus')
    expect(wrapper.get('.spine-card').text()).toContain('海风')
    expect(wrapper.get('.spine-card').text()).not.toContain('/private/')
    await wrapper.setProps({ layoutMode: 'gallery' })
    expect(wrapper.find('.spine-card').exists()).toBe(false)
  } finally {
    wrapper.unmount()
    context.mockRestore()
    if (originalScroll) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', originalScroll)
    else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
  }
})
