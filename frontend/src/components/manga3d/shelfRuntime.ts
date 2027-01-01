import { WebGLRenderer, NoToneMapping, PCFShadowMap, SRGBColorSpace } from 'three'
import { createCoverCache } from './coverCache'
import type { Quality } from './shelfState'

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
  let paused = false
  let unavailable = false
  // 在提交 WebGL 帧的同一任务内复制，避免开启 preserveDrawingBuffer。
  const painted = new Set<(canvas: HTMLCanvasElement) => void>()

  function cancel() {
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
    covers.setPaused(false)
    renderer?.domElement.remove()
    active = undefined
  }
  function attach(host: HTMLElement, layer: Layer, quality: Quality, suspended = false) {
    if (unavailable) return
    if (!renderer) {
      const canvas = document.createElement('canvas')
      canvas.style.cssText = 'display:block;width:100%;height:100%'
      try {
        const context = canvas.getContext('webgl2', {
          antialias: true,
          alpha: false,
          powerPreference: 'high-performance',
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
    covers.setQuality(quality)
    covers.setPaused(paused || document.hidden)
    // 归还到统一基线，避免书店的静态阴影和近景的色调映射污染对方。
    renderer.outputColorSpace = SRGBColorSpace
    renderer.toneMapping = NoToneMapping
    renderer.toneMappingExposure = 1
    renderer.shadowMap.enabled = quality !== 'low'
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
    return {
      renderer,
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
