import * as THREE from 'three'
import { store, wallShelf } from './layout'

/** 只记录落脚点，不把移动中的插值帧写入浏览记录。 */
export interface WalkTarget {
  x: number
  z: number
  shelf?: number
}

export const eyeLevel = 1.6
const margin = 0.18
const limitX = store.width / 2 - wallShelf.depth - 0.33
const tables = [store.island, store.featured].map(table => ({
  side: Math.sign(table.x),
  edge: Math.abs(table.x) - table.width / 2 - margin,
  back: table.z - table.depth / 2 - margin,
  front: table.z + table.depth / 2 + margin,
}))

/** 将落脚点约束在过道内，避开桌沿、背墙、入口和左后方的花盆。 */
export function walkTarget(x: number, z: number): WalkTarget {
  z = THREE.MathUtils.clamp(z, store.backZ + 0.32, store.depth / 2 - 0.35)
  x = THREE.MathUtils.clamp(x, z < tables[0].back ? -2.62 : -limitX, limitX)
  for (const { side, edge, back, front } of tables) {
    if (x * side <= edge || z <= back || z >= front) continue
    if (x * side - edge < Math.min(z - back, front - z)) x = side * edge
    else z = z - back < front - z ? back : front
  }
  if (z <= tables[0].back) x = Math.max(-2.62, x)
  return { x, z }
}

// 展桌外侧空隙过窄，不作为通道。只要线段穿过展桌所在的深度区间，
// 就检查该段两个端点是否都在桌沿以内；沿桌沿走不算碰撞。
function clear(a: WalkTarget, b: WalkTarget) {
  const dz = b.z - a.z
  if (!dz) return true
  for (const { side, edge, back, front } of tables) {
    const min = Math.max(back, Math.min(a.z, b.z))
    const max = Math.min(front, Math.max(a.z, b.z))
    if (max <= min) continue
    const at = (z: number) => side * (a.x + ((z - a.z) / dz) * (b.x - a.x))
    if (Math.max(at(min), at(max)) > edge + 0.00001) return false
  }
  return true
}

/** 仅在点击时规划。直达受阻就沿两桌间的中轴绕行，省去逐帧碰撞检测。 */
export function walkRoute(from: THREE.Vector3, to: WalkTarget) {
  const start = walkTarget(from.x, from.z)
  const points = [start]
  if (!clear(start, to)) {
    const corners = tables.flatMap(({ back, front }) => [back, front])
      .filter(z => z > Math.min(start.z, to.z) && z < Math.max(start.z, to.z))
      .sort((a, b) => (to.z - start.z) * (a - b))
    for (const z of corners) points.push({ x: 0, z })
  }
  points.push(to)
  const route: THREE.Vector3[] = []
  for (let i = 0; i < points.length - 1; ) {
    let next = points.length - 1
    while (next > i + 1 && !clear(points[i], points[next])) next--
    const { x, z } = points[next]
    route.push(new THREE.Vector3(x, eyeLevel, z))
    i = next
  }
  return route
}
