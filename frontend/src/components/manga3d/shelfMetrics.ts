import type { WebGLInfo } from 'three'
import type { ShelfMode } from './shelfState'

/** 开发时显式开启，用浏览器 Performance 时间线采样，不引入额外渲染循环或书目数据。 */
const enabled = import.meta.env.DEV && new URLSearchParams(location.search).has('shelfMetrics')
let count = 0
let pending: { mode: ShelfMode; start: number; initial: boolean } | undefined

/** 后一次指令覆盖未到达的目标。只记录请求到目标布局首次提交的时间，不包含显示器扫描输出。 */
export function requestShelfFrame(mode?: ShelfMode, initial = false) {
  if (!enabled) return
  pending = mode ? { mode, start: performance.now(), initial } : undefined
}

export function sampleShelfFrame(mode: ShelfMode, info: WebGLInfo, dpr: number) {
  if (!enabled) return
  const { render, memory } = info
  const request = pending?.mode === mode ? pending : undefined
  if (request) pending = undefined
  if (count++ % 1800 === 0) performance.clearMarks('shelf-frame')
  performance.mark('shelf-frame', {
    detail: {
      mode,
      dpr,
      ...(request && { [request.initial ? 'firstMs' : 'switchMs']: performance.now() - request.start }),
      calls: render.calls,
      triangles: render.triangles,
      textures: memory.textures,
      geometries: memory.geometries,
    },
  })
}
