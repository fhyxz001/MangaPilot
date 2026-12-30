import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import api from '@/api'
import Shelf from '../index.vue'

vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

it('书架翻页后搜索回到首页，扫描结束前仅轮询状态，结束后刷新列表与统计', async () => {
  vi.useFakeTimers()
  const calls: string[] = []
  let scans = 0
  vi.mocked(api.get).mockImplementation(async path => {
    calls.push(path)
    if (path === 'manga/stats') return { scan: { running: false }, scrape: { running: false } }
    if (path === 'manga/series') return { items: [], total: 60 }
    if (path === 'manga/scan/status') return { running: ++scans === 1 }
    throw new Error(`意外请求：${path}`)
  })
  vi.mocked(api.post).mockResolvedValue({ running: true })
  const wrapper = shallowMount(Shelf, {
    global: {
      renderStubDefaultSlot: true,
      stubs: { VTextField: true, VSelect: true, VCombobox: true, VSwitch: true, VTextarea: true },
    },
  })
  try {
    await flushPromises()
    wrapper.getComponent({ name: 'VPagination' }).vm.$emit('update:modelValue', 2)
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('manga/series', { params: expect.objectContaining({ page: 2 }) })
    const field = wrapper.getComponent({ name: 'VTextField' })
    field.vm.$emit('update:modelValue', '测试')
    await field.trigger('keyup.enter')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('manga/series', {
      params: expect.objectContaining({ page: 1, q: '测试' }),
    })
    const scan = wrapper.findAllComponents({ name: 'VBtn' }).find(button => button.text() === '增量扫描')
    expect(scan).toBeDefined()
    calls.length = 0
    await scan!.trigger('click')
    await vi.advanceTimersByTimeAsync(2000)
    expect(calls).toEqual(['manga/scan/status'])
    await vi.advanceTimersByTimeAsync(4000)
    expect(calls).toEqual(['manga/scan/status', 'manga/scan/status', 'manga/stats', 'manga/series'])
  } finally {
    wrapper.unmount()
  }
})
