import { flushPromises, shallowMount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import GlobalShelfOverlay from '../GlobalShelfOverlay.vue'
import {
  clearShelfCatalogCache,
  hydrateShelfVolumes,
  loadContinueBooks,
  loadExploreRecommendations,
  loadPinnedBooks,
  loadShelfPage,
} from '../catalog'
import { positions } from '../shelfState'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn(async () => undefined) }) }))
vi.mock('@/stores', () => ({ useGlobalSettingsStore: () => ({ get: () => true }) }))
vi.mock('../catalog', () => ({
  SHELF_PAGE_SIZE: 24,
  peekShelfPage: vi.fn(),
  prefetchShelfPage: vi.fn(),
  peekExploreRecommendations: vi.fn(),
  loadExploreRecommendations: vi.fn(async () => []),
  loadContinueBooks: vi.fn(async () => []),
  loadPinnedBooks: vi.fn(async () => []),
  hydrateShelfVolumes: vi.fn(async (books: unknown[]) => books),
  loadAuthors: vi.fn(async () => []),
  clearShelfCatalogCache: vi.fn(),
  loadShelfPage: vi.fn(async () => ({ books: [{ id: 'a', title: '甲' }, { id: 'b', title: '乙' }], total: 2 })),
}))

const view = { region: 'overview', yaw: 0.3, pitch: 0, zoom: 1 }
function mountShelf(props: { initialMode?: 'gallery' | 'modern-bookstore' } = {}) {
  return shallowMount(GlobalShelfOverlay, {
    props: { initialMode: props.initialMode ?? 'gallery', initialSource: 'local' },
    global: {
      stubs: {
        teleport: true,
        MangaShelf3D: {
          name: 'MangaShelf3D',
          props: ['layoutMode', 'focusId', 'books', 'still', 'quality', 'sensitivity'],
          methods: { focus: vi.fn(), resetView: vi.fn() },
          template: '<div />',
        },
        ModernBookstoreScene: {
          name: 'ModernBookstoreScene',
          props: [
            'initialView',
            'focusId',
            'books',
            'exploreBooks',
            'exploreSort',
            'featuredBooks',
            'featuredTitle',
            'still',
            'quality',
          ],
          methods: {
            snapshot: () => view,
            go: vi.fn(),
            goCategory: vi.fn(),
            back: vi.fn(() => false),
            focus: vi.fn(),
            openEditor: vi.fn(),
            reloadWall: vi.fn(),
          },
          template: '<div />',
        },
        BookPreview: {
          name: 'BookPreview',
          props: ['book', 'collectionLabel', 'position', 'count', 'initialAction'],
          methods: { back: vi.fn(() => false), turnTrial: vi.fn(() => false) },
          template: '<div />',
        },
      },
    },
  })
}
async function key(key: string, options: KeyboardEventInit = {}) {
  window.dispatchEvent(new KeyboardEvent('keydown', { key, ...options }))
  await nextTick()
}
afterEach(() => {
  positions.clear()
  localStorage.clear()
  vi.clearAllMocks()
  vi.useRealTimers()
})

it('书店与近景按书目联动，返回同一本时恢复视角，预览换书后以新书为准', async () => {
  const wrapper = mountShelf()
  const shelf = () => wrapper.getComponent({ name: 'MangaShelf3D' })
  const store = () => wrapper.getComponent({ name: 'ModernBookstoreScene' })
  try {
    await flushPromises()
    shelf().vm.$emit('center-change', { id: 'b' })
    await key('1')
    expect(store().props('focusId')).toBe('b')
    store().vm.$emit('open-layout', 'arc', { id: 'a' })
    await nextTick()
    expect(shelf().props()).toMatchObject({ focusId: 'a', layoutMode: 'arc' })
    await key('Escape')
    expect(store().props('initialView')).toEqual(view)
    await key('2')
    shelf().vm.$emit('select', { id: 'a' })
    await key('ArrowRight')
    await key('4')
    expect(shelf().props('layoutMode')).toBe('spine')
    await key('Escape')
    await key('Escape')
    expect(store().props('focusId')).toBe('b')
    expect(store().props('initialView')).toBeUndefined()
    await key('Escape')
    expect(shelf().props('layoutMode')).toBe('gallery')
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(loadShelfPage).toHaveBeenCalledTimes(1)
  } finally {
    wrapper.unmount()
  }
})

it('静置后可唤回控件，输入、组合键和搜索面板不抢数字键', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  const wrapper = mountShelf()
  try {
    await flushPromises()
    await vi.advanceTimersByTimeAsync(3000)
    await wrapper.get('.wake-handle').trigger('click')
    expect(wrapper.find('.quiet').exists()).toBe(false)
    await key('2', { ctrlKey: true })
    await key('1', { isComposing: true })
    await key('/')
    await key('4')
    expect(wrapper.getComponent({ name: 'MangaShelf3D' }).props('layoutMode')).toBe('gallery')
    await key('Escape')
    await key('4')
    expect(wrapper.getComponent({ name: 'MangaShelf3D' }).props('layoutMode')).toBe('arc')
  } finally {
    wrapper.unmount()
  }
})

it('推荐漫画预览上下本仅在推荐集合内切换，排序失败保留原列表并恢复原排序', async () => {
  const explore = [
    { id: 'explore-1', exploreComicId: '1', title: '推荐一' },
    { id: 'explore-2', exploreComicId: '2', title: '推荐二' },
  ]
  vi.mocked(loadExploreRecommendations).mockResolvedValueOnce(explore as never)
  const wrapper = mountShelf({ initialMode: 'modern-bookstore' })
  try {
    await flushPromises()
    const store = () => wrapper.getComponent({ name: 'ModernBookstoreScene' })
    const preview = () => wrapper.getComponent({ name: 'BookPreview' })
    store().vm.$emit('select', explore[0])
    await nextTick()
    expect(preview().props()).toMatchObject({ collectionLabel: '漫画推荐', position: 1, count: 2 })
    await key('ArrowRight')
    expect(preview().props('book')).toEqual(explore[1])
    await key('ArrowRight')
    expect(preview().props('book')).toEqual(explore[0])
    await key('Escape')

    vi.mocked(loadExploreRecommendations).mockRejectedValueOnce(new Error('network'))
    store().vm.$emit('change-explore-sort', 'score')
    await flushPromises()
    expect(store().props('exploreBooks')).toEqual(explore)
    expect(store().props('exploreSort')).toBe('sortpoint')
    expect(wrapper.text()).toContain('推荐列表切换失败')
  } finally {
    wrapper.unmount()
  }
})

it('空馆藏时仍挂载现代书店并展示非阻塞空状态，支持置顶撤销与匹配提示', async () => {
  vi.mocked(loadShelfPage).mockResolvedValueOnce({ books: [], total: 0 })
  vi.mocked(loadContinueBooks).mockResolvedValueOnce([])
  vi.mocked(loadPinnedBooks).mockResolvedValueOnce([])
  const wrapper = mountShelf({ initialMode: 'modern-bookstore' })
  try {
    await flushPromises()
    const store = wrapper.findComponent({ name: 'ModernBookstoreScene' })
    expect(store.exists()).toBe(true)
    expect(wrapper.find('.empty.non-blocking').exists()).toBe(true)

    const sample = { id: 'series-7', seriesId: 7, source: 'local', title: '新星', scraped: false, tags: ['恋爱'] }
    store.vm.$emit('select', sample)
    await nextTick()
    const preview = () => wrapper.getComponent({ name: 'BookPreview' })
    preview().vm.$emit('pin')
    await nextTick()
    expect(wrapper.text()).toContain('已加入个人精选')
    expect(wrapper.text()).toContain('撤销')

    preview().vm.$emit('metadata-changed', { ...sample, scraped: true })
    await nextTick()
    expect(clearShelfCatalogCache).toHaveBeenCalled()
    expect(wrapper.text()).toContain('已完成匹配')
    expect(wrapper.text()).toContain('查看位置')
  } finally {
    wrapper.unmount()
  }
})

it('Esc 按帮助→快捷菜单→预览→搜索→区域逐级返回，并触发卷册补齐', async () => {
  const wrapper = mountShelf({ initialMode: 'modern-bookstore' })
  try {
    await flushPromises()
    expect(hydrateShelfVolumes).toHaveBeenCalledTimes(1)
    const store = wrapper.getComponent({ name: 'ModernBookstoreScene' })

    store.vm.$emit('quick', { id: 'a', title: '甲', source: 'local', volumeLabel: '1 卷' }, { x: 100, y: 100 })
    await nextTick()
    expect(wrapper.find('.quick-menu').exists()).toBe(true)
    await key('Escape')
    expect(wrapper.find('.quick-menu').exists()).toBe(false)

    await key('?')
    expect(wrapper.find('.help-backdrop').exists()).toBe(true)
    await key('Escape')
    expect(wrapper.find('.help-backdrop').exists()).toBe(false)

    await key('/')
    expect(wrapper.find('.search-panel').exists()).toBe(true)
    await key('Escape')
    expect(wrapper.find('.search-panel').exists()).toBe(false)

    expect(wrapper.emitted('close')).toBeUndefined()
  } finally {
    wrapper.unmount()
  }
})
