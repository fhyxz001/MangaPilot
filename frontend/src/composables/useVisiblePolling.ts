import { onBeforeUnmount, onDeactivated, onActivated } from 'vue'

/** 请求结束后再计时；隐藏标签和缓存页面均暂停，不堆积并发请求。 */
export function useVisiblePolling(refresh: () => Promise<boolean>, interval = 2000) {
  let timer: ReturnType<typeof setTimeout> | undefined
  let busy = false
  let enabled = false
  let inactive = false
  let disposed = false
  let revision = 0

  function clear() {
    if (timer !== undefined) clearTimeout(timer)
    timer = undefined
  }

  function schedule() {
    clear()
    if (enabled && !busy && !inactive && !disposed && !document.hidden) timer = setTimeout(poll, interval)
  }

  async function poll() {
    const current = revision
    busy = true
    try {
      const again = await refresh()
      if (current === revision) enabled = again
    } catch {
      // 短暂断网后继续刷新，不能让轮询失效。
    } finally {
      busy = false
      schedule()
    }
  }
  document.addEventListener('visibilitychange', schedule)
  onActivated(() => {
    inactive = false
    schedule()
  })
  onDeactivated(() => {
    inactive = true
    clear()
  })
  onBeforeUnmount(() => {
    disposed = true
    document.removeEventListener('visibilitychange', schedule)
    clear()
  })
  return (active = true) => {
    revision++
    enabled = active
    schedule()
  }
}
