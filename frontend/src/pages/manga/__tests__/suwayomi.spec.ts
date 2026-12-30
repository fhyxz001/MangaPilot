import { flushPromises, shallowMount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { mangaSuwayomiApi, type SuwayomiManga, type SuwayomiSettings } from '@/api/mangaSuwayomi'
import SuwayomiGrid from '@/components/manga/SuwayomiGrid.vue'
import MangaFollow from '@/components/manga/MangaFollow.vue'
import Suwayomi from '../suwayomi.vue'

const route = vi.hoisted(() => ({ query: { q: '' } }))
vi.mock('vue-router', async importOriginal => ({
  ...(await importOriginal<typeof import('vue-router')>()),
  useRoute: () => route,
}))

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
        VSelect: { name: 'VSelect', props: ['modelValue', 'items', 'label'], template: '<select />' },
        VAutocomplete: { name: 'VAutocomplete', props: ['modelValue'], template: '<select />' },
        VSwitch: { name: 'VSwitch', props: ['modelValue'], template: '<button />' },
      },
    },
  })
}

beforeEach(() => {
  route.query.q = ''
  vi.clearAllMocks()
  vi.mocked(mangaSuwayomiApi.getSettings).mockResolvedValue(settings)
  vi.mocked(mangaSuwayomiApi.listSources).mockResolvedValue([])
  vi.mocked(mangaSuwayomiApi.listLibrary).mockResolvedValue({ categories: [], items: [] })
  vi.mocked(mangaSuwayomiApi.getDownloads).mockResolvedValue({ state: 'STOPPED', queue: [] })
})

const book: SuwayomiManga = {
  id: 1,
  title: '星海',
  in_library: true,
  source_id: '1',
  chapter_count: 4,
  unread_count: 2,
  download_count: 1,
}

it('未启用时只展示配置，不访问漫画服务', async () => {
  vi.mocked(mangaSuwayomiApi.getSettings).mockResolvedValueOnce({ ...settings, enabled: false })
  const wrapper = mountPage()
  try {
    await flushPromises()
    expect(wrapper.get('[aria-current="page"]').text()).toBe('连接设置')
    expect(wrapper.findComponent(MangaFollow).exists()).toBe(true)
    expect(mangaSuwayomiApi.listLibrary).not.toHaveBeenCalled()
    expect(mangaSuwayomiApi.listSources).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('检查更新')
  } finally {
    wrapper.unmount()
  }
})

it('全局搜索进入在线检索时只填入关键词，不自动检索', async () => {
  route.query.q = '  星海  '
  const wrapper = mountPage()
  try {
    await flushPromises()
    expect(wrapper.get('[aria-current="page"]').text()).toBe('在线检索')
    expect(wrapper.findAllComponents({ name: 'VTextField' }).some(field => field.props('modelValue') === '星海')).toBe(
      true,
    )
    expect(mangaSuwayomiApi.search).not.toHaveBeenCalled()
  } finally {
    wrapper.unmount()
  }
})

it('切换分类后不允许早先的请求覆盖当前结果，分类 0 仍有效', async () => {
  type Library = Awaited<ReturnType<typeof mangaSuwayomiApi.listLibrary>>
  let complete!: (data: Library) => void
  vi.mocked(mangaSuwayomiApi.listLibrary)
    .mockReturnValueOnce(
      new Promise(resolve => {
        complete = resolve
      }),
    )
    .mockResolvedValueOnce({ categories: [], items: [book] })
  const wrapper = mountPage()
  try {
    await flushPromises()
    wrapper.getComponent({ name: 'VSelect' }).vm.$emit('update:modelValue', 0)
    await flushPromises()
    complete({ categories: [], items: [] })
    await flushPromises()
    expect(mangaSuwayomiApi.listLibrary).toHaveBeenLastCalledWith(0)
    expect(wrapper.getComponent(SuwayomiGrid).props('items')).toEqual([book])
  } finally {
    wrapper.unmount()
  }
})

it('翻页失败保留当前页，切源清空旧结果并按扩展能力限制最新模式', async () => {
  vi.mocked(mangaSuwayomiApi.listSources).mockResolvedValueOnce([
    { id: '1', name: '甲', lang: 'zh', supports_latest: true, is_nsfw: false },
    { id: '2', name: '乙', lang: 'zh', supports_latest: false, is_nsfw: false },
  ])
  vi.mocked(mangaSuwayomiApi.search)
    .mockResolvedValueOnce({ items: [book], has_next_page: true, page: 1 })
    .mockRejectedValueOnce(new Error('检索超时'))
  const wrapper = mountPage()
  try {
    await flushPromises()
    await wrapper.findAll('.sections button')[1].trigger('click')
    const mode = wrapper.findAllComponents({ name: 'VSelect' }).find(s => s.props('label') === '检索模式')!
    mode.vm.$emit('update:modelValue', 'latest')
    await flushPromises()
    const click = async (label: string) => {
      await wrapper
        .findAllComponents({ name: 'VBtn' })
        .find(btn => btn.text() === label)!
        .trigger('click')
      await flushPromises()
    }
    await click('检索')
    await click('下一页')
    expect(wrapper.text()).toContain('第 1 页')
    expect(wrapper.text()).toContain('检索超时')
    expect(wrapper.getComponent(SuwayomiGrid).props('items')).toEqual([book])
    wrapper.getComponent({ name: 'VAutocomplete' }).vm.$emit('update:modelValue', '2')
    await flushPromises()
    expect(mode.props('modelValue')).toBe('search')
    expect(wrapper.findComponent(SuwayomiGrid).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('下一页')
  } finally {
    wrapper.unmount()
  }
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
