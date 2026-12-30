import { DOMWrapper, flushPromises, shallowMount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { readerApi, type ReaderBook } from '@/api/mangaReader'
import Reader from '../reader.vue'

const route = reactive({ path: '/manga/reader', query: {} as Record<string, string> })
const replace = vi.fn()
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ replace }) }))
vi.mock('@/api/mangaReader', () => ({ readerApi: { book: vi.fn(), save: vi.fn(), page: () => '/test.png' } }))

const parts = [
  { id: 1, title: '第一卷' },
  { id: 2, title: '第二卷' },
]
const book: ReaderBook = {
  ...parts[0],
  series: '系列',
  series_id: 42,
  total: 10,
  page: 10,
  revision: 3,
  finished: false,
  version: 'v1',
  bookmarks: [],
  parts,
}
const globalKey = 'mp-reader-settings-v1'

beforeEach(() => {
  vi.clearAllMocks()
  // 测试 DOM 无原生模态行为，只模拟 dialog 的 open 属性。
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  route.query = { id: '1' }
  vi.mocked(readerApi.book).mockImplementation(async id => ({ ...book, ...parts[id - 1] }))
  vi.mocked(readerApi.save).mockResolvedValue({ saved: true, revision: 4 })
})

afterEach(() => {
  Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal')
  Reflect.deleteProperty(HTMLDialogElement.prototype, 'close')
  localStorage.clear()
})

async function mountReader() {
  const wrapper = shallowMount(Reader, { global: { stubs: { teleport: false, VIcon: true } } })
  await flushPromises()
  const body = new DOMWrapper(document.body)
  return { get: body.get.bind(body), unmount: () => wrapper.unmount() }
}

it('从详情重读只消费一次标记，并按最新版本保存第一页', async () => {
  route.query.restart = '1'
  vi.mocked(readerApi.book).mockResolvedValueOnce({ ...book, finished: true })
  const wrapper = await mountReader()
  try {
    expect(replace).toHaveBeenCalledWith({ path: route.path, query: { id: '1', restart: undefined } })
    expect(wrapper.get('img').attributes('alt')).toBe('第 1 页')
  } finally {
    wrapper.unmount()
  }
  expect(readerApi.save).toHaveBeenCalledWith(1, { page: 1, revision: 3, finished: false }, undefined)
})

it('云端卷末先保存再展示面板，键盘不误翻，切卷保留目录', async () => {
  const cloud = { source: '115', cid: '99' }
  route.query = { id: '1', ...cloud }
  const wrapper = await mountReader()
  try {
    await wrapper.get('[title="读完本卷"]').trigger('click')
    await flushPromises()
    expect(readerApi.save).toHaveBeenCalledWith(1, { revision: 3, page: 10, finished: true }, cloud)
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }))
    expect(wrapper.get('img').attributes('alt')).toBe('第 10 页')
    expect(replace).not.toHaveBeenCalled()
    await wrapper.get('.end-primary').trigger('click')
    await flushPromises()
    expect(replace).toHaveBeenCalledWith({ path: route.path, query: { id: '2', ...cloud } })
  } finally {
    wrapper.unmount()
  }
})

it('卷末遇到写入冲突时不切卷、不遮挡进度选择', async () => {
  vi.mocked(readerApi.save).mockResolvedValueOnce({ saved: false, page: 6, revision: 4, finished: false })
  const wrapper = await mountReader()
  try {
    await wrapper.get('[title="读完本卷"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
    expect(wrapper.get('[role="alert"]').text()).toContain('另一设备已读至第 6 页')
    expect(replace).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})

it('系列偏好跨卷保留，关闭时恢复全局配置', async () => {
  localStorage.setItem(globalKey, JSON.stringify({ tone: 'gray' }))
  const wrapper = await mountReader()
  try {
    await wrapper.get('[title="目录与设置"]').trigger('click')
    await wrapper.get('.pref-scope input').setValue(true)
    await wrapper.get('aside select:has(option[value="paper"])').setValue('paper')
    route.query.id = '2'
    await flushPromises()
    expect(wrapper.get('.mp-reader').classes()).toContain('paper')
    await wrapper.get('[title="目录与设置"]').trigger('click')
    await wrapper.get('.pref-scope input').setValue(false)
    expect(wrapper.get('.mp-reader').classes()).toContain('gray')
    expect(localStorage.getItem(`${globalKey}:series:42`)).toBeNull()
  } finally {
    wrapper.unmount()
  }
})
