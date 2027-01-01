import { nextTick, onBeforeUnmount, ref } from 'vue'
import type { ShelfRuntime } from './shelfRuntime'
import type { ShelfMode } from './shelfState'
import type { ShelfLayoutMode } from './types'

/** 画布投影或降级书目提供的视口坐标，不随布局缩放重复乘 DPR。 */
export type BookOrigin = Pick<DOMRect, 'left' | 'top' | 'width' | 'height'>
type Approach = (mode: ShelfLayoutMode, id: string, done: (id?: string) => void) => (() => void) | undefined

/** 仅在跨场景时暂存一个降采样的二维画面。旧镜头离场后才挂载新场景。 */
export function useSceneHandoff(getRuntime: () => ShelfRuntime | undefined) {
  const pending = ref<ShelfMode>()
  const still = ref<HTMLCanvasElement>()
  let cancelFlight: (() => void) | undefined
  let unsubscribe: (() => void) | undefined
  let timeout: ReturnType<typeof setTimeout> | undefined
  let fade: Animation | undefined
  let revision = 0

  function cancel() {
    revision++
    clearTimeout(timeout)
    unsubscribe?.()
    unsubscribe = undefined
    cancelFlight?.()
    cancelFlight = undefined
    pending.value = undefined
    fade?.cancel()
    fade = undefined
    const canvas = still.value
    if (canvas && !canvas.hidden) {
      canvas.hidden = true
      canvas.width = canvas.height = 0
    }
  }

  function begin(mode: ShelfMode, id: string, approach: Approach | undefined, commit: (id: string) => void) {
    const runtime = getRuntime()
    const canvas = still.value
    if (!runtime?.canCapture || !canvas?.animate) return commit(id)
    const ticket = revision
    pending.value = mode
    function switchNow(anchor: string, frame?: HTMLCanvasElement) {
      if (ticket !== revision || !pending.value) return
      clearTimeout(timeout)
      unsubscribe?.()
      cancelFlight = undefined
      pending.value = undefined
      if (frame && frame.width && frame.height && canvas) {
        const factor = Math.min(1, 1440 / Math.max(frame.width, frame.height))
        canvas.width = Math.round(frame.width * factor)
        canvas.height = Math.round(frame.height * factor)
        try {
          const ctx = canvas.getContext('2d', { alpha: false })
          if (ctx) {
            ctx.drawImage(frame, 0, 0, canvas.width, canvas.height)
            canvas.hidden = false
          }
        } catch {
          // 驱动不允许复制或上下文丢失时，仍然完成本次模式选择。
          canvas.hidden = true
        }
      }
      commit(anchor)
      if (!canvas || canvas.hidden) return
      void nextTick(() => {
        if (ticket !== revision) return
        // 等新场景真正画出首帧再淡出，而非从异步组件开始加载时计时。
        timeout = setTimeout(cancel, 1200)
        unsubscribe = runtime!.afterFrame(() => {
          if (ticket !== revision) return
          clearTimeout(timeout)
          const scale = mode === 'modern-bookstore' ? 0.89 : 1.09
          fade = canvas.animate(
            [
              { opacity: 1, transform: 'scale(1)' },
              { opacity: 0, transform: `scale(${scale})` },
            ],
            {
              duration: 190,
              easing: 'cubic-bezier(.23,.65,.35,1)',
              fill: 'forwards',
            },
          )
          fade.onfinish = () => {
            if (ticket === revision) cancel()
          }
        })
      })
    }
    function capture(anchor = id) {
      if (ticket !== revision || !pending.value) return
      unsubscribe = runtime!.afterFrame(frame => switchNow(anchor, frame))
    }
    timeout = setTimeout(() => {
      cancelFlight?.()
      switchNow(id)
    }, 420)
    if (mode !== 'modern-bookstore') cancelFlight = approach?.(mode, id, capture)
    if (!cancelFlight) capture()
  }
  onBeforeUnmount(cancel)
  return { still, pending, begin, cancel }
}
