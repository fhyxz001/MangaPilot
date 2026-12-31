import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import api from '@/api'
import LibraryHealth from '@/components/manga/LibraryHealth.vue'
import Manage from '../manage.vue'

const { query, push } = vi.hoisted(() => ({ query: { ids: '7,7,9', tab: 'health' }, push: vi.fn() }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query }), useRouter: () => ({ push }) }))
vi.mock('@/api', () => ({ default: { get: vi.fn() } }))
vi.mock('@/components/manga/BatchRename.vue', () => ({
  default: { name: 'BatchRename', props: ['seriesIds'], template: '<div/>' },
}))
const global = {
  renderStubDefaultSlot: true,
  stubs: {
    VCard: true,
    VBtn: true,
    VAlert: true,
    RouterLink: true,
    VIcon: true,
    VSpacer: true,
    VChip: true,
    VSelect: { name: 'VSelect', props: ['modelValue', 'items'], template: '<select />' },
    VProgressLinear: true,
  },
}

it('自动定位首个有记录的类别，按问题切换条目', async () => {
  const counts = { series: 3, items: 4, corrupt: 0, cover: 1, author: 1 }
  vi.mocked(api.get).mockImplementation(async (_, config) => ({
    counts,
    rows:
      config?.params.issue === 'corrupt'
        ? []
        : [{ title: config?.params.issue === 'cover' ? '缺封面作品' : '缺作者作品', id: 1, series_id: 1 }],
  }))
  const wrapper = shallowMount(LibraryHealth, { global })
  await flushPromises()
  expect(wrapper.text()).toContain('缺封面作品')
  expect(wrapper.findAll('button')).toHaveLength(2)
  await wrapper.findAll('button')[1].trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('缺作者作品')
  expect(wrapper.text()).not.toContain('缺封面作品')
  wrapper.unmount()
})

it('切换管理工具保留系列选择，批量操作去重', async () => {
  const wrapper = shallowMount(Manage, { global })
  expect(wrapper.getComponent({ name: 'BatchRename' }).props('seriesIds')).toEqual([7, 9])
  wrapper.getComponent({ name: 'VSelect' }).vm.$emit('update:modelValue', 'identify')
  await flushPromises()
  expect(push).toHaveBeenCalledWith({ path: '/manga/manage', query: { tab: 'identify', ids: '7,7,9' } })
  wrapper.unmount()
})

it.each(['versions', 'quality'])('已移除面板 %s 的旧链接回退到待处理事项', tab => {
  query.tab = tab
  const wrapper = shallowMount(Manage, { global })
  try {
    const picker = wrapper.getComponent({ name: 'VSelect' })
    expect(picker.props('modelValue')).toBe('health')
    expect((picker.props('items') as { value: string }[]).map(option => option.value)).toEqual([
      'health',
      'stats',
      'collection',
      'identify',
    ])
  } finally {
    wrapper.unmount()
    query.tab = 'health'
  }
})

it('非法选择不允许回退到全库批量操作', () => {
  query.ids = '0,9'
  const wrapper = shallowMount(Manage, { global })
  expect(wrapper.text()).toContain('选择范围无效')
  expect(wrapper.findComponent({ name: 'BatchRename' }).exists()).toBe(false)
  wrapper.unmount()
  query.ids = '7,7,9'
})
