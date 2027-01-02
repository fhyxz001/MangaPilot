import * as THREE from 'three'
import { store, wallShelf } from './layout'

/** 只记录落脚点，不把移动中的插值帧写入浏览记录。 */
export interface WalkTarget {
  x: number
  z: number
  shelf?: number
}

export interface ObstacleBounds {
  x: number
  z: number
  radius: number
}

export type ApproachRegion = 'overview' | 'island' | 'featured' | 'leftShelf' | 'rightShelf' | 'wall' | 'standee'

export interface ApproachPose extends WalkTarget {
  yaw: number
  pitch: number
}

export const eyeLevel = 1.6
export const walkSpeed = 2.6
const margin = 0.18
const standeeMargin = 0.24
const limitX = store.width / 2 - wallShelf.depth - 0.33
const tables = [store.island, store.featured].map(table => ({
  side: Math.sign(table.x),
  edge: Math.abs(table.x) - table.width / 2 - margin,
  back: table.z - table.depth / 2 - margin,
  front: table.z + table.depth / 2 + margin,
}))

function clampRoomAndTables(x: number, z: number): WalkTarget {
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

function insideStandee(x: number, z: number, standeeBounds?: ObstacleBounds | null) {
  if (!standeeBounds || standeeBounds.radius <= 0) return false
  return Math.hypot(x - standeeBounds.x, z - standeeBounds.z) < standeeBounds.radius + standeeMargin - 0.0001
}

function pushOutOfStandee(x: number, z: number, standeeBounds?: ObstacleBounds | null): WalkTarget {
  if (!standeeBounds || standeeBounds.radius <= 0) return { x, z }
  const minDist = standeeBounds.radius + standeeMargin
  const dx = x - standeeBounds.x
  const dz = z - standeeBounds.z
  const dist = Math.hypot(dx, dz)
  if (dist >= minDist) return { x, z }
  if (dist < 0.0001) {
    const dirX = standeeBounds.x >= 0 ? -1 : 1
    return { x: standeeBounds.x + dirX * minDist, z }
  }
  const scale = minDist / dist
  return { x: standeeBounds.x + dx * scale, z: standeeBounds.z + dz * scale }
}

/** 将落脚点约束在过道内，避开桌沿、背墙、入口、左后方花盆与自定义等身立牌。 */
export function walkTarget(x: number, z: number, standeeBounds?: ObstacleBounds | null): WalkTarget {
  const initial = clampRoomAndTables(x, z)
  if (!insideStandee(initial.x, initial.z, standeeBounds)) return initial
  const pushed = pushOutOfStandee(initial.x, initial.z, standeeBounds)
  const clamped = clampRoomAndTables(pushed.x, pushed.z)
  if (!insideStandee(clamped.x, clamped.z, standeeBounds)) return clamped

  // 贴近墙边或展台挤出失败时，沿立牌向过道及前后四个方向寻找最近安全点。
  const b = standeeBounds!
  const minDist = b.radius + standeeMargin + 0.02
  const side = b.x >= 0 ? -1 : 1
  const candidates: WalkTarget[] = [
    { x: b.x + side * minDist, z: b.z },
    { x: b.x, z: b.z + minDist },
    { x: b.x, z: b.z - minDist },
    { x: b.x + side * minDist, z: b.z + minDist * 0.72 },
    { x: b.x + side * minDist, z: b.z - minDist * 0.72 },
    { x: 0, z: THREE.MathUtils.clamp(b.z, store.backZ + 0.32, store.depth / 2 - 0.35) },
  ]
  let best = clamped
  let bestDist = Infinity
  for (const raw of candidates) {
    const candidate = clampRoomAndTables(raw.x, raw.z)
    if (insideStandee(candidate.x, candidate.z, b)) continue
    const d = Math.hypot(candidate.x - x, candidate.z - z)
    if (d < bestDist) {
      bestDist = d
      best = candidate
    }
  }
  return best
}

function segmentClearsCircle(a: WalkTarget, b: WalkTarget, cx: number, cz: number, r: number) {
  const abx = b.x - a.x
  const abz = b.z - a.z
  const lenSq = abx * abx + abz * abz
  const t = lenSq > 1e-8 ? THREE.MathUtils.clamp(((cx - a.x) * abx + (cz - a.z) * abz) / lenSq, 0, 1) : 0
  const px = a.x + t * abx
  const pz = a.z + t * abz
  return Math.hypot(px - cx, pz - cz) >= r - 0.0001
}

// 展桌外侧空隙过窄，不作为通道。同时检查是否穿过等身立牌安全半径。
function clear(a: WalkTarget, b: WalkTarget, standeeBounds?: ObstacleBounds | null) {
  const dz = b.z - a.z
  if (dz) {
    for (const { side, edge, back, front } of tables) {
      const min = Math.max(back, Math.min(a.z, b.z))
      const max = Math.min(front, Math.max(a.z, b.z))
      if (max <= min) continue
      const at = (z: number) => side * (a.x + ((z - a.z) / dz) * (b.x - a.x))
      if (Math.max(at(min), at(max)) > edge + 0.00001) return false
    }
  }
  if (standeeBounds && standeeBounds.radius > 0) {
    if (!segmentClearsCircle(a, b, standeeBounds.x, standeeBounds.z, standeeBounds.radius + standeeMargin)) {
      return false
    }
  }
  return true
}

/** 仅在点击时规划。直达受阻就沿两桌间的中轴或立牌过道侧绕行，省去逐帧碰撞检测。 */
export function walkRoute(from: THREE.Vector3, to: WalkTarget, standeeBounds?: ObstacleBounds | null) {
  const start = walkTarget(from.x, from.z, standeeBounds)
  const end = walkTarget(to.x, to.z, standeeBounds)
  const points: WalkTarget[] = [start]
  if (!clear(start, end, standeeBounds)) {
    const corners = tables
      .flatMap(({ back, front }) => [back, front])
      .filter(z => z > Math.min(start.z, end.z) && z < Math.max(start.z, end.z))
      .sort((a, b) => (end.z - start.z) * (a - b))
    for (const z of corners) {
      points.push(walkTarget(0, z, standeeBounds))
    }
    if (standeeBounds && standeeBounds.radius > 0) {
      const r = standeeBounds.radius + standeeMargin + 0.14
      const side = standeeBounds.x >= 0 ? -1 : 1
      const bypasses = [
        walkTarget(standeeBounds.x + side * r, standeeBounds.z, standeeBounds),
        walkTarget(standeeBounds.x + side * r * 0.72, standeeBounds.z + Math.sign(start.z - standeeBounds.z || 1) * r * 0.72, standeeBounds),
        walkTarget(standeeBounds.x + side * r * 0.72, standeeBounds.z + Math.sign(end.z - standeeBounds.z || -1) * r * 0.72, standeeBounds),
      ]
      for (let i = 0; i < points.length; i++) {
        const next = i === points.length - 1 ? end : points[i + 1]
        if (!clear(points[i], next, standeeBounds)) {
          const valid = bypasses.find(bp => clear(points[i], bp, standeeBounds) && clear(bp, next, standeeBounds))
          if (valid) {
            points.splice(i + 1, 0, valid)
            i++
          }
        }
      }
    }
  }
  points.push(end)
  const route: THREE.Vector3[] = []
  for (let i = 0; i < points.length - 1; ) {
    let next = points.length - 1
    while (next > i + 1 && !clear(points[i], points[next], standeeBounds)) next--
    const { x, z } = points[next]
    route.push(new THREE.Vector3(x, eyeLevel, z))
    i = next
  }
  return route
}

/** 计算各区域在步行模式下的安全落脚点与朝向角，确保不会穿入展台、书架或立牌。 */
export function smartApproachTarget(
  region: ApproachRegion,
  bayIndex?: number,
  standeeBounds?: ObstacleBounds | null,
): ApproachPose {
  let rawX = 0
  let rawZ = 3.25
  let look: [number, number, number] = [0, 1.35, 0.1]

  if (region === 'leftShelf') {
    if (typeof bayIndex === 'number' && Number.isFinite(bayIndex)) {
      const bay = Math.max(0, Math.min(wallShelf.bays - 1, Math.trunc(bayIndex)))
      const bayZ = wallShelf.start + (bay + 0.5) * wallShelf.span
      rawX = bay === 1 ? 0 : -1.65
      rawZ = bay === 0 ? -1.32 : bayZ
      look = [-3.56, 1.72, bayZ]
    } else {
      rawX = 0
      rawZ = 1.55
      look = [-3.56, 1.72, 1.05]
    }
  } else if (region === 'rightShelf') {
    rawX = 0
    rawZ = 1.55
    look = [3.56, 1.72, 1.05]
  } else if (region === 'island') {
    rawX = store.island.x
    rawZ = store.island.z + store.island.depth / 2 + 1.05
    look = [store.island.x, store.island.height + 0.12, store.island.z]
  } else if (region === 'featured') {
    rawX = store.featured.x
    rawZ = store.featured.z + store.featured.depth / 2 + 1.35
    look = [store.featured.x, store.featured.height + 0.1, store.featured.z]
  } else if (region === 'wall') {
    rawX = 0
    rawZ = 1.35
    look = [0, 2.05, store.backZ]
  } else if (region === 'standee') {
    rawX = store.standee.x - 1.15
    rawZ = store.standee.z + 1.45
    look = [store.standee.x, 1.05, store.standee.z]
  }

  const safe = walkTarget(rawX, rawZ, standeeBounds)
  const dx = look[0] - safe.x
  const dy = look[1] - eyeLevel
  const dz = look[2] - safe.z
  return {
    x: safe.x,
    z: safe.z,
    ...(typeof bayIndex === 'number' && region === 'leftShelf'
      ? { shelf: Math.max(0, Math.min(wallShelf.bays - 1, Math.trunc(bayIndex))) }
      : {}),
    yaw: Math.atan2(-dx, -dz),
    pitch: Math.atan2(dy, Math.hypot(dx, dz)),
  }
}

/** 根据当前朝向推进小步 WASD / 方向键步行，并通过 walkTarget 安全限位。 */
export function stepWalk(
  pos: { x: number; z: number },
  yaw: number,
  forward: number,
  strafe: number,
  dt: number,
  standeeBounds?: ObstacleBounds | null,
): WalkTarget {
  if (!forward && !strafe) return walkTarget(pos.x, pos.z, standeeBounds)
  const len = Math.hypot(forward, strafe)
  const nf = forward / len
  const ns = strafe / len
  const step = walkSpeed * Math.max(0, dt)
  const dx = (-Math.sin(yaw) * nf + Math.cos(yaw) * ns) * step
  const dz = (-Math.cos(yaw) * nf - Math.sin(yaw) * ns) * step
  return walkTarget(pos.x + dx, pos.z + dz, standeeBounds)
}
