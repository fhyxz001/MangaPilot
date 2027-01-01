import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import SearchBarDialog from '../SearchBarDialog.vue'

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  local: vi.fn(),
  cloud: vi.fn(),
  user: {
    superUser: true,
    userID: 3,
    permissions: { search: true, manage: false, features: { 'search.resource': false } },
  },
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: mocks.push }) }))
vi.mock('@/stores', () => ({
  useUserStore: () => mocks.user,
  useGlobalSettingsStore: () => ({ get: () => true }),
}))
vi.mock('@/api/manga', () => ({ mangaApi: { listSeries: mocks.local } }))
vi.mock('@/api/mangaU115', () => ({ mangaU115Api: { listIndexSeries: mocks.cloud } }))

function render() {
  return mount(SearchBarDialog, {
    props: { modelValue: true },
    global: {
      stubs: { VDialog: { template: '<div><slot /></div>' }, VCard: { template: '<div><slot /></div>' }, VIcon: true },
    },
  })
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  mocks.user.superUser = true
  mocks.local.mockResolvedValue({ items: [{ id: 5, title: '星海', item_count: 3 }] })
  mocks.cloud.mockResolvedValue({ items: [{ id: 9, title: '星海传', book_count: 8 }] })
})
afterEach(() => {
  vi.clearAllMocks()
  vi.useRealTimers()
  localStorage.removeItem('mp-search-history:3')
})

it('输入法选词不提交；快速输入只查询最后一次，键盘选中云书架系列后保留历史', async () => {
  const wrapper = render()
  try {
    const input = wrapper.get('input')
    await input.trigger('compositionstart')
    await input.setValue('xing')
    await input.trigger('keydown', { key: 'Enter', ctrlKey: true })
    await vi.advanceTimersByTimeAsync(300)
    expect(mocks.push).not.toHaveBeenCalled()
    expect(mocks.local).not.toHaveBeenCalled()
    await input.trigger('compositionend')
    await input.setValue('星')
    await input.setValue(' 星海 ')
    await vi.advanceTimersByTimeAsync(300)
    expect(mocks.local).toHaveBeenCalledTimes(1)
    expect(mocks.cloud).toHaveBeenCalledWith({ q: '星海', page: 1, count: 5 })
    expect(wrapper.get('[aria-label="本地书架"]').text()).toContain('星海')
    expect(wrapper.get('[aria-label="115 云书架"]').text()).toContain('星海传')
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    expect(mocks.push).toHaveBeenCalledWith({ path: '/manga/115', query: { series: 9 } })
    expect(wrapper.get('[aria-label="最近搜索"]').text()).toContain('星海')
    await wrapper.get('.clear-history button').trigger('click')
    expect(localStorage.getItem('mp-search-history:3')).toBeNull()
  } finally {
    wrapper.unmount()
  }
})

it('丢弃过期结果，云端错误不阻塞本地详情，关闭后不发延时请求', async () => {
  let resolve!: (value: unknown) => void
  mocks.local.mockReturnValueOnce(
    new Promise(done => {
      resolve = done
    }),
  )
  mocks.cloud.mockRejectedValue(new Error('offline'))
  const wrapper = render()
  try {
    const input = wrapper.get('input')
    await input.setValue('旧')
    await vi.advanceTimersByTimeAsync(300)
    await input.setValue('星海')
    await vi.advanceTimersByTimeAsync(300)
    resolve({ items: [{ id: 1, title: '旧记录' }] })
    await flushPromises()
    expect(wrapper.text()).not.toContain('旧记录')
    expect(wrapper.text()).toContain('115 索引暂时不可用')
    await input.trigger('keydown', { key: 'Enter' })
    expect(mocks.push).toHaveBeenCalledWith({ path: '/manga/detail', query: { id: 5 } })
    await input.setValue('新')
    await input.trigger('keydown', { key: 'Escape' })
    await vi.advanceTimersByTimeAsync(300)
    expect(mocks.local).toHaveBeenCalledTimes(2)
  } finally {
    wrapper.unmount()
  }
})

it('无本地管理和资源搜索权限时不请求索引，不显示受限页面或允许快捷键跳转', async () => {
  mocks.user.superUser = false
  const wrapper = render()
  try {
    expect(wrapper.text()).not.toContain('navItems.settings')
    const input = wrapper.get('input')
    await input.setValue('星海')
    await vi.advanceTimersByTimeAsync(300)
    await input.trigger('keydown', { key: 'Enter', ctrlKey: true })
    expect(mocks.local).not.toHaveBeenCalled()
    expect(mocks.cloud).not.toHaveBeenCalled()
    expect(mocks.push).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})

it('无结果时普通回车不发起外部搜索，显式 Ctrl+Enter 才跳转资源页', async () => {
  mocks.local.mockResolvedValue({ items: [] })
  mocks.cloud.mockResolvedValue({ items: [] })
  const wrapper = render()
  try {
    const input = wrapper.get('input')
    await input.setValue('星海')
    await vi.advanceTimersByTimeAsync(300)
    await input.trigger('keydown', { key: 'Enter' })
    expect(mocks.push).not.toHaveBeenCalled()
    await input.trigger('keydown', { key: 'Enter', ctrlKey: true })
    expect(mocks.push).toHaveBeenCalledWith({ path: '/resource', query: { keyword: '星海' } })
    await input.setValue('星海')
    await wrapper.get('#mp-search-tracking').trigger('click')
    expect(mocks.push).toHaveBeenCalledWith({ path: '/manga/suwayomi', query: { q: '星海' } })
  } finally {
    wrapper.unmount()
  }
})
