import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { expect, it, vi } from 'vitest'
import { useVisiblePolling } from '../useVisiblePolling'

it('等待上一轮结束，隐藏页面不轮询，任务结束或卸载后停止', async () => {
  vi.useFakeTimers()
  let complete!: (again: boolean) => void
  const refresh = vi.fn(
    () =>
      new Promise<boolean>(resolve => {
        complete = resolve
      }),
  )
  const wrapper = mount(
    defineComponent({
      setup() {
        useVisiblePolling(refresh)()
        return () => h('div')
      },
    }),
  )
  await vi.advanceTimersByTimeAsync(10000)
  expect(refresh).toHaveBeenCalledTimes(1)
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  document.dispatchEvent(new Event('visibilitychange'))
  complete(true)
  await vi.advanceTimersByTimeAsync(4000)
  expect(refresh).toHaveBeenCalledTimes(1)
  hidden.mockReturnValue(false)
  document.dispatchEvent(new Event('visibilitychange'))
  await vi.advanceTimersByTimeAsync(2000)
  expect(refresh).toHaveBeenCalledTimes(2)
  complete(false)
  await vi.advanceTimersByTimeAsync(6000)
  expect(refresh).toHaveBeenCalledTimes(2)
  wrapper.unmount()
  expect(vi.getTimerCount()).toBe(0)
})
