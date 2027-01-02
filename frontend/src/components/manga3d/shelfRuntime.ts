import { WebGLRenderer, NoToneMapping, PCFShadowMap, SRGBColorSpace } from 'three'
import { createCoverCache } from './coverCache'
import { resolveQuality, type Quality } from './shelfState'

/** 一次只让挂在主画布上的场景持有调度权。场景独占其模型，但不销毁共享上下文。 */
interface Layer {
  draw: FrameRequestCallback
  resize: () => void
  fallback: () => void
}

export function createShelfRuntime() {
  const covers = createCoverCache()
  let renderer: WebGLRenderer | undefined
  let active: Layer | undefined
  let observer: ResizeObserver | undefined
  let raf: number | undefined
  let restore: ReturnType<typeof setTimeout> | undefined
  let lastMotion = -Infinity
  let paused = false
  let unavailable = false
  // 在提交 WebGL 帧的同一任务内复制，避免开启 preserveDrawingBuffer。
  const painted = new Set<(canvas: HTMLCanvasElement) => void>()

  function cancel() {
    clearTimeout(restore)
    restore = undefined
    lastMotion = -Infinity
    if (raf !== undefined) cancelAnimationFrame(raf)
    raf = undefined
  }
  function lose(event: Event) {
    event.preventDefault()
    unavailable = true
    cancel()
    active?.fallback()
  }
  function resize() {
    active?.resize()
  }
  function schedule(layer: Layer) {
    if (layer !== active || unavailable || paused || document.hidden || raf !== undefined) return
    raf = requestAnimationFrame(time => {
      raf = undefined
      if (layer !== active || paused || document.hidden) return
      try {
        layer.draw(time)
      } catch (error) {
        if (import.meta.env.DEV) console.warn('3D 书架绘制失败，已切换至普通书架', error)
        layer.fallback()
        return
      }
      if (active === layer && renderer && painted.size) {
        const callbacks = [...painted]
        painted.clear()
        for (const done of callbacks) done(renderer.domElement)
      }
    })
  }
  function visibility() {
    covers.setPaused(paused || document.hidden)
    if (paused || document.hidden) cancel()
    else if (active) schedule(active)
  }
  function detach() {
    cancel()
    observer?.disconnect()
    window.removeEventListener('resize', resize)
    document.removeEventListener('visibilitychange', visibility)
    // 上下文丢失后，DOM 预览仍使用封面队列；不能让它随已释放的层永久暂停。
    covers.setPaused(false)
    renderer?.domElement.remove()
    active = undefined
  }
  function attach(host: HTMLElement, layer: Layer, quality: Quality, suspended = false) {
    if (unavailable) return
    const resolved = resolveQuality(quality)
    if (!renderer) {
      const canvas = document.createElement('canvas')
      canvas.style.cssText = 'display:block;width:100%;height:100%'
      try {
        const context = canvas.getContext('webgl2', {
          antialias: true,
          alpha: false,
          powerPreference: resolved === 'low' ? 'low-power' : 'default',
        })
        if (!context) throw new Error('WebGL2 unavailable')
        renderer = new WebGLRenderer({ canvas, context })
      } catch {
        unavailable = true
        return
      }
      canvas.addEventListener('webglcontextlost', lose)
    }
    if (active) detach()
    active = layer
    paused = suspended
    covers.setQuality(resolved)
    covers.setPaused(paused || document.hidden)
    // 归还到统一基线，避免书店的静态阴影和近景的色调映射污染对方。
    renderer.outputColorSpace = SRGBColorSpace
    renderer.toneMapping = NoToneMapping
    renderer.toneMappingExposure = 1
    renderer.shadowMap.enabled = resolved !== 'low'
    renderer.shadowMap.type = PCFShadowMap
    renderer.shadowMap.autoUpdate = true
    renderer.shadowMap.needsUpdate = true
    renderer.domElement.style.cursor = ''
    host.append(renderer.domElement)
    if (typeof ResizeObserver !== 'undefined') {
      observer ??= new ResizeObserver(resize)
      observer.observe(host)
    } else window.addEventListener('resize', resize)
    document.addEventListener('visibilitychange', visibility)
    let width = 0
    let height = 0
    let ratio = 0
    let profile = resolved
    // 仅改变绘制缓冲区，CSS 尺寸、投影和拾取坐标不随降采样抖动。
    function resolution(moving: boolean) {
      if (active !== layer || !renderer || !width || !height || unavailable || paused || document.hidden) return
      const now = performance.now()
      if (moving) lastMotion = now
      const reduced = now - lastMotion < 110
      const full = Math.min(window.devicePixelRatio || 1, { low: 1, standard: 1.5, high: 2 }[profile])
      const next = reduced ? full * (profile === 'high' ? 0.8 : 0.75) : full
      if (next !== ratio) {
        renderer.setDrawingBufferSize(width, height, next)
        ratio = next
      }
      // 快速连续操作只保留一个唤醒点，不为等待高清帧而空转。
      if (reduced && restore === undefined) {
        const wake = () => {
          const remaining = lastMotion + 110 - performance.now()
          if (remaining > 0) restore = setTimeout(wake, Math.ceil(remaining))
          else {
            restore = undefined
            schedule(layer)
          }
        }
        restore = setTimeout(wake, 110)
      } else if (!reduced && restore !== undefined) {
        clearTimeout(restore)
        restore = undefined
      }
    }
    return {
      renderer,
      resolution,
      setViewport(w: number, h: number, quality: Quality) {
        if (active !== layer) return
        if (width !== w || height !== h) ratio = 0
        width = w
        height = h
        profile = resolveQuality(quality)
        resolution(false)
        schedule(layer)
      },
      invalidate: () => schedule(layer),
      pause(value: boolean) {
        if (active !== layer || paused === value) return
        paused = value
        visibility()
      },
      release() {
        if (active === layer) detach()
      },
    }
  }
  return {
    covers,
    /** 可在目标场景异步挂载前订阅其首帧；调用者在切换中断时退订。 */
    afterFrame(done: (canvas: HTMLCanvasElement) => void) {
      painted.add(done)
      if (active) schedule(active)
      return () => painted.delete(done)
    },
    get canCapture() {
      return !!active && !paused && !unavailable && !document.hidden
    },
    attach,
    dispose() {
      painted.clear()
      unavailable = true
      detach()
      covers.dispose()
      if (!renderer) return
      renderer.domElement.removeEventListener('webglcontextlost', lose)
      const lost = renderer.getContext().isContextLost()
      renderer.dispose()
      if (!lost) renderer.forceContextLoss()
      renderer = undefined
    },
  }
}

export type ShelfRuntime = ReturnType<typeof createShelfRuntime>
