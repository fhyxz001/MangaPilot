import * as THREE from 'three'
import type { Quality } from '../shelfState'
import { createContactAoTexture, createWoodShelfTextures } from '../shelfTextures'
import type { StageMood } from '../types'

function paint(width: number, height: number, draw: (ctx: CanvasRenderingContext2D) => void) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  draw(canvas.getContext('2d')!)
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  return map
}

// 每块地板从同一张橡木木皮截取不同纹理，错缝处跨越贴图边界继续绘制。
function floorMap(source: HTMLCanvasElement, anisotropy: number) {
  const map = paint(1024, 1024, ctx => {
    ctx.fillStyle = '#bca990'
    ctx.fillRect(0, 0, 1024, 1024)
    for (let row = 0; row < 16; row++) {
      const offset = (row * 197) % 512
      for (let col = -1; col < 2; col++) {
        const x = offset + col * 512
        const seed = row * 31 + ((col + 2) % 2)
        ctx.drawImage(source, (seed * 13) % 216, (seed * 29) % 410, 800, 96, x, row * 64, 511, 63)
        ctx.fillStyle = `rgba(255,248,230,${0.3 + (seed % 5) * 0.024})`
        ctx.fillRect(x, row * 64, 511, 63)
      }
    }
  })
  map.wrapS = map.wrapT = THREE.RepeatWrapping
  map.repeat.set(4, 3.2)
  map.anisotropy = anisotropy
  return map
}

/** 展厅独占一套材质；日夜均使用浅橡木，夜间只调低照度及墙面明度。 */
export function createMaterials(quality: Quality, mood: StageMood) {
  const dark = mood === 'obsidian'
  const anisotropy = { low: 1, standard: 4, high: 8 }[quality]
  const grain = createWoodShelfTextures('alabaster', anisotropy)
  const floor = floorMap(grain.map.image as HTMLCanvasElement, anisotropy)
  const contact = createContactAoTexture()
  const wordmark = paint(1024, 192, ctx => {
    ctx.fillStyle = '#49463e'
    ctx.font = '500 148px Arial, sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText('MangaPilot', 512, 96, 980)
  })
  const materials = {
    wall: new THREE.MeshStandardMaterial({ color: dark ? 0xd5cfc3 : 0xf7f4ec, roughness: 0.94 }),
    floor: new THREE.MeshStandardMaterial({ map: floor, roughness: 0.66 }),
    oak: new THREE.MeshStandardMaterial({
      map: grain.map,
      roughnessMap: quality === 'low' ? null : grain.roughnessMap,
      bumpMap: quality === 'high' ? grain.bumpMap : null,
      bumpScale: 0.002,
    }),
    metal: new THREE.MeshStandardMaterial({ color: 0x716e63, roughness: 0.62, metalness: 0.32 }),
    strip: new THREE.MeshBasicMaterial({ color: dark ? 0xffdfb5 : 0xffefd1, toneMapped: false }),
    sign: new THREE.MeshBasicMaterial({ map: wordmark, transparent: true, depthWrite: false }),
    ao: new THREE.MeshBasicMaterial({ map: contact, transparent: true, opacity: 0.32, depthWrite: false }),
  }
  return {
    materials,
    dispose() {
      Object.values(materials).forEach(material => material.dispose())
      grain.dispose()
      for (const map of [floor, wordmark, contact]) map.dispose()
    },
  }
}

/** 房间与全部柜体共享的材质表。 */
export type StoreMaterials = ReturnType<typeof createMaterials>['materials']
