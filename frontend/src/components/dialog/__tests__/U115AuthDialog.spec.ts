import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import U115AuthDialog from '../U115AuthDialog.vue'

const mocks = vi.hoisted(() => ({ manage: vi.fn(), draw: vi.fn() }))
vi.mock('@/api/manage', () => ({ manageStorage: mocks.manage }))
vi.mock('qrcode', () => ({ default: { toDataURL: mocks.draw } }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vuetify', () => ({ useDisplay: () => ({ mdAndUp: { value: true } }) }))

function render() {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  mocks.draw.mockResolvedValue('data:image/png;base64,AA==')
  const slot = { template: '<div><slot /></div>' }
  return mount(U115AuthDialog, {
    props: { storage: 'u115-2', conf: {} },
    global: {
      stubs: {
        VDialog: slot,
        VDialogCloseBtn: true,
        VCard: slot,
        VCardItem: true,
        VIcon: true,
        VCardTitle: true,
        VCardText: slot,
        VCardActions: slot,
        VBtn: { template: '<button><slot /></button>' },
        VAlert: true,
        VProgressCircular: true,
        VDivider: true,
        VSpacer: true,
      },
    },
  })
}

afterEach(() => {
  vi.resetAllMocks()
  vi.useRealTimers()
})

it('在当前实例生成二维码，扫码确认成功后停止轮询', async () => {
  mocks.manage
    .mockResolvedValueOnce({ codeContent: 'qr-data' })
    .mockResolvedValueOnce({ status: 1 })
    .mockResolvedValueOnce({ status: 2 })
  const wrapper = render()
  try {
    await flushPromises()
    expect(mocks.draw).toHaveBeenCalledWith('qr-data', expect.any(Object))
    expect(wrapper.get('img').attributes('src')).toMatch(/^data:image/)
    await vi.advanceTimersByTimeAsync(2000)
    expect(wrapper.emitted('done')).toBeUndefined()
    await vi.advanceTimersByTimeAsync(6000)
    expect(wrapper.emitted('done')).toHaveLength(1)
    expect(mocks.manage.mock.calls.map(call => call.slice(0, 2))).toEqual([
      ['u115-2', 'generate_qrcode'],
      ['u115-2', 'check_login'],
      ['u115-2', 'check_login'],
    ])
  } finally {
    wrapper.unmount()
  }
})

it('二维码失效后停止轮询，刷新后重新申请，卸载时取消定时器', async () => {
  mocks.manage
    .mockResolvedValueOnce({ codeContent: 'old' })
    .mockResolvedValueOnce({ status: -2 })
    .mockResolvedValueOnce({ codeContent: 'new' })
  const wrapper = render()
  try {
    await flushPromises()
    await vi.advanceTimersByTimeAsync(6000)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(mocks.manage).toHaveBeenCalledTimes(2)
    await wrapper.findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(mocks.draw).toHaveBeenLastCalledWith('new', expect.any(Object))
  } finally {
    wrapper.unmount()
  }
  await vi.advanceTimersByTimeAsync(4000)
  expect(mocks.manage).toHaveBeenCalledTimes(3)
})
