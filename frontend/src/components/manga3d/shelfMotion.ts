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

const { clamp, lerp, smoothstep } = THREE.MathUtils

export const ARC_SPREAD_MIN = 0.65
export const ARC_SPREAD_MAX = 1.5

export function tapTolerance(pointerType: string): number {
  if (pointerType === 'mouse') return 5
  if (pointerType === 'pen') return 6
  return 12
}

export function clampSensitivity(value?: number): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 1
  return clamp(value, 0.4, 2.5)
}

export function clampArcSpread(value: number): number {
  if (!Number.isFinite(value)) return 1
  return clamp(value, ARC_SPREAD_MIN, ARC_SPREAD_MAX)
}

/** 紧排书脊 Dock 风格局部放大与温和邻册让位，避免剧烈跳动。 */
export function spineDockResponse(distance: number): { scale: number; push: number } {
  const abs = Math.abs(distance)
  if (abs === 0) return { scale: 1.07, push: 0 }
  const sign = Math.sign(distance)
  if (abs === 1) return { scale: 1.032, push: sign * 0.045 }
  if (abs === 2) return { scale: 1.014, push: sign * 0.062 }
  if (abs === 3) return { scale: 1.004, push: sign * 0.068 }
  return { scale: 1, push: 0 }
}

/** 区分离散滚轮刻度（逐册轻步）与触控板连续滚动（惯性滑行）。 */
export function isDiscreteWheelTick(e: { deltaMode: number; deltaX: number; deltaY: number }): boolean {
  if (e.deltaMode === 1 || e.deltaMode === 2) return true
  const absY = Math.abs(e.deltaY)
  const absX = Math.abs(e.deltaX)
  if (absX > 0 && absX >= absY) return false
  return absY >= 48 && Number.isInteger(absY) && (absY % 100 === 0 || absY % 120 === 0 || absY === 50)
}

/** 只在切换时保存屏幕上的实体姿态。中途反向时不依赖上次的起点或终点。 */
export function startShelfMotion(
  camera: THREE.PerspectiveCamera,
  groups: THREE.Group[],
  from: ShelfLayoutMode,
  to: ShelfLayoutMode,
  curve: number,
  grain: number,
  targetCurve = Number(to === 'arc'),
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
      return { blend, curve: lerp(curve, targetCurve, blend), grain: lerp(grain, scroll, blend) }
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
