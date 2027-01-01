import type { WebGLInfo } from 'three'
import type { ShelfMode } from './shelfState'

/** 开发时显式开启，用浏览器 Performance 时间线采样，不引入额外渲染循环或书目数据。 */
const enabled = import.meta.env.DEV && new URLSearchParams(location.search).has('shelfMetrics')
let count = 0
export function sampleShelfFrame(mode: ShelfMode, info: WebGLInfo) {
  if (!enabled) return
  const { render, memory } = info
  if (count++ % 1800 === 0) performance.clearMarks('shelf-frame')
  performance.mark('shelf-frame', {
    detail: {
      mode,
      calls: render.calls,
      triangles: render.triangles,
      textures: memory.textures,
      geometries: memory.geometries,
    },
  })
}
