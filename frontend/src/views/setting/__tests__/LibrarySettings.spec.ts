import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import api from '@/api'
import LibrarySettings from '../LibrarySettings.vue'

vi.mock('@/api', () => ({ default: { get: vi.fn(), put: vi.fn() } }))

it('激活书库设置时才请求，切换标签保留编辑，保存时拆分目录与标签并保留其他配置', async () => {
  vi.mocked(api.get).mockResolvedValue({
    library_dirs: ['/old'],
    ingest_target_tags: [],
    storage_policy: 'seed',
    ingest_min_images: 5,
  })
  const wrapper = shallowMount(LibrarySettings, {
    props: { active: false },
    global: { renderStubDefaultSlot: true, stubs: { VTextarea: true, VTextField: true, VSelect: true, VSwitch: true } },
  })
  expect(api.get).not.toHaveBeenCalled()
  await wrapper.setProps({ active: true })
  await flushPromises()
  expect(wrapper.find('[role="status"]').exists()).toBe(false)
  wrapper.getComponent({ name: 'VTextarea' }).vm.$emit('update:modelValue', ' /books \n\n /comics ')
  const ingest = wrapper.findAll('nav button').find(button => button.text() === '下载与入库')!
  await ingest.trigger('click')
  expect(ingest.attributes('aria-pressed')).toBe('true')
  expect(wrapper.get('[role="status"]').text()).toContain('未保存')
  const tags = wrapper
    .findAllComponents({ name: 'VTextField' })
    .find(field => field.attributes('placeholder') === 'manga, 漫画')
  tags!.vm.$emit('update:modelValue', ' manga，漫画, , books ')
  await wrapper.setProps({ active: false })
  await wrapper.setProps({ active: true })
  expect(api.get).toHaveBeenCalledTimes(1)
  await wrapper
    .findAllComponents({ name: 'VBtn' })
    .find(btn => btn.text() === '保存设置')!
    .trigger('click')
  expect(api.put).toHaveBeenCalledWith(
    'manga/settings',
    {
      library_dirs: ['/books', '/comics'],
      ingest_target_tags: ['manga', '漫画', 'books'],
      storage_policy: 'seed',
      ingest_min_images: 5,
    },
    { feedback: 'all' },
  )
  await flushPromises()
  expect(wrapper.find('[role="status"]').exists()).toBe(false)
  wrapper.unmount()
})
