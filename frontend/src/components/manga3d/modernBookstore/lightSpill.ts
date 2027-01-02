import * as THREE from 'three'
import type { StageMood } from '../types'
import { store, wallShelf } from './layout'

type Vec3 = [x: number, y: number, z: number]

/** 一片光晕：从最亮边的中点 origin 沿 along 向两端铺开，再沿 fall 方向衰减到零。 */
interface Spill {
  origin: Vec3
  along: Vec3
  fall: Vec3
  color: number
  /** 最亮处叠加的显示亮度，0 至 1。 */
  power: number
}

const warm = 0xffe2b8
const neutral = 0xfff1dc
const amber = 0xffc64a
const LENGTH_STEPS = 16
const FALL_STEPS = 8

function planSpills(): Spill[] {
  const { island, featured } = store
  const { start, bays, span, depth, canopyBottom, canopyHeight } = wallShelf
  const length = bays * span
  const center = start + length / 2
  const front = store.width / 2 - depth
  const floor = 0.004
  const ceiling = store.height - 0.008
  const canopyX = -front + 0.056

  return [
    // 两侧书架踢脚灯带洒向过道
    ...[-1, 1].map(
      (side): Spill => ({
        origin: [side * front, floor, center],
        along: [0, 0, length / 2],
        fall: [-side * 0.85, 0, 0],
        color: warm,
        power: 0.2,
      }),
    ),
    // 两座展台底部灯带洒向入口
    ...[island, featured].map(
      (table): Spill => ({
        origin: [table.x, floor, table.z + table.depth / 2],
        along: [table.width / 2, 0, 0],
        fall: [0, 0, 0.7],
        color: warm,
        power: 0.18,
      }),
    ),
    // 后墙顶部暗藏灯槽自上而下洗墙
    {
      origin: [0, store.height - 0.01, store.backZ + 0.012],
      along: [front, 0, 0],
      fall: [0, -1.5, 0],
      color: neutral,
      power: 0.16,
    },
    // 三条吊装灯具在吊顶上的漫反射
    ...[-2.05, 0, 2.05].flatMap(x =>
      [-1, 1].map(
        (side): Spill => ({
          origin: [x, ceiling, 1],
          along: [0, 0, 3.13],
          fall: [side * 0.85, 0, 0],
          color: neutral,
          power: 0.14,
        }),
      ),
    ),
    // 左侧顶箱灯箱上下缘的溢光；下缘压低亮度，不冲淡分区标牌
    {
      origin: [canopyX, canopyBottom + canopyHeight + 0.03, center],
      along: [0, 0, length / 2],
      fall: [0, 0.42, 0],
      color: amber,
      power: 0.16,
    },
    {
      origin: [canopyX, canopyBottom - 0.03, center],
      along: [0, 0, length / 2],
      fall: [0, -0.24, 0],
      color: amber,
      power: 0.07,
    },
  ]
}

/**
 * 灯带与灯箱的溢光。全部面片合并为一次绘制，不增加实时光源，不投影，也不参与拾取。
 * 几何体随展厅根节点释放，返回值只负责释放材质。
 */
export function addLightSpill(root: THREE.Group, mood: StageMood) {
  const level = mood === 'obsidian' ? 1 : mood === 'afternoon' ? 0.5 : 0.35
  const positions: number[] = []
  const colors: number[] = []
  const indices: number[] = []
  const tint = new THREE.Color()
  const shade = new THREE.Color()

  for (const { origin, along, fall, color, power } of planSpills()) {
    const first = positions.length / 3
    tint.setHex(color, THREE.LinearSRGBColorSpace)
    for (let j = 0; j <= FALL_STEPS; j++) {
      const t = j / FALL_STEPS
      for (let i = 0; i <= LENGTH_STEPS; i++) {
        const u = (i / LENGTH_STEPS) * 2 - 1
        for (let axis = 0; axis < 3; axis++) positions.push(origin[axis] + along[axis] * u + fall[axis] * t)
        // 混合发生在 sRGB 编码之后，先按显示亮度衰减，再换算成线性顶点色。
        const glow = level * power * (1 - t) ** 2 * (1 - THREE.MathUtils.smoothstep(Math.abs(u), 0.76, 1))
        shade.setRGB(tint.r * glow, tint.g * glow, tint.b * glow, THREE.SRGBColorSpace)
        colors.push(shade.r, shade.g, shade.b)
        if (i && j) {
          const end = first + j * (LENGTH_STEPS + 1) + i
          const above = end - LENGTH_STEPS - 1
          indices.push(above - 1, end - 1, above, above, end - 1, end)
        }
      }
    }
  }

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
  geometry.setIndex(indices)
  const material = new THREE.MeshBasicMaterial({
    vertexColors: true,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
    forceSinglePass: true,
    // 色调映射会压掉暗部的微弱增量，光晕直接按显示亮度叠加。
    toneMapped: false,
  })
  const mesh = new THREE.Mesh(geometry, material)
  mesh.name = 'light-spill'
  mesh.raycast = () => {}
  root.add(mesh)
  return () => material.dispose()
}
