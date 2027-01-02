import { flushPromises, shallowMount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import GlobalShelfOverlay from '../GlobalShelfOverlay.vue'
import { loadShelfPage } from '../catalog'
import { positions } from '../shelfState'

vi.mock('vue-router', () => ({ useRouter: () => ({}) }))
vi.mock('@/stores', () => ({ useGlobalSettingsStore: () => ({ get: () => true }) }))
vi.mock('../catalog', () => ({
  SHELF_PAGE_SIZE: 24,
  peekShelfPage: vi.fn(),
  peekExploreRecommendations: vi.fn(),
  loadExploreRecommendations: vi.fn(async () => []),
  loadShelfPage: vi.fn(async () => ({ books: [{ id: 'a' }, { id: 'b' }], total: 2 })),
}))
const view = { region: 'overview', yaw: 0.3, pitch: 0, zoom: 1 }
function mountShelf() {
  return shallowMount(GlobalShelfOverlay, {
    props: { initialMode: 'gallery', initialSource: 'local' },
    global: {
      stubs: {
        teleport: true,
        MangaShelf3D: { name: 'MangaShelf3D', props: ['layoutMode', 'focusId'], template: '<div />' },
        ModernBookstoreScene: {
          name: 'ModernBookstoreScene',
          props: ['initialView', 'focusId'],
          methods: { snapshot: () => view },
          template: '<div />',
        },
        BookPreview: { name: 'BookPreview', props: ['book'], template: '<div />' },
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
