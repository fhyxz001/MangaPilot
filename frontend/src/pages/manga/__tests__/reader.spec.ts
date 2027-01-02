import { DOMWrapper, flushPromises, shallowMount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { nextTick, reactive } from 'vue'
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
  Reflect.deleteProperty(document, 'elementsFromPoint')
  localStorage.clear()
  sessionStorage.clear()
})

async function mountReader() {
  const wrapper = shallowMount(Reader, { global: { stubs: { teleport: false, VIcon: true } } })
  await flushPromises()
  const body = new DOMWrapper(document.body)
  return {
    get: body.get.bind(body),
    findAll: body.findAll.bind(body),
    /** 顶栏、底栏是否已收起。 */
    tucked: () => body.findAll('.chrome').map(bar => bar.classes().includes('tucked')),
    unmount: () => wrapper.unmount(),
  }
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

it('从右向左阅读时底栏按钮和进度条一起翻转，连续滚动保持原样', async () => {
  localStorage.setItem(globalKey, JSON.stringify({ rtl: true }))
  vi.mocked(readerApi.book).mockResolvedValueOnce({ ...book, page: 9 })
  const wrapper = await mountReader()
  const titles = () => wrapper.findAll('.bottom > button').map(button => button.attributes('title'))
  try {
    expect(titles()).toEqual(['下一页', '上一页'])
    expect(wrapper.get('.bottom input').attributes('dir')).toBe('rtl')
    await wrapper.get('[title="下一页"]').trigger('click')
    expect(wrapper.get('img').attributes('alt')).toBe('第 10 页')
    expect(titles()).toEqual(['读完本卷', '上一页'])
    expect(wrapper.get('[title="读完本卷"]').text()).toBe('读完')
    await wrapper.get('[title="目录与设置"]').trigger('click')
    await wrapper.get('aside select:has(option[value="scroll"])').setValue('scroll')
    expect(titles()).toEqual(['上一页', '读完本卷'])
    expect(wrapper.get('.bottom input').attributes('dir')).toBeUndefined()
  } finally {
    wrapper.unmount()
  }
})

it('工具栏停留后自动隐藏，翻页立即隐藏，使用中保持显示', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.mocked(readerApi.book).mockResolvedValueOnce({ ...book, page: 3 })
  const wrapper = await mountReader()
  const fire = async (event: Event) => {
    wrapper.get('.viewport').element.dispatchEvent(event)
    await nextTick()
  }
  const clickCenter = () => fire(new MouseEvent('click', { bubbles: true, clientX: window.innerWidth / 2 }))
  const moveTo = (clientY: number) => fire(new MouseEvent('pointermove', { bubbles: true, clientY }))
  const wait = async (ms: number) => {
    vi.advanceTimersByTime(ms)
    await nextTick()
  }
  try {
    await wait(2900)
    expect(wrapper.tucked()).toEqual([false, false])
    await wait(200)
    expect(wrapper.tucked()).toEqual([true, true])
    expect(wrapper.get('[role="status"]').text()).toBe('点击画面中央显示工具栏')

    // 底栏翻页重新计时，第二次隐藏不再提示。
    await clickCenter()
    await wrapper.get('[title="下一页"]').trigger('click')
    expect(wrapper.get('img').attributes('alt')).toBe('第 4 页')
    await wait(2900)
    expect(wrapper.tucked()).toEqual([false, false])
    await wait(200)
    expect(wrapper.tucked()).toEqual([true, true])
    expect(wrapper.findAll('[role="status"]')).toHaveLength(0)

    await clickCenter()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }))
    await nextTick()
    expect(wrapper.get('img').attributes('alt')).toBe('第 5 页')
    expect(wrapper.tucked()).toEqual([true, true])

    await moveTo(5)
    await wait(6100)
    expect(wrapper.tucked()).toEqual([false, false])
    await moveTo(window.innerHeight / 2)
    await wait(3100)
    expect(wrapper.tucked()).toEqual([true, true])

    await clickCenter()
    await wrapper.get('[title="目录与设置"]').trigger('click')
    await wait(6100)
    expect(wrapper.tucked()).toEqual([false, false])
  } finally {
    wrapper.unmount()
  }
})

it('连续滚动恢复位置时不收起工具栏，读者向下滚动后收起，到卷末再露出', async () => {
  localStorage.setItem(globalKey, JSON.stringify({ mode: 'scroll' }))
  document.elementsFromPoint = () => []
  vi.spyOn(HTMLElement.prototype, 'offsetTop', 'get').mockReturnValue(800)
  const wrapper = await mountReader()
  const view = wrapper.get('.viewport').element
  Object.defineProperties(view, { scrollHeight: { value: 3000 }, clientHeight: { value: 600 } })
  const scroll = async () => {
    view.dispatchEvent(new Event('scroll'))
    await new Promise(resolve => requestAnimationFrame(resolve))
    await nextTick()
  }
  try {
    expect(view.scrollTop).toBe(800)
    await scroll()
    expect(wrapper.tucked()).toEqual([false, false])
    view.scrollTop = 1000
    await scroll()
    expect(wrapper.tucked()).toEqual([true, true])
    view.scrollTop = 2400
    await scroll()
    expect(wrapper.tucked()).toEqual([false, false])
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
