import { afterEach, expect, it, vi } from 'vitest'
import { createShelfRuntime } from '../shelfRuntime'

const gpu = vi.hoisted(() => ({ dispose: vi.fn(), forceContextLoss: vi.fn() }))
vi.mock('three', () => ({
  WebGLRenderer: class {
    domElement: HTMLCanvasElement
    shadowMap = {}
    setDrawingBufferSize = vi.fn()
    getContext = () => ({ isContextLost: () => false })
    dispose = gpu.dispose
    forceContextLoss = gpu.forceContextLoss
    constructor({ canvas }: { canvas: HTMLCanvasElement }) {
      this.domElement = canvas
    }
  },
  NoToneMapping: 0,
  SRGBColorSpace: 'srgb',
  PCFShadowMap: 1,
}))

function setup() {
  const context = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({} as WebGL2RenderingContext)
  const frames = new Map<number, FrameRequestCallback>()
  let id = 0
  vi.stubGlobal('requestAnimationFrame', (fn: FrameRequestCallback) => {
    frames.set(++id, fn)
    return id
  })
  vi.stubGlobal('cancelAnimationFrame', (key: number) => frames.delete(key))
  const runtime = createShelfRuntime()
  function mount(paused = false) {
    const host = document.createElement('div')
    const layer = { draw: vi.fn(), resize: vi.fn(), fallback: vi.fn() }
    const handle = runtime.attach(host, layer, 'standard', paused)!
    return { host, layer, handle }
  }
  return { context, frames, runtime, mount }
}
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})
it('移动期间只缩放一次，最后一次运动后补绘高清帧，释放时撤销唤醒', () => {
  vi.useFakeTimers()
  const { mount, frames, runtime } = setup()
  try {
    const { handle, layer } = mount()
    const size = vi.mocked(handle.renderer.setDrawingBufferSize)
    const full = Math.min(window.devicePixelRatio || 1, 1.5)
    handle.setViewport(800, 600, 'standard')
    expect(size).toHaveBeenLastCalledWith(800, 600, full)
    const draw = (moving: boolean) => {
      layer.draw.mockImplementation(() => handle.resolution(moving))
      const entries = [...frames.values()]
      frames.clear()
      entries.forEach(fn => fn(performance.now()))
    }
    draw(true)
    vi.advanceTimersByTime(60)
    handle.invalidate()
    draw(true)
    expect(size).toHaveBeenCalledTimes(2)
    expect(size).toHaveBeenLastCalledWith(800, 600, full * 0.75)
    vi.advanceTimersByTime(100)
    expect(frames.size).toBe(0)
    vi.advanceTimersByTime(11)
    expect(frames.size).toBe(1)
    draw(false)
    expect(size).toHaveBeenLastCalledWith(800, 600, full)
    expect(vi.getTimerCount()).toBe(0)
    handle.invalidate()
    draw(true)
    handle.release()
    expect(vi.getTimerCount()).toBe(0)
    expect(frames.size).toBe(0)
  } finally {
    runtime.dispose()
  }
})
it('仅主视口拥有上下文；旧层失效、异步回调和释放不会抢回画布', () => {
  const { mount, frames, context, runtime } = setup()
  try {
    const a = mount()
    a.handle.invalidate()
    a.handle.invalidate()
    expect(frames.size).toBe(1)
    const canvas = a.handle.renderer.domElement
    a.handle.renderer.shadowMap.autoUpdate = false
    a.handle.renderer.toneMappingExposure = 0.6
    a.handle.release()
    expect(frames.size).toBe(0)
    expect(gpu.dispose).not.toHaveBeenCalled()
    const b = mount()
    expect(context).toHaveBeenCalledTimes(1)
    expect(b.host.firstChild).toBe(canvas)
    expect(b.handle.renderer.shadowMap.autoUpdate).toBe(true)
    expect(b.handle.renderer.toneMappingExposure).toBe(1)
    a.handle.invalidate()
    a.handle.release()
    expect(frames.size).toBe(0)
    b.handle.invalidate()
    frames.forEach(fn => fn(10))
    expect(b.layer.draw).toHaveBeenCalledOnce()
    expect(a.layer.draw).not.toHaveBeenCalled()
  } finally {
    runtime.dispose()
    runtime.dispose()
  }
  expect(gpu.dispose).toHaveBeenCalledOnce()
  expect(gpu.forceContextLoss).toHaveBeenCalledOnce()
})
it('暂停和后台防止调度，失去上下文后后续场景直接降级', () => {
  const { mount, frames, context, runtime } = setup()
  try {
    const { handle, layer } = mount(true)
    handle.invalidate()
    expect(frames.size).toBe(0)
    handle.pause(false)
    expect(frames.size).toBe(1)
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(frames.size).toBe(0)
    hidden.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(frames.size).toBe(1)
    handle.renderer.domElement.dispatchEvent(new Event('webglcontextlost'))
    expect(layer.fallback).toHaveBeenCalledOnce()
    expect(frames.size).toBe(0)
    expect(mount().handle).toBeUndefined()
    expect(context).toHaveBeenCalledOnce()
  } finally {
    runtime.dispose()
  }
})
