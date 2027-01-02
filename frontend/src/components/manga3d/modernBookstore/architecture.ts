import * as THREE from 'three'
import type { Quality } from '../shelfState'
import { store } from './layout'

type Brush = CanvasRenderingContext2D

function disc(ctx: Brush, radius: number, color: string) {
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.arc(0, 0, radius, 0, Math.PI * 2)
  ctx.fill()
}

// 吊顶局部绘图单位为厘米。用凹槽的两侧色差代替百叶片、螺钉等小模型。
function cassette(ctx: Brush) {
  ctx.save()
  ctx.translate(0, 120)
  ctx.fillStyle = '#7e796f'
  ctx.fillRect(-47, -47, 94, 94)
  ctx.fillStyle = '#f6f3e9'
  ctx.fillRect(-46, -46, 92, 92)
  ctx.fillStyle = '#928f86'
  ctx.fillRect(-29, -29, 58, 58)
  ctx.fillStyle = '#e1dfd6'
  for (let y = -28; y < 29; y += 3) ctx.fillRect(-29, y, 58, 1.65)
  for (let i = 0; i < 4; i++) {
    ctx.rotate(Math.PI / 2)
    ctx.fillStyle = '#474740'
    ctx.fillRect(-33, -41, 66, 8)
    ctx.fillStyle = '#c8c6bc'
    ctx.fillRect(-32, -38, 64, 4)
    ctx.fillStyle = '#aaa69c'
    ctx.fillRect(-40, -41, 2, 2)
  }
  ctx.fillStyle = '#5a9074'
  ctx.fillRect(37, 38, 4, 2)
  ctx.restore()
}

/** 吊顶底面 UV：左上角在入口左侧，画布向下是世界 -Z；贴图和材质由展厅释放。 */
export function createCeiling(quality: Quality) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = { low: 512, standard: 768, high: 1024 }[quality]
  const ctx = canvas.getContext('2d')!
  const w = store.width * 100
  const d = store.depth * 100
  ctx.scale(canvas.width / w, canvas.height / d)
  ctx.translate(w / 2, d / 2)
  const light = ctx.createRadialGradient(0, 120, 10, 0, 120, 495)
  light.addColorStop(0, '#f7f4eb')
  light.addColorStop(0.74, '#e6dfd2')
  light.addColorStop(1, '#c3baae')
  ctx.fillStyle = light
  ctx.fillRect(-w / 2, -d / 2, w, d)
  ctx.fillStyle = '#574b393b'
  for (let x = -360; x <= 360; x += 120) ctx.fillRect(x, -d / 2, 0.86, d)
  for (let y = -420; y <= 420; y += 120) ctx.fillRect(-w / 2, y, w, 0.86)
  cassette(ctx)

  // 检修口、烟感及两个喷淋头。
  ctx.strokeStyle = '#887e70'
  ctx.lineWidth = 1.6
  ctx.strokeRect(60, 180, 60, 60)
  ctx.fillStyle = '#8b8378'
  ctx.fillRect(86, 233, 8, 3)
  ctx.save()
  ctx.translate(-68, 213)
  disc(ctx, 10, '#908b80')
  disc(ctx, 9, '#fffdf6')
  for (let i = 0; i < 10; i++) {
    ctx.fillStyle = '#787267'
    ctx.fillRect(-1, -8, 2, 3)
    ctx.rotate(Math.PI / 5)
  }
  disc(ctx, 3, '#cfcabf')
  ctx.restore()
  for (const side of [-1, 1]) {
    ctx.save()
    ctx.translate(152 * side, -72)
    disc(ctx, 7, '#8e877b')
    disc(ctx, 6, '#faf9f0')
    disc(ctx, 4, '#a59a8d')
    disc(ctx, 2, '#9a4942')
    ctx.restore()
  }
  for (const table of [store.island, store.featured]) {
    const z = -(table.z + 0.85) * 100
    for (const offset of [-1, 0, 1]) {
      const x = (table.x + offset) * 100
      ctx.fillStyle = '#736c61'
      ctx.fillRect(x - 6, z - 4.5, 12, 9)
      ctx.fillStyle = '#a49d8d'
      ctx.fillRect(x - 5, z - 3.5, 10, 7)
    }
  }
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  return new THREE.MeshBasicMaterial({ map })
}

/** 在原地板贴图收尾阶段烘焙过道磨痕和入口织物垫，无额外透明面或拾取目标。 */
export function paintFloorDetails(ctx: Brush) {
  ctx.save()
  ctx.shadowColor = 'transparent'
  ctx.shadowBlur = 0
  const sx = ctx.canvas.width / store.width
  const sy = ctx.canvas.height / (store.depth / 2 + 3 - store.backZ)
  ctx.translate(ctx.canvas.width / 2, -store.backZ * sy)
  ctx.scale(sx, sy)
  for (const table of [store.island, store.featured]) {
    ctx.save()
    ctx.translate(table.x, table.z + table.depth / 2 + 0.52)
    ctx.scale(1.64, 0.54)
    const wear = ctx.createRadialGradient(0, 0, 0, 0, 0, 1)
    wear.addColorStop(0, '#fff7dd3d')
    wear.addColorStop(1, '#fff7dd00')
    ctx.fillStyle = wear
    ctx.fillRect(-1, -1, 2, 2)
    for (let i = 0; i < 24; i++) {
      ctx.fillStyle = i % 2 ? '#5835202b' : '#fffae452'
      ctx.fillRect(Math.sin(i * 73) * 0.74, Math.cos(i * 13) * 0.59, 0.024 + (i % 5) * 0.012, 0.013)
    }
    ctx.restore()
  }
  // 两侧小箭头对应展台编号，直接套印在地板上。
  for (const side of [-1, 1]) {
    ctx.save()
    ctx.translate(side * 0.36, 2.2)
    ctx.scale(0.01, 0.01)
    ctx.fillStyle = '#493321ab'
    ctx.font = 'bold 14px Georgia, serif'
    ctx.textAlign = 'center'
    ctx.fillText(side < 0 ? '01' : '02', 0, 5)
    ctx.scale(side, 1)
    ctx.beginPath()
    ctx.moveTo(14, -4)
    ctx.lineTo(22, 0)
    ctx.lineTo(14, 4)
    ctx.fill()
    ctx.restore()
  }
  ctx.translate(0, store.depth / 2 - 0.72)
  ctx.fillStyle = '#322f2a'
  ctx.fillRect(-1.15, -0.59, 2.3, 1.18)
  ctx.fillStyle = '#414942'
  ctx.fillRect(-1.12, -0.56, 2.24, 1.12)
  ctx.fillStyle = '#a392753b'
  for (let i = -43; i <= 43; i++) ctx.fillRect(i * 0.025, -0.54, 0.01, 1.08)
  ctx.lineWidth = 0.012
  ctx.strokeStyle = '#dac6a584'
  ctx.strokeRect(-1.04, -0.48, 2.08, 0.96)
  ctx.scale(0.01, 0.01)
  ctx.textAlign = 'center'
  ctx.fillStyle = '#e6d8b9'
  ctx.font = 'bold 22px Georgia, serif'
  ctx.fillText('MangaPilot', 0, 2)
  ctx.font = '9px Georgia, serif'
  ctx.fillText('B O O K S   &   C O M I C S', 0, 19)
  ctx.restore()
}
