import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { beforeAll, expect, it, vi } from 'vitest'
import BookstoreScene from '../BookstoreScene.vue'
import type { ShelfBookData } from '../types'

beforeAll(() => {
  // jsdom 未实现 WebGL2 上下文，显式返回 null 以验证无 WebGL 降级分支且避免控制台噪音。
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
})

vi.mock('../coverArt', () => {
  const canvas = () => {
    const el = document.createElement('canvas')
    el.width = 120
    el.height = 172
    return el
  }
  return {
    generateFrontCoverCanvas: canvas,
    generateSpineCanvas: canvas,
    generateObiFrontCanvas: canvas,
    generateObiSpineCanvas: canvas,
    generateObiBackCanvas: canvas,
    drawRealImageOnFrontCover: vi.fn(),
    drawRealImageOnSpine: vi.fn(),
    isUnreadBook: (item: { progress?: number }) => !(item.progress && item.progress > 0),
    getObiPalette: () => ({ bg: '#b93a32', fg: '#faf6ee', accent: '#f3d48c', muted: '#faf6ee' }),
  }
})

const books: ShelfBookData[] = Array.from({ length: 10 }, (_, i) => ({
  id: `series-${i + 1}`,
  seriesId: i + 1,
  title: `漫画 ${i + 1}`,
  volumeLabel: `${i + 1} 卷`,
  volumeNumber: String(i + 1).padStart(2, '0'),
  author: '作者',
  publisher: '出版社',
  summary: '',
  accent: '#b6392f',
  secondaryAccent: '#faf0da',
  bgPrimary: '#24313f',
  bgSecondary: '#54687a',
  artKind: 'torii',
  coverUrl: i % 2 === 0 ? `/mock/${i}.jpg` : null,
  progress: i === 0 ? 0.5 : undefined,
}))

it('无 WebGL 环境降级为日式书店货架并支持悬浮与点选事件', async () => {
  const wrapper = mount(BookstoreScene, {
    props: {
      books,
      mood: 'alabaster',
      quality: 'standard',
      focusId: books[2].id,
    },
  })
  try {
    await nextTick()
    expect(wrapper.find('.bookstore-fallback').exists()).toBe(true)
    expect(wrapper.find('.signboard__title').text()).toBe('漫画書店')

    const items = wrapper.findAll('.shop-book')
    expect(items).toHaveLength(books.length)
    // 未读书籍展示新刊腰封，已读（有进度）书籍不展示
    expect(items[0].find('.shop-book__obi').exists()).toBe(false)
    expect(items[1].find('.shop-book__obi').exists()).toBe(true)

    await items[2].trigger('mouseenter')
    expect(wrapper.emitted('hover-change')?.[0]).toEqual([books[2]])

    await items[2].trigger('mouseleave')
    expect(wrapper.emitted('hover-change')?.[1]).toEqual([null])

    await items[4].trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual([books[4]])

    // 切换夜间胡桃木主题更新容器修饰类
    await wrapper.setProps({ mood: 'obsidian' })
    expect(wrapper.classes()).toContain('bookstore-stage--obsidian')
  } finally {
    wrapper.unmount()
  }
})

it('空书单时不报错且降级书架保持看板可见', async () => {
  const wrapper = mount(BookstoreScene, {
    props: {
      books: [],
      mood: 'obsidian',
      quality: 'low',
    },
  })
  try {
    await nextTick()
    expect(wrapper.find('.bookstore-fallback').exists()).toBe(true)
    expect(wrapper.findAll('.shop-book')).toHaveLength(0)
    expect(wrapper.find('.signboard__title').text()).toBe('漫画書店')
  } finally {
    wrapper.unmount()
  }
})
