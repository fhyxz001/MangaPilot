import * as THREE from 'three'
import type { Quality, StoreFinish } from '../shelfState'
import { stageLighting } from '../stageLighting'
import { createCeiling, paintFloorDetails } from './architecture'
import { createWoodShelfTextures } from '../shelfTextures'
import { store, wallShelf, type BookSlot, type DisplayRegion } from './layout'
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

// 使用原有分辨率覆盖整片地面，贴图上方对应后墙。柜脚阴影不再占用透明面片。
function floorMap(source: HTMLCanvasElement, anisotropy: number, decorated: boolean) {
  const map = paint(1024, 1024, ctx => {
    ctx.fillStyle = '#81674c'
    ctx.fillRect(0, 0, 1024, 1024)
    for (let row = 0; row < 48; row++) {
      const y = Math.round((row * 1024) / 48)
      const h = Math.round(((row + 1) * 1024) / 48) - y
      for (let x = -((row * 83) % 192); x < 1024;) {
        const seed = row * 31 + x + 192
        const length = 158 + ((seed * 17) % 96)
        ctx.drawImage(source, (seed * 13) % 216, (seed * 29) % 410, 800, 96, x, y, length, h)
        ctx.fillStyle = `rgba(255,245,222,${0.19 + (seed % 7) * 0.035})`
        ctx.fillRect(x, y, length, h)
        ctx.fillStyle = '#56392356'
        ctx.fillRect(x, y, 1, h)
        ctx.fillRect(x, y, length, 1)
        ctx.fillStyle = '#fff6d950'
        ctx.fillRect(x, y + h - 1, length, 1)
        x += length
      }
    }
    const sx = 1024 / store.width
    const sy = 1024 / (store.depth / 2 + 3 - store.backZ)
    const edge = wallShelf.depth * sx
    const shade = ctx.createLinearGradient(0, 0, 1024, 0)
    for (const p of [edge / 1024, 1 - edge / 1024]) {
      shade.addColorStop(p - 0.045, '#39251500')
      shade.addColorStop(p, '#39251573')
      shade.addColorStop(p + 0.045, '#39251500')
    }
    ctx.fillStyle = shade
    ctx.fillRect(0, 0, 1024, (wallShelf.start + wallShelf.span * wallShelf.bays - store.backZ) * sy)
    const base = ctx.createLinearGradient(0, 0, 0, 52)
    base.addColorStop(0, '#3d291968')
    base.addColorStop(1, '#3d291900')
    ctx.fillStyle = base
    ctx.fillRect(0, 0, 1024, 52)
    const pot = ctx.createRadialGradient(512 - 3.12 * sx, 0.5 * sy, 12, 512 - 3.12 * sx, 0.5 * sy, 44)
    pot.addColorStop(0, '#3527169c')
    pot.addColorStop(1, '#35271600')
    ctx.fillStyle = pot
    ctx.fillRect(0, 0, 210, 112)
    for (const table of [store.island, store.featured]) {
      const w = (table.width - 0.25) * sx
      const d = (table.depth - 0.21) * sy
      const x = 512 + table.x * sx - w / 2
      const y = (table.z - store.backZ) * sy - d / 2
      ctx.fillStyle = '#51361f'
      ctx.shadowColor = '#38200ed9'
      for (const blur of [32, 9]) {
        ctx.shadowBlur = blur
        ctx.fillRect(x, y, w, d)
      }
    }
    if (decorated) paintFloorDetails(ctx)
  })
  map.anisotropy = anisotropy
  return map
}

// 一张小贴图在所有格子复用，灯槽下部偏暖，背板四周留遮蔽。
function shelfLining(source: HTMLCanvasElement) {
  return paint(256, 96, ctx => {
    ctx.drawImage(source, 0, 0, 256, 96)
    const light = ctx.createLinearGradient(0, 0, 0, 96)
    light.addColorStop(0, '#432919a6')
    light.addColorStop(0.16, '#ffe2a270')
    light.addColorStop(0.6, '#633b233d')
    light.addColorStop(1, '#42281bb0')
    ctx.fillStyle = light
    ctx.fillRect(0, 0, 256, 96)
    const edge = ctx.createLinearGradient(0, 0, 256, 0)
    edge.addColorStop(0, '#40281880')
    edge.addColorStop(0.12, '#40281800')
    edge.addColorStop(0.88, '#40281800')
    edge.addColorStop(1, '#40281880')
    ctx.fillStyle = edge
    ctx.fillRect(0, 0, 256, 96)
  })
}

// 台面在世界坐标中投影。只画柔和的底部遮蔽，书本悬起时不会留下实心黑块。
function counterMap(source: HTMLCanvasElement, region: DisplayRegion, resolution: number) {
  const table = store[region]
  const pixels = resolution / table.width
  const height = Math.round(table.depth * pixels)
  const canvas = document.createElement('canvas')
  canvas.width = resolution
  canvas.height = height
  const ctx = canvas.getContext('2d')!
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  let previous = ''
  function update(slots: BookSlot[]) {
    // 只比较阴影轮廓；书名、封面和阅读进度不会触发台面重绘。
    const local = slots.filter(slot => slot.region === region)
    const signature = JSON.stringify(
      local.map(({ position, rotationY, width, style, height, depth, pile }) => [
        position[0],
        position[2],
        pile?.rotationY ?? rotationY,
        width,
        style === 'flat' ? height : depth,
      ]),
    )
    if (signature === previous) return
    previous = signature
    ctx.save()
    ctx.clearRect(0, 0, resolution, height)
    ctx.drawImage(source, 0, 0, resolution, height)
    ctx.translate(resolution / 2, height / 2)
    ctx.scale(pixels, pixels)
    ctx.shadowColor = '#362211cf'
    for (const slot of local) {
      const d = slot.style === 'flat' ? slot.height : slot.depth
      ctx.save()
      ctx.translate(slot.position[0] - table.x, slot.position[2] - table.z)
      ctx.rotate(-(slot.pile?.rotationY ?? slot.rotationY))
      // 宽而淡的环境遮蔽叠加紧贴书底的短阴影，低画质关投影后仍有落点。
      ctx.shadowBlur = pixels * 0.045
      ctx.fillStyle = '#4a2b1724'
      ctx.fillRect(-slot.width / 2, -d / 2, slot.width, d)
      ctx.shadowBlur = pixels * 0.009
      ctx.fillStyle = '#39231632'
      ctx.fillRect(-slot.width / 2, -d / 2, slot.width, d)
      ctx.restore()
    }
    ctx.restore()
    map.needsUpdate = true
  }
  return { map, update }
}

function nameplate(region: DisplayRegion) {
  return paint(512, 104, ctx => {
    const featured = region === 'featured'
    ctx.fillStyle = featured ? '#794231' : '#364943'
    ctx.fillRect(0, 0, 512, 104)
    ctx.strokeStyle = '#d7b481'
    ctx.lineWidth = 2
    ctx.strokeRect(7, 7, 498, 90)
    ctx.fillStyle = '#edd3a4'
    ctx.font = 'italic 54px Georgia, serif'
    ctx.fillText(featured ? '02' : '01', 30, 70)
    ctx.fillRect(110, 24, 2, 56)
    ctx.fillStyle = '#fff7e5'
    ctx.font = 'bold 36px serif'
    ctx.fillText(featured ? '店 主 精 选' : '漫 画 展 台', 136, 66)
    ctx.font = '18px Georgia, serif'
    ctx.fillText(featured ? 'SELECTION' : 'MANGA', 352, 60)
  })
}

/** 展厅独占材质实例，木皮来源和灯光色温与近景一致。 */
export function createMaterials(
  quality: Quality,
  mood: StageMood,
  slots: BookSlot[],
  finish?: StoreFinish,
  decorated = false,
) {
  const profile = stageLighting(mood)
  const dark = mood === 'obsidian'
  const anisotropy = { low: 1, standard: 4, high: 8 }[quality]
  const grain = createWoodShelfTextures(mood, anisotropy, finish)
  const source = grain.map.image as HTMLCanvasElement
  const floor = floorMap(source, anisotropy, decorated)
  const ceiling = decorated ? createCeiling(quality) : undefined
  ceiling?.color.setHex(profile.poster)
  const lining = shelfLining(source)
  lining.wrapS = lining.wrapT = THREE.RepeatWrapping
  lining.repeat.set(wallShelf.bays, wallShelf.rows)
  const resolution = { low: 384, standard: 640, high: 896 }[quality]
  const island = counterMap(source, 'island', resolution)
  const featured = counterMap(source, 'featured', resolution)
  island.map.anisotropy = featured.map.anisotropy = anisotropy
  function updateCatalog(next: BookSlot[]) {
    island.update(next)
    featured.update(next)
  }
  updateCatalog(slots)
  const islandTag = nameplate('island')
  const featuredTag = nameplate('featured')
  const materials = {
    island: new THREE.MeshStandardMaterial({ map: island.map, roughness: 0.62 }),
    featured: new THREE.MeshStandardMaterial({ map: featured.map, roughness: 0.62 }),
    islandTag: new THREE.MeshBasicMaterial({ map: islandTag }),
    featuredTag: new THREE.MeshBasicMaterial({ map: featuredTag }),
    wall: new THREE.MeshStandardMaterial({ color: dark ? 0xd5cfc3 : 0xf7f4ec, roughness: 0.94 }),
    floor: new THREE.MeshStandardMaterial({ map: floor, roughness: 0.66 }),
    oak: new THREE.MeshStandardMaterial({
      map: grain.map,
      roughnessMap: quality === 'low' ? null : grain.roughnessMap,
      bumpMap: quality === 'high' ? grain.bumpMap : null,
      bumpScale: 0.002,
    }),
    metal: new THREE.MeshStandardMaterial({ color: 0x716e63, roughness: 0.62, metalness: 0.32 }),
    strip: new THREE.MeshBasicMaterial({ color: profile.strip, toneMapped: false }),
    lining: new THREE.MeshBasicMaterial({ map: lining, color: profile.lining }),
  }
  return {
    materials,
    ceiling,
    updateCatalog,
    dispose() {
      ceiling?.map?.dispose()
      ceiling?.dispose()
      Object.values(materials).forEach(material => material.dispose())
      grain.dispose()
      for (const map of [floor, lining, island.map, featured.map, islandTag, featuredTag]) map.dispose()
    },
  }
}

/** 房间与全部柜体共享的材质表。 */
export type StoreMaterials = ReturnType<typeof createMaterials>['materials']
