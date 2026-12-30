import { flushPromises, shallowMount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { mangaSuwayomiApi, type SuwayomiSettings } from '@/api/mangaSuwayomi'
import Suwayomi from '../suwayomi.vue'

vi.mock('@/api/mangaSuwayomi', () => ({
  mangaSuwayomiApi: {
    getSettings: vi.fn(),
    saveSettings: vi.fn(),
    testConnection: vi.fn(),
    listSources: vi.fn(),
    search: vi.fn(),
    listLibrary: vi.fn(),
    updateLibrary: vi.fn(),
    getManga: vi.fn(),
    toggleLibrary: vi.fn(),
    getChapterPages: vi.fn(),
    updateProgress: vi.fn(),
    getDownloads: vi.fn(),
    enqueueDownloads: vi.fn(),
    controlDownloads: vi.fn(),
  },
}))

const settings: SuwayomiSettings = {
  enabled: true,
  base_url: 'http://suwayomi.local:4567',
  auth_mode: 'none',
  username: '',
  password_configured: false,
  token_configured: false,
  timeout: 20,
}

function mountPage() {
  return shallowMount(Suwayomi, {
    global: {
      renderStubDefaultSlot: true,
      stubs: {
        VTextField: { name: 'VTextField', props: ['modelValue', 'label', 'type'], template: '<input />' },
        VSelect: { name: 'VSelect', props: ['modelValue'], template: '<select />' },
        VSwitch: { name: 'VSwitch', props: ['modelValue'], template: '<button />' },
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(mangaSuwayomiApi.getSettings).mockResolvedValue(settings)
  vi.mocked(mangaSuwayomiApi.listSources).mockResolvedValue([])
  vi.mocked(mangaSuwayomiApi.listLibrary).mockResolvedValue({ categories: [], items: [] })
  vi.mocked(mangaSuwayomiApi.getDownloads).mockResolvedValue({ state: 'STOPPED', queue: [] })
})

it('读取配置后回显请求层解包后的业务数据', async () => {
  const wrapper = mountPage()
  try {
    await flushPromises()

    expect(wrapper.getComponent({ name: 'VSwitch' }).props('modelValue')).toBe(true)
    const baseUrlField = wrapper
      .findAllComponents({ name: 'VTextField' })
      .find(field => field.props('label') === '服务地址')
    expect(baseUrlField?.props('modelValue')).toBe(settings.base_url)
  } finally {
    wrapper.unmount()
  }
})

it('保存配置后显示成功提示并刷新启用状态', async () => {
  vi.mocked(mangaSuwayomiApi.saveSettings).mockResolvedValue({ ...settings, timeout: 30 })
  const wrapper = mountPage()
  try {
    await flushPromises()
    const saveButton = wrapper.findAllComponents({ name: 'VBtn' }).find(button => button.text() === '保存配置')

    await saveButton!.trigger('click')
    await flushPromises()

    expect(mangaSuwayomiApi.saveSettings).toHaveBeenCalledWith(
      expect.objectContaining({ enabled: true, base_url: settings.base_url }),
    )
    expect(wrapper.text()).toContain('配置已保存')
  } finally {
    wrapper.unmount()
  }
})

it.each([
  [true, '书架更新正在运行'],
  [false, '当前没有运行中的更新任务'],
] as const)('检查更新只发一次请求并显示服务端状态 %s', async (running, message) => {
  vi.mocked(mangaSuwayomiApi.updateLibrary).mockResolvedValue({ is_running: running })
  const wrapper = mountPage()
  try {
    await flushPromises()
    const button = wrapper.findAllComponents({ name: 'VBtn' }).find(btn => btn.text() === '检查更新')!
    await Promise.all([button.trigger('click'), button.trigger('click')])
    await flushPromises()
    expect(mangaSuwayomiApi.updateLibrary).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain(message)
  } finally {
    wrapper.unmount()
  }
})

it('测试连接成功后显示服务名和版本', async () => {
  vi.mocked(mangaSuwayomiApi.testConnection).mockResolvedValue({ name: 'Suwayomi', version: 'v2.0' })
  const wrapper = mountPage()
  try {
    await flushPromises()
    const testButton = wrapper.findAllComponents({ name: 'VBtn' }).find(button => button.text() === '测试连接')

    await testButton!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('连接成功（Suwayomi v2.0）')
  } finally {
    wrapper.unmount()
  }
})
