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

it('降级书脊仅抬升当前书并提示书名和卷号，点击才选书，离开或切换模式时收起', async () => {
  const context = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView')
  const scroll = vi.fn()
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scroll })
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
    const hint = wrapper.get('[role="status"]')
    expect(hint.text()).toContain('灯塔')
    expect(hint.text()).toContain('3 卷')
    expect(hint.text()).not.toContain('一次海边旅行')
    expect(hint.find('progress').exists()).toBe(false)
    expect(wrapper.emitted('select')).toBeUndefined()
    await first.trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual([books[0], 0])
    await first.trigger('mouseleave')
    expect(wrapper.find('.spine-card').exists()).toBe(false)
    await second.trigger('focus')
    expect(wrapper.get('.spine-card').text()).toContain('海风')
    expect(wrapper.get('.spine-card').text()).not.toContain('/private/')
    scroll.mockClear()
    await wrapper.setProps({ layoutMode: 'gallery', focusId: '2' })
    await nextTick()
    expect(wrapper.find('.spine-card').exists()).toBe(false)
    // 模式和目标同帧改变时，不要先滚到旧书或在下一帧再次跳动。
    expect(scroll.mock.contexts).toEqual([wrapper.findAll('.fallback-book')[1].element])
    expect(wrapper.emitted('center-change')?.at(-1)).toEqual([books[1]])
    await wrapper.setProps({ layoutMode: 'arc' })
    expect(scroll.mock.contexts.at(-1)).toBe(wrapper.findAll('.fallback-book')[1].element)
    expect(wrapper.emitted('select')).toHaveLength(1)
  } finally {
    wrapper.unmount()
    context.mockRestore()
    if (originalScroll) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', originalScroll)
    else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
  }
})
