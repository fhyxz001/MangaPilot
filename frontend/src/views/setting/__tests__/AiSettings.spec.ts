import { flushPromises, shallowMount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import api from '@/api'
import AiSettings from '../AiSettings.vue'
vi.mock('@/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
it('首次保存密钥、修改模型保留密钥，连接测试不传任何凭据', async () => {
  const info = { base_url: 'https://example.org/v1', model: 'sample', has_key: false }
  vi.mocked(api.get)
    .mockResolvedValueOnce(info)
    .mockResolvedValueOnce({ ...info, has_key: true })
    .mockResolvedValueOnce({ ...info, has_key: true, model: 'other' })
  const wrapper = shallowMount(AiSettings, {
    props: { active: true },
    global: {
      renderStubDefaultSlot: true,
      stubs: { VTextField: true, VCombobox: { name: 'VCombobox', props: ['items', 'modelValue'], template: '<div />' } },
    },
  })
  try {
    await flushPromises()
    const fields = wrapper.findAllComponents({ name: 'VTextField' })
    const modelField = wrapper.getComponent({ name: 'VCombobox' })
    fields[1].vm.$emit('update:modelValue', ' dummy ')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith(
      'system/env',
      { LLM_MODEL: 'sample', LLM_BASE_URL: info.base_url, LLM_API_KEY: 'dummy' },
      { feedback: 'silent' },
    )
    expect(wrapper.html()).not.toContain('dummy')
    modelField.vm.$emit('update:modelValue', 'other')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith(
      'system/env',
      { LLM_MODEL: 'other', LLM_BASE_URL: info.base_url },
      { feedback: 'silent' },
    )
    vi.mocked(api.post).mockResolvedValueOnce(['model-a', 'model-b'])
    await wrapper
      .findAllComponents({ name: 'VBtn' })
      .find(btn => btn.text() === '拉取模型')!
      .trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith(
      'manga/health/ai/models',
      { base_url: info.base_url },
      expect.anything(),
    )
    expect(modelField.props('items')).toEqual(['model-a', 'model-b'])
    await wrapper
      .findAllComponents({ name: 'VBtn' })
      .find(btn => btn.text() === '测试连接')!
      .trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith('manga/health/ai/test', {}, expect.anything())
    fields[0].vm.$emit('update:modelValue', 'http://other.example/v1')
    await wrapper.get('form').trigger('submit')
    expect(api.post).toHaveBeenCalledTimes(4)
  } finally {
    wrapper.unmount()
  }
})
