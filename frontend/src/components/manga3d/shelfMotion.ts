import * as THREE from 'three'
import type { ShelfLayoutMode } from './types'

interface ShelfPose {
  x: number
  y: number
  z: number
  rotX: number
  rotY: number
  rotZ: number
}

const { lerp, smoothstep } = THREE.MathUtils

/** 只在切换时保存屏幕上的实体姿态。中途反向时不依赖上次的起点或终点。 */
export function startShelfMotion(
  camera: THREE.PerspectiveCamera,
  groups: THREE.Group[],
  from: ShelfLayoutMode,
  to: ShelfLayoutMode,
  curve: number,
  grain: number,
) {
  const initial = new Map<THREE.Group, ShelfPose>()
  for (const group of groups) {
    if (!group.visible) continue
    const { x, y, z } = group.position
    const { x: rotX, y: rotY, z: rotZ } = group.rotation
    initial.set(group, { x, y, z, rotX, rotY, rotZ })
  }
  const z = camera.position.z
  const fov = camera.fov
  const started = performance.now()
  const duration = from === 'spine' || to === 'spine' ? 320 : 230
  let blend = 0
  let margin = 0
  return {
    update(now: number, goal: { z: number; fov: number }, scroll: number) {
      blend = smoothstep(now - started, 0, duration)
      camera.position.z = lerp(z, goal.z, blend)
      camera.fov = lerp(fov, goal.fov, blend)
      camera.lookAt(0, 1.08, 0)
      camera.updateProjectionMatrix()
      camera.updateMatrixWorld()
      margin = camera.aspect * camera.position.z * Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) + 2
      return { blend, curve: lerp(curve, Number(to === 'arc'), blend), grain: lerp(grain, scroll, blend) }
    },
    place(group: THREE.Group, target: ShelfPose, visible: boolean) {
      const start = initial.get(group)
      if (!start && !visible) return
      // 书列变密时相邻册从视口两侧进入；展开时不旋转看不见的背面，也不为离场书申请新封面。
      if (!start) {
        target.x = lerp(Math.sign(target.x || 1) * (margin + Math.abs(target.x)), target.x, blend)
        return target
      }
      if (!visible) return { ...start, x: start.x + Math.sign(start.x || 1) * margin * blend }
      // 从循环展廊切到有限书列时，首尾接缝可能落在对侧，不让远端的书横穿中心。
      if (start.x * target.x < 0 && Math.abs(start.x - target.x) > margin) {
        if (blend < 0.5) return { ...start, x: start.x + Math.sign(start.x) * margin * blend * 2 }
        target.x += Math.sign(target.x) * margin * (2 - 2 * blend)
        return target
      }
      // 先给相邻书让出宽度再翻面；收起时先转回书脊再靠拢，避免封面互相穿插。
      const turn = to === 'spine' ? blend * (1.5 - 0.5 * blend) : from === 'spine' ? blend * (0.5 + 0.5 * blend) : blend
      return {
        x: lerp(start.x, target.x, blend),
        y: lerp(start.y, target.y, blend),
        z: lerp(start.z, target.z, blend),
        rotX: lerp(start.rotX, target.rotX, turn),
        rotY: lerp(start.rotY, target.rotY, turn),
        rotZ: lerp(start.rotZ, target.rotZ, turn),
      }
    },
  }
}

/** 模型原点为书底中心，直接投影八角而非世界轴对齐包围盒，避免旋转后拿起位置偏大。 */
export function projectShelfBook(
  group: THREE.Group,
  size: { w: number; h: number; d: number },
  camera: THREE.PerspectiveCamera,
  host: HTMLElement,
) {
  const rect = host.getBoundingClientRect()
  if (!rect.width || !rect.height) return
  group.updateWorldMatrix(true, false)
  const mvp = new THREE.Matrix4()
    .multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
    .multiply(group.matrixWorld)
  const box = new THREE.Box3(
    new THREE.Vector3(-size.w / 2, 0, -size.d / 2),
    new THREE.Vector3(size.w / 2, size.h, size.d / 2),
  ).applyMatrix4(mvp)
  if (box.min.x >= 1 || box.max.x <= -1 || box.min.y >= 1 || box.max.y <= -1 || box.min.z >= 1) return
  return {
    left: rect.left + ((box.min.x + 1) * rect.width) / 2,
    top: rect.top + ((1 - box.max.y) * rect.height) / 2,
    width: ((box.max.x - box.min.x) * rect.width) / 2,
    height: ((box.max.y - box.min.y) * rect.height) / 2,
  }
}
