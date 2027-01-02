import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import { paperColors } from '../bookAppearance'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateFrontCoverCanvas,
  generateSpineCanvas,
} from '../coverArt'
import type { CoverCache } from '../coverCache'
import { resolveQuality, type Quality } from '../shelfState'
import { createPageBlockTextures, createForeEdgeTexture } from '../shelfTextures'
import { createBookAtlas } from './bookAtlas'
import { jacketFinish, printJacketFinish } from './jacketFinish'
import {
  partitionStoreBooks,
  store,
  wallShelf,
  type BayOptions,
  type BookSlot,
  type CompanionSpine,
  type ShelfBookMeta,
  type ShelfVolume,
  type WallPlacement,
} from './layout'

const resolution = {
  low: { front: 192, spine: 54, anisotropy: 1, budgetMiB: 24 },
  standard: { front: 360, spine: 90, anisotropy: 4, budgetMiB: 64 },
  high: { front: 600, spine: 144, anisotropy: 8, budgetMiB: 128 },
}

type Finish = ReturnType<typeof jacketFinish>
type BookMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial[]>
type ProxyMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshBasicMaterial>

// 远景图集、缩略图简模、完整书衣、特写；放宽回退滞后区间，杜绝缩放临界闪烁。
function lod(ratio: number, previous: number) {
  if (ratio >= (previous >= 3 ? 0.24 : 0.36)) return 3
  if (ratio >= (previous >= 2 ? 0.11 : 0.17)) return 2
  if (ratio >= (previous >= 1 ? 0.04 : 0.07)) return 1
  return 0
}

function resizeSpine(canvas: HTMLCanvasElement, width: number) {
  if (width >= canvas.width) return canvas
  const scaled = document.createElement('canvas')
  scaled.width = width
  scaled.height = Math.round((canvas.height * width) / canvas.width)
  scaled.getContext('2d')!.drawImage(canvas, 0, 0, scaled.width, scaled.height)
  return scaled
}

function wallGeometry() {
  const geometry = new THREE.BoxGeometry()
  // 把朝向过道的 +Z 书脊排到末尾，五个纸面合并成一次绘制。
  const indices = Array.from(geometry.getIndex()!.array)
  geometry.setIndex([...indices.slice(0, 24), ...indices.slice(30), ...indices.slice(24, 30)])
  geometry.clearGroups()
  geometry.addGroup(0, 30, 0)
  geometry.addGroup(30, 6, 1)
  return geometry
}

/** 根据 layout 分配把书放到日系五层钢架的指定层：黄金层优先「面陈」，无空间时紧凑「脊陈」。 */
function placeWall(mesh: ProxyMesh, slot: BookSlot, placement: WallPlacement) {
  const { base, pitch, depth } = wallShelf
  const { side, row, z, style } = placement
  mesh.rotation.order = 'YXZ'
  if (style === 'face') {
    const fw = Math.min(0.32, Math.max(0.24, slot.width * 0.88))
    const fh = Math.min(0.45, Math.max(0.36, slot.height * 0.84))
    const fd = Math.max(0.022, slot.depth * 0.92)
    // 面陈书略向背板后仰 8°，置于钢板前缘内侧，醒目承接顶灯照明。
    const tilt = -0.14
    mesh.scale.set(fw, fh, fd)
    mesh.rotation.set(tilt, side < 0 ? Math.PI / 2 : -Math.PI / 2, 0)
    mesh.position.set(
      side * (store.width / 2 - depth + 0.11),
      base + row * pitch + (fh * Math.cos(tilt)) / 2 + 0.008,
      z,
    )
  } else {
    const height = Math.min(0.43, slot.height * 0.82)
    const thickness = Math.max(0.036, slot.depth * 0.9)
    const bookDepth = Math.min(0.28, slot.width * 0.72)
    mesh.rotation.set(0, (-side * Math.PI) / 2, 0)
    mesh.scale.set(thickness, height, bookDepth)
    mesh.position.set(side * (store.width / 2 - 0.05 - bookDepth / 2), base + row * pitch + height / 2 + 0.008, z)
  }
  mesh.userData.slot = slot
  mesh.updateMatrixWorld()
}

function spineBadgeText(vol: ShelfVolume): string {
  const trimmed = vol.label?.trim() || ''
  if (vol.gap) {
    if (trimmed) return trimmed.slice(0, 4)
    return vol.number != null && Number.isFinite(vol.number) ? `缺${String(vol.number).padStart(2, '0')}` : '缺卷'
  }
  if (trimmed) {
    if (trimmed.length <= 4) return trimmed
    if (vol.number != null && Number.isFinite(vol.number)) return String(vol.number).padStart(2, '0')
    return trimmed.slice(0, 4)
  }
  return vol.number != null && Number.isFinite(vol.number) ? String(vol.number).padStart(2, '0') : '—'
}

/**
 * 将所有同系列展开的真实后续卷册合批为图集网格：
 * - 实卷 / 问题卷合并入 `companion-spines`（禁用卷以暗色 muted 视觉与问题点标示）。
 * - 缺卷占位单独合并入 `companion-gaps`（半透明斜纹石板琥珀占位），两者均写入 `userData.companionSlots`。
 */
function buildCompanionMesh(
  scene: THREE.Scene,
  items: CompanionSpine[],
  anisotropy: number,
  isGap: boolean,
) {
  if (!items.length) return null
  const cols = Math.min(16, Math.max(4, Math.ceil(Math.sqrt(items.length * 3))))
  const rows = Math.ceil(items.length / cols)
  const cellW = 48
  const cellH = 256
  const canvas = document.createElement('canvas')
  canvas.width = cols * cellW
  canvas.height = rows * cellH
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = isGap ? '#5a5044' : '#eceef2'
  ctx.fillRect(0, 0, canvas.width, canvas.height)

  const boxes: THREE.BoxGeometry[] = []
  const paperRectX = 0
  items.forEach((item, idx) => {
    const col = idx % cols
    const row = Math.floor(idx / cols)
    const x = col * cellW
    const y = row * cellH
    const { book } = item.slot
    const vol = item.volume
    const badge = spineBadgeText(vol)

    if (isGap) {
      // 缺卷：低饱和石板琥珀底 + 斜纹提示 + 明确「缺XX」徽章
      ctx.fillStyle = '#4e453b'
      ctx.fillRect(x, y, cellW, cellH)
      ctx.strokeStyle = 'rgba(232,184,88,0.34)'
      ctx.lineWidth = 3
      for (let hy = -cellW; hy < cellH + cellW; hy += 18) {
        ctx.beginPath()
        ctx.moveTo(x, y + hy)
        ctx.lineTo(x + cellW, y + hy - cellW * 0.72)
        ctx.stroke()
      }
      ctx.strokeStyle = 'rgba(238,196,104,0.58)'
      ctx.lineWidth = 2
      ctx.strokeRect(x + 3, y + 3, cellW - 6, cellH - 6)
      ctx.fillStyle = '#c89b44'
      ctx.fillRect(x + 4, y + 8, cellW - 8, 8)
      ctx.fillStyle = 'rgba(244,225,180,0.88)'
      ctx.font = 'bold 16px sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      Array.from('缺卷待补').forEach((ch, ci) => {
        ctx.fillText(ch, x + cellW / 2, y + 54 + ci * 28, cellW - 8)
      })
      ctx.fillStyle = '#f5c21a'
      ctx.fillRect(x + 4, y + 220, cellW - 8, 28)
      ctx.fillStyle = '#282016'
      ctx.font = 'bold 14px sans-serif'
      ctx.fillText(badge, x + cellW / 2, y + 234, cellW - 10)
    } else if (vol.disabled) {
      // 不可用 / 异常卷：压暗去饱和底色 + 细问题色标
      ctx.fillStyle = '#3b4048'
      ctx.fillRect(x, y, cellW, cellH)
      ctx.fillStyle = '#00000038'
      ctx.fillRect(x, y, 2, cellH)
      ctx.fillStyle = '#ffffff18'
      ctx.fillRect(x + cellW - 2, y, 1, cellH)
      ctx.fillStyle = '#8b6d52'
      ctx.fillRect(x + 2, y + 6, cellW - 4, 8)
      const roundShade = ctx.createLinearGradient(x, y, x + cellW, y)
      roundShade.addColorStop(0, 'rgba(0,0,0,0.32)')
      roundShade.addColorStop(0.5, 'rgba(255,255,255,0.04)')
      roundShade.addColorStop(1, 'rgba(0,0,0,0.36)')
      ctx.fillStyle = roundShade
      ctx.fillRect(x, y, cellW, cellH)
      ctx.fillStyle = '#b6beca'
      ctx.font = 'bold 16px sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      Array.from(book.title)
        .slice(0, 7)
        .forEach((ch, ci) => {
          ctx.fillText(ch, x + cellW / 2, y + 32 + ci * 20, cellW - 8)
        })
      // 细问题警示条与徽点
      ctx.fillStyle = '#c8684a'
      ctx.fillRect(x + 2, y + 198, cellW - 4, 10)
      ctx.fillStyle = '#d6d9df'
      ctx.fillRect(x + 5, y + 222, cellW - 10, 26)
      ctx.fillStyle = '#2d3138'
      ctx.font = 'bold 14px sans-serif'
      ctx.fillText(badge, x + cellW / 2, y + 235, cellW - 12)
    } else {
      // 正常真实卷册：保持原系列视觉识别
      ctx.fillStyle = book.bgPrimary || '#2d3748'
      ctx.fillRect(x, y, cellW, cellH)
      ctx.fillStyle = '#00000028'
      ctx.fillRect(x, y, 2, cellH)
      ctx.fillStyle = '#ffffff30'
      ctx.fillRect(x + cellW - 2, y, 1, cellH)
      ctx.fillStyle = book.accent || '#f5c216'
      ctx.fillRect(x + 2, y + 6, cellW - 4, 8)
      const edgeShade = ctx.createLinearGradient(x, y, x, y + cellH)
      edgeShade.addColorStop(0, 'rgba(0,0,0,0.28)')
      edgeShade.addColorStop(0.05, 'rgba(0,0,0,0)')
      edgeShade.addColorStop(0.95, 'rgba(0,0,0,0)')
      edgeShade.addColorStop(1, 'rgba(0,0,0,0.34)')
      ctx.fillStyle = edgeShade
      ctx.fillRect(x, y, cellW, cellH)
      const roundShade = ctx.createLinearGradient(x, y, x + cellW, y)
      roundShade.addColorStop(0, 'rgba(0,0,0,0.26)')
      roundShade.addColorStop(0.18, 'rgba(255,255,255,0.12)')
      roundShade.addColorStop(0.55, 'rgba(255,255,255,0)')
      roundShade.addColorStop(1, 'rgba(0,0,0,0.3)')
      ctx.fillStyle = roundShade
      ctx.fillRect(x, y, cellW, cellH)
      const ink = book.secondaryAccent || '#ffffff'
      ctx.fillStyle = ink
      ctx.font = 'bold 17px sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      Array.from(book.title)
        .slice(0, 7)
        .forEach((ch, ci) => {
          ctx.fillText(ch, x + cellW / 2, y + 32 + ci * 20, cellW - 8)
        })
      const progress = vol.progress ?? book.progress
      const finished = Boolean(vol.finished ?? (book as ShelfBookMeta).finished ?? (progress != null && progress >= 1))
      const bandColor = finished
        ? '#1e694d'
        : progress != null && progress > 0 && progress < 1
          ? '#f5c21a'
          : book.accent || '#d9ae70'
      ctx.fillStyle = bandColor
      ctx.fillRect(x + 1, y + 196, cellW - 2, 22)
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(x + 5, y + 223, cellW - 10, 25)
      ctx.fillStyle = '#182230'
      ctx.font = 'bold 15px sans-serif'
      ctx.fillText(badge, x + cellW / 2, y + 236, cellW - 12)
    }

    const box = new THREE.BoxGeometry(item.thickness, item.height, item.depth)
    box.rotateY((-item.side * Math.PI) / 2)
    box.translate(item.position[0], item.position[1], item.position[2])
    const uv = box.attributes.uv
    const u0 = (x + 2) / canvas.width
    const u1 = (x + cellW - 2) / canvas.width
    const vTop = 1 - (y + 2) / canvas.height
    const vBot = 1 - (y + cellH - 2) / canvas.height
    for (let i = 0; i < uv.count; i++) {
      const face = Math.floor(i / 4)
      if (face === 4) {
        uv.setXY(i, u0 + uv.getX(i) * (u1 - u0), vBot + uv.getY(i) * (vTop - vBot))
      } else {
        uv.setXY(i, (paperRectX + 1) / canvas.width, 1 - 1 / canvas.height)
      }
    }
    boxes.push(box)
  })

  const geometry = mergeGeometries(boxes)
  boxes.forEach(b => b.dispose())
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  map.anisotropy = anisotropy
  const material = isGap
    ? new THREE.MeshStandardMaterial({
        map,
        transparent: true,
        opacity: 0.72,
        depthWrite: false,
        roughness: 0.68,
        metalness: 0.02,
        envMapIntensity: 0.4,
      })
    : new THREE.MeshStandardMaterial({ map, roughness: 0.44, metalness: 0.04, envMapIntensity: 0.68 })
  const mesh = new THREE.Mesh(geometry, material)
  mesh.name = isGap ? 'companion-gaps' : 'companion-spines'
  mesh.castShadow = !isGap && anisotropy > 1
  mesh.receiveShadow = true
  mesh.userData.companionSlots = items
  scene.add(mesh)
  return {
    dispose() {
      mesh.removeFromParent()
      geometry.dispose()
      material.dispose()
      map.dispose()
      canvas.width = canvas.height = 0
    },
  }
}

function createCompanionBatch(scene: THREE.Scene, companions: CompanionSpine[], anisotropy: number) {
  if (!companions.length) return null
  const solid = companions.filter(item => !item.volume.gap)
  const gaps = companions.filter(item => Boolean(item.volume.gap))
  const parts = [
    buildCompanionMesh(scene, solid, anisotropy, false),
    buildCompanionMesh(scene, gaps, anisotropy, true),
  ].filter((part): part is NonNullable<typeof part> => part !== null)
  if (!parts.length) return null
  return {
    dispose() {
      parts.forEach(part => part.dispose())
    },
  }
}

// 仅包含影响印刷的字段；简介、评分、进度等更新不需要重新生成两面书衣。
function artworkKey({ book }: BookSlot, finish: Finish) {
  return JSON.stringify([
    book.source,
    book.coverUrl,
    book.title,
    book.subtitle,
    book.author,
    book.volumeNumber,
    book.publisher,
    book.artKind,
    book.accent,
    book.secondaryAccent,
    book.bgPrimary,
    book.bgSecondary,
    finish.band,
    finish.readingState,
  ])
}

/** 每个书目一套书衣；黄金层面陈书与 01/02 展台书共享高清书衣渲染，同系列多卷以合批书脊紧邻展开。 */
export function createBooks(
  scene: THREE.Scene,
  slots: BookSlot[],
  quality: Quality,
  invalidate: () => void,
  covers: CoverCache,
  pinIds?: ReadonlySet<string>,
  bayOptions?: BayOptions,
  still = false,
) {
  const resolvedQuality = resolveQuality(quality)
  const detail = resolution[resolvedQuality]
  const geometry = new THREE.BoxGeometry()
  // ±Y 的两个切口使用同一种纸张，合并连续的索引区间，共用一次绘制。
  geometry.clearGroups()
  geometry.addGroup(0, 6, 0)
  geometry.addGroup(6, 6, 1)
  geometry.addGroup(12, 12, 2)
  geometry.addGroup(24, 6, 3)
  geometry.addGroup(30, 6, 4)
  const wallGeo = wallGeometry()
  const top = createPageBlockTextures(true)
  const side = createPageBlockTextures(false)
  function paper(textures: typeof top, aged = false) {
    return new THREE.MeshStandardMaterial({
      map: textures.map,
      color: aged ? paperColors.aged : paperColors.fresh,
      bumpMap: resolvedQuality === 'low' ? null : textures.bumpMap,
      bumpScale: 0.0004,
      roughness: 0.94,
    })
  }
  const cut = paper(side)
  const edges = paper(top)
  const agedCut = paper(side, true)
  const agedEdges = paper(top, true)
  const foreEdgeMats = new Map<
    string,
    { mat: THREE.MeshStandardMaterial; tex: ReturnType<typeof createForeEdgeTexture> }
  >()
  function getForeEdgeMat(finish: Finish) {
    if (finish.foreEdgePrint === 'none') return finish.aged ? agedCut : cut
    const key = `${finish.foreEdgePrint}:${finish.foreEdgePalette.main}:${finish.foreEdgePalette.accent}`
    let entry = foreEdgeMats.get(key)
    if (!entry) {
      const tex = createForeEdgeTexture(
        finish.foreEdgePrint,
        finish.foreEdgePalette.main,
        finish.foreEdgePalette.accent,
      )
      entry = { tex, mat: new THREE.MeshStandardMaterial({ map: tex.map, roughness: 0.9 }) }
      foreEdgeMats.set(key, entry)
    }
    return entry.mat
  }
  const plain = new THREE.MeshStandardMaterial({ color: 0xf4f6f9, roughness: 0.65 })
  const pickMaterial = new THREE.MeshBasicMaterial({ visible: false })
  const cueGeo = new THREE.BoxGeometry(1, 1, 1)
  const readingRibbonMat = new THREE.MeshStandardMaterial({ color: 0xd94e34, roughness: 0.52, metalness: 0.04 })
  const doneRibbonMat = new THREE.MeshStandardMaterial({ color: 0x1e7a58, roughness: 0.5, metalness: 0.04 })
  const barTrackMat = new THREE.MeshBasicMaterial({ color: 0x141c28, transparent: true, opacity: 0.46 })
  const barFillMat = new THREE.MeshBasicMaterial({ color: 0xf2be16 })
  const barDoneMat = new THREE.MeshBasicMaterial({ color: 0x228a62 })
  const targets: ProxyMesh[] = []
  let atlas: ReturnType<typeof createBookAtlas>
  let companionBatch: ReturnType<typeof createCompanionBatch> = null
  let disposed = false
  let exploreLoading = false
  let isStill = still
  let initialized = false
  let previousExploreSig = ''
  const previousPlacementById = new Map<string, 'display' | 'wall'>()
  const motion = typeof window !== 'undefined' ? window.matchMedia?.('(prefers-reduced-motion: reduce)') : undefined
  const skipMotion = () => isStill || !!motion?.matches
  const arrivals = new Map<string, { start: number; delay: number; kind: 'explore' | 'display' | 'wall'; side: -1 | 1 }>()
  const exploreOrder = new Map<string, number>()
  const tempPos = new THREE.Vector3()
  const tempQuat = new THREE.Quaternion()
  const tempScale = new THREE.Vector3()
  const tempMatrix = new THREE.Matrix4()
  const tempProxy = { matrixWorld: new THREE.Matrix4() } as ProxyMesh

  function cover(canvas: HTMLCanvasElement, finish: Finish, spine = false) {
    printJacketFinish(canvas, finish, spine)
    const map = new THREE.CanvasTexture(canvas)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = detail.anisotropy
    const material = new THREE.MeshStandardMaterial({
      map,
      roughness: finish.roughness,
      metalness: finish.holoFoil ? 0.34 : finish.foilTitle ? 0.2 : 0.02,
      envMapIntensity: finish.wrapped || finish.holoFoil ? 0.92 : 0.65,
    })
    return { canvas, map, material }
  }

  interface StatusCue {
    ribbon: THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial>
    track: THREE.Mesh<THREE.BoxGeometry, THREE.MeshBasicMaterial>
    fill: THREE.Mesh<THREE.BoxGeometry, THREE.MeshBasicMaterial>
  }

  interface Entry {
    slot: BookSlot
    key: string
    finish: Finish
    index: number
    displayProxy: ProxyMesh
    wallProxy: ProxyMesh
    displayLevel: number
    wallLevel: number
    wallPlacement?: WallPlacement
    mesh: BookMesh
    wall: BookMesh
    statusCue?: StatusCue
    realImage?: HTMLImageElement
    jacket?: {
      front: ReturnType<typeof cover>
      spine: ReturnType<typeof cover>
      level: number
      settled: boolean
      cancel?: () => void
    }
  }
  const entries = new Map<string, Entry>()

  function syncStatusCue(entry: Entry, displaySlot?: BookSlot) {
    const book = displaySlot?.book as ShelfBookMeta | undefined
    const progress = book?.progress
    const finished = Boolean(book?.finished || (progress != null && progress >= 1))
    const show = Boolean(displaySlot?.region === 'featured' && (finished || (progress != null && progress > 0)))
    if (!show || !displaySlot) {
      if (entry.statusCue) {
        entry.statusCue.ribbon.visible = false
        entry.statusCue.track.visible = false
        entry.statusCue.fill.visible = false
      }
      return
    }
    if (!entry.statusCue) {
      const ribbon = new THREE.Mesh(cueGeo, readingRibbonMat)
      const track = new THREE.Mesh(cueGeo, barTrackMat)
      const fill = new THREE.Mesh(cueGeo, barFillMat)
      ribbon.name = `ribbon:${displaySlot.book.id}`
      track.name = `progress-track:${displaySlot.book.id}`
      fill.name = `progress-fill:${displaySlot.book.id}`
      ribbon.raycast = track.raycast = fill.raycast = () => {}
      entry.mesh.add(ribbon, track, fill)
      entry.statusCue = { ribbon, track, fill }
    }
    const { ribbon, track, fill } = entry.statusCue
    const w = Math.max(0.05, displaySlot.width)
    const h = Math.max(0.08, displaySlot.height)
    const d = Math.max(0.008, displaySlot.depth)
    const ratio = finished ? 1 : THREE.MathUtils.clamp(progress ?? 0, 0.04, 1)
    ribbon.visible = track.visible = fill.visible = true
    ribbon.material = finished ? doneRibbonMat : readingRibbonMat
    ribbon.scale.set(0.018 / w, 0.032 / h, 0.005 / d)
    ribbon.position.set(-0.34 + 0.68 * ratio, 0.5 + 0.007 / h, 0.5 + 0.003 / d)
    track.scale.set(0.84, 0.006 / h, 0.003 / d)
    track.position.set(0, -0.5 + 0.014 / h, 0.5 + 0.002 / d)
    fill.material = finished ? barDoneMat : barFillMat
    fill.scale.set(0.84 * ratio, 0.006 / h, 0.004 / d)
    fill.position.set(-0.42 + 0.42 * ratio, -0.5 + 0.014 / h, 0.5 + 0.003 / d)
  }

  function releaseJacket(entry: Entry) {
    const jacket = entry.jacket
    if (!jacket) return
    entry.jacket = undefined
    jacket.cancel?.()
    entry.mesh.material[1] = entry.mesh.material[3] = entry.wall.material[1] = plain
    if (entry.wall.material.length > 3) entry.wall.material[3] = plain
    for (const { map, material } of [jacket.front, jacket.spine]) {
      material.dispose()
      map.dispose()
      map.image.width = map.image.height = 0
    }
  }

  function remove(entry: Entry) {
    releaseJacket(entry)
    entry.realImage = undefined
    entry.mesh.removeFromParent()
    entry.wall.removeFromParent()
    entry.displayProxy.removeFromParent()
    entry.wallProxy.removeFromParent()
    entries.delete(entry.slot.book.id)
  }

  function reconcile(next: BookSlot[], pins?: ReadonlySet<string>, nextBayOptions?: BayOptions) {
    if (disposed) return
    atlas?.dispose()
    atlas = createBookAtlas(scene, next)
    const plan = partitionStoreBooks(next, undefined, nextBayOptions)
    companionBatch?.dispose()
    companionBatch = createCompanionBatch(scene, plan.companions, detail.anisotropy)
    const ids = new Set(next.map(slot => slot.book.id))
    for (const [id, entry] of entries) if (!ids.has(id)) remove(entry)
    targets.length = 0
    const nextPlacementById = new Map<string, 'display' | 'wall'>()
    let arrivingLibraryIdx = 0
    next.forEach((slot, index) => {
      const id = slot.book.id
      const displaySlot = plan.displayById.get(id)
      const wallPlacement = plan.wallById.get(id)
      const effectiveSlot = displaySlot ?? slot
      const finish = jacketFinish(effectiveSlot, pins?.has(id) ?? false)
      const key = artworkKey(effectiveSlot, finish)
      let entry = entries.get(id)
      if (!entry) {
        const edge = finish.aged ? agedEdges : edges
        const sideMat = getForeEdgeMat(finish)
        // +X 小口、-X 书脊、±Y 纸边、+Z 封面、-Z 封底。
        const mesh = new THREE.Mesh(geometry, [sideMat, plain, edge, plain, plain])
        const upright = new THREE.Mesh(wallGeo, [edge, plain])
        mesh.name = `display:${id}`
        upright.name = `wall:${id}`
        const displayProxy = new THREE.Mesh(geometry, pickMaterial)
        const wallProxy = new THREE.Mesh(wallGeo, pickMaterial)
        wallProxy.userData.wallBook = true
        mesh.raycast = upright.raycast = () => {}
        mesh.matrixAutoUpdate = upright.matrixAutoUpdate = false
        mesh.castShadow = upright.castShadow = resolvedQuality !== 'low'
        mesh.receiveShadow = upright.receiveShadow = true
        scene.add(mesh, upright)
        entry = {
          mesh,
          wall: upright,
          slot: effectiveSlot,
          finish,
          key,
          index,
          displayProxy,
          wallProxy,
          displayLevel: 0,
          wallLevel: 0,
          wallPlacement,
        }
        entries.set(id, entry)
      } else {
        if (entry.key !== key) {
          releaseJacket(entry)
          entry.realImage = undefined
        }
        Object.assign(entry, { slot: effectiveSlot, finish, key, index, wallPlacement })
      }
      const { displayProxy: mesh, wallProxy, jacket } = entry
      if (jacket) atlas.paint(index, jacket.front.canvas, jacket.spine.canvas)
      // Raycaster 不会跳过 visible=false 的对象，场景中只挂载当前书位的拾取代理。
      mesh.visible = !!displaySlot
      wallProxy.visible = !!wallPlacement
      if (!displaySlot) mesh.removeFromParent()
      if (!wallPlacement) wallProxy.removeFromParent()
      syncStatusCue(entry, displaySlot)
      if (displaySlot) {
        if (!mesh.parent) scene.add(mesh)
        mesh.userData.slot = displaySlot
        mesh.position.fromArray(displaySlot.position)
        mesh.scale.set(displaySlot.width, displaySlot.height, displaySlot.depth)
        mesh.rotation.order = 'YXZ'
        mesh.rotation.set(
          displaySlot.tiltX ?? (displaySlot.style === 'flat' ? -Math.PI / 2 : 0),
          displaySlot.rotationY,
          0,
        )
        mesh.updateMatrixWorld()
        targets.push(mesh)
        nextPlacementById.set(id, 'display')
        if (
          initialized &&
          !skipMotion() &&
          !slot.book.exploreComicId &&
          previousPlacementById.get(id) !== 'display'
        ) {
          arrivals.set(id, {
            start: -1,
            delay: Math.min(arrivingLibraryIdx++ * 18, 220),
            kind: 'display',
            side: -1,
          })
        }
      } else if (wallPlacement) {
        if (!wallProxy.parent) scene.add(wallProxy)
        // 黄金层「面陈」书需要完整封面材质（front 在 +Z 面），因此切换为 full geometry。
        if (wallPlacement.style === 'face') {
          if (entry.wall.geometry !== geometry) entry.wall.geometry = geometry
          if (wallProxy.geometry !== geometry) wallProxy.geometry = geometry
          const edge = finish.aged ? agedEdges : edges
          const sideMat = getForeEdgeMat(finish)
          if (entry.wall.material.length !== 5) {
            entry.wall.material = [
              sideMat,
              entry.jacket?.spine.material ?? plain,
              edge,
              entry.jacket?.front.material ?? plain,
              plain,
            ]
          }
        } else {
          if (entry.wall.geometry !== wallGeo) entry.wall.geometry = wallGeo
          if (wallProxy.geometry !== wallGeo) wallProxy.geometry = wallGeo
          const edge = finish.aged ? agedEdges : edges
          if (entry.wall.material.length !== 2) {
            entry.wall.material = [edge, entry.jacket?.spine.material ?? plain]
          }
        }
        placeWall(wallProxy, slot, wallPlacement)
        nextPlacementById.set(id, 'wall')
        if (initialized && !skipMotion() && previousPlacementById.get(id) !== 'wall') {
          arrivals.set(id, {
            start: -1,
            delay: Math.min(arrivingLibraryIdx++ * 18, 220),
            kind: 'wall',
            side: wallPlacement.side,
          })
        }
      }
    })
    for (const id of Array.from(arrivals.keys())) {
      if (!ids.has(id)) arrivals.delete(id)
    }
    previousPlacementById.clear()
    for (const [id, kind] of nextPlacementById) previousPlacementById.set(id, kind)
    // 记录 01 漫画推荐展台排序顺序；切换排序返回新书目时触发阶梯瀑布落位动画。
    exploreOrder.clear()
    const exploreIds = plan.island.map(slot => slot.book.id)
    exploreIds.forEach((id, i) => exploreOrder.set(id, i))
    const exploreSig = exploreIds.join('|')
    if (exploreSig && exploreSig !== previousExploreSig) {
      if (previousExploreSig && !skipMotion()) {
        exploreIds.forEach((id, i) => {
          arrivals.set(id, { start: -1, delay: i * 24, kind: 'explore', side: -1 })
        })
      }
      previousExploreSig = exploreSig
    } else if (!exploreSig) {
      previousExploreSig = ''
      for (const [id, a] of arrivals) {
        if (a.kind === 'explore') arrivals.delete(id)
      }
    }
    initialized = true
    invalidate()
  }
  reconcile(slots, pinIds, bayOptions)

  function setExploreLoading(loading: boolean) {
    if (exploreLoading === loading) return
    exploreLoading = loading
    invalidate()
  }

  function setStill(nextStill: boolean) {
    if (isStill === nextStill) return
    isStill = nextStill
    if (isStill && arrivals.size) {
      arrivals.clear()
      invalidate()
    }
  }

  function makeJacket(entry: Entry, level: number) {
    const {
      slot: { book },
      finish,
    } = entry
    const width = level === 1 ? 96 : level === 2 ? Math.round(detail.front * 0.7) : detail.front
    const spineWidth = level === 1 ? 20 : level === 2 ? Math.round(detail.spine * 0.7) : detail.spine
    const frontCanvas = generateFrontCoverCanvas(book, width)
    const spineCanvas = resizeSpine(generateSpineCanvas(book), spineWidth)
    // 升级 LOD 时若真实封面已解码过，直接同步绘制真图，杜绝回退成占位插画造成的闪烁！
    if (entry.realImage) {
      drawRealImageOnFrontCover(frontCanvas, entry.realImage)
      drawRealImageOnSpine(spineCanvas, entry.realImage)
    }
    const front = cover(frontCanvas, finish)
    const spine = cover(spineCanvas, finish, true)
    atlas.paint(entry.index, front.canvas, spine.canvas)
    entry.mesh.material[1] = spine.material
    entry.mesh.material[3] = front.material
    if (entry.wallPlacement?.style === 'face') {
      entry.wall.material[1] = spine.material
      entry.wall.material[3] = front.material
    } else {
      entry.wall.material[1] = spine.material
    }
    entry.jacket = { front, spine, level, settled: Boolean(entry.realImage) }
  }

  function request(entry: Entry, priority: number) {
    const {
      jacket,
      slot: { book },
    } = entry
    if (!jacket || jacket.cancel || jacket.settled || !book.coverUrl) return
    jacket.cancel = covers.request(book.coverUrl, priority, image => {
      if (disposed || entry.jacket !== jacket) return
      jacket.cancel = undefined
      jacket.settled = true
      if (!image) return
      entry.realImage = image
      drawRealImageOnFrontCover(jacket.front.canvas, image)
      printJacketFinish(jacket.front.canvas, entry.finish)
      drawRealImageOnSpine(jacket.spine.canvas, image)
      atlas.paint(entry.index, jacket.front.canvas, jacket.spine.canvas)
      jacket.front.map.needsUpdate = jacket.spine.map.needsUpdate = true
      invalidate()
    })
  }

  // 按特写上限保守估计 RGBA8 + mip；降级时继续复用已生成的高精书衣。
  const pixels =
    detail.front * Math.round((detail.front * 860) / 600) + detail.spine * Math.round((detail.spine * 1024) / 144)
  const capacity = Math.max(1, Math.floor((detail.budgetMiB * 1024 * 1024) / ((pixels * 4 * 4) / 3)))
  const frustum = new THREE.Frustum()
  const matrix = new THREE.Matrix4()
  const position = new THREE.Vector3()
  const clip = new THREE.Matrix4()
  function projection(proxy: ProxyMesh) {
    if (!proxy.visible || !frustum.intersectsObject(proxy)) return 0
    clip.multiplyMatrices(matrix, proxy.matrixWorld)
    let left = Infinity,
      right = -Infinity,
      bottom = Infinity,
      top = -Infinity
    for (let i = 0; i < 8; i++) {
      position.set((i & 1) - 0.5, ((i >> 1) & 1) - 0.5, ((i >> 2) & 1) - 0.5).applyMatrix4(clip)
      left = Math.min(left, position.x)
      right = Math.max(right, position.x)
      bottom = Math.min(bottom, position.y)
      top = Math.max(top, position.y)
    }
    if (left > 1 || right < -1 || bottom > 1 || top < -1) return 0
    return Math.max(right - left, top - bottom) / 2
  }
  function present(
    proxy: ProxyMesh,
    visual: BookMesh,
    level: number,
    index: number,
    batch: typeof atlas.wall,
    visualMatrix?: THREE.Matrix4,
  ) {
    visual.visible = proxy.visible && level >= 2
    if (visual.visible) {
      visual.matrix.copy(visualMatrix ?? proxy.matrix)
      visual.matrixWorldNeedsUpdate = true
    }
    if (visualMatrix) {
      tempProxy.matrixWorld.copy(visualMatrix)
      batch.set(index, tempProxy, proxy.visible && !visual.visible)
    } else {
      batch.set(index, proxy, proxy.visible && !visual.visible)
    }
  }
  function update(camera: THREE.PerspectiveCamera, now = performance.now()) {
    if (disposed) return
    camera.updateWorldMatrix(true, false)
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse))
    const visible: { entry: Entry; score: number; level: number }[] = []
    let resident = 0
    for (const entry of entries.values()) {
      if (entry.jacket) resident++
      const { displayProxy, wallProxy, wallPlacement } = entry
      if (!wallPlacement) displayProxy.updateMatrixWorld()
      const display = wallPlacement ? 0 : projection(displayProxy)
      const wall = wallPlacement ? projection(wallProxy) : 0
      entry.displayLevel = wallPlacement ? 0 : lod(display, entry.displayLevel)
      entry.wallLevel = wallPlacement ? lod(wall, entry.wallLevel) : 0
      const level = Math.max(entry.displayLevel, entry.wallLevel)
      if (!level) continue
      position.copy(wallPlacement ? wallProxy.position : displayProxy.position).applyMatrix4(matrix)
      visible.push({ entry, level, score: position.x ** 2 + position.y ** 2 - level * 3 })
    }
    visible.sort((a, b) => a.score - b.score)
    const wanted = new Set(visible.slice(0, capacity).map(item => item.entry))
    for (const entry of entries.values()) {
      if (!wanted.has(entry) && entry.jacket?.cancel) {
        entry.jacket.cancel()
        entry.jacket.cancel = undefined
      }
    }
    let generated = false
    for (const [priority, { entry, level }] of visible.entries()) {
      if (priority >= capacity) break
      if (!entry.jacket || entry.jacket.level < level) {
        if (generated) {
          invalidate()
          break
        }
        if (entry.jacket) releaseJacket(entry)
        else if (resident >= capacity) {
          for (const old of entries.values()) {
            if (old.jacket && !wanted.has(old)) {
              releaseJacket(old)
              break
            }
          }
        }
        makeJacket(entry, level)
        generated = true
      }
      request(entry, priority)
    }
    let animating = false
    const reduced = skipMotion()
    for (const entry of entries.values()) {
      const { displayProxy, wallProxy, mesh, wall, index, wallPlacement } = entry
      const id = entry.slot.book.id
      const ready = entry.jacket?.level ?? 0
      let displayMatrix: THREE.Matrix4 | undefined
      let wallMatrix: THREE.Matrix4 | undefined
      if (!reduced) {
        const arrival = arrivals.get(id)
        if (arrival && ((arrival.kind === 'wall' && wallProxy.visible) || (arrival.kind !== 'wall' && displayProxy.visible))) {
          if (arrival.start < 0) arrival.start = now
          const elapsed = now - arrival.start - arrival.delay
          const duration = arrival.kind === 'explore' ? 320 : 280
          if (elapsed < duration) {
            animating = true
            const ease = elapsed < 0 ? 0 : 1 - (1 - elapsed / duration) ** 3
            if (arrival.kind === 'explore') {
              displayProxy.matrix.decompose(tempPos, tempQuat, tempScale)
              tempPos.y += (1 - ease) * 0.14
              tempScale.multiplyScalar(0.72 + 0.28 * ease)
              tempMatrix.compose(tempPos, tempQuat, tempScale)
              displayMatrix = tempMatrix
            } else if (arrival.kind === 'display') {
              displayProxy.matrix.decompose(tempPos, tempQuat, tempScale)
              tempPos.y += (1 - ease) * 0.09
              tempScale.multiplyScalar(0.88 + 0.12 * ease)
              tempMatrix.compose(tempPos, tempQuat, tempScale)
              displayMatrix = tempMatrix
            } else {
              wallProxy.matrix.decompose(tempPos, tempQuat, tempScale)
              tempPos.x += -arrival.side * (1 - ease) * 0.09
              tempScale.multiplyScalar(0.92 + 0.08 * ease)
              tempMatrix.compose(tempPos, tempQuat, tempScale)
              wallMatrix = tempMatrix
            }
          } else {
            arrivals.delete(id)
          }
        } else if (exploreLoading && !wallPlacement && displayProxy.visible && entry.slot.book.exploreComicId) {
          animating = true
          const order = exploreOrder.get(id) ?? 0
          const wave = 0.5 + 0.5 * Math.sin(now * 0.0068 - order * 0.42)
          displayProxy.matrix.decompose(tempPos, tempQuat, tempScale)
          tempPos.y -= 0.008 + wave * 0.016
          tempScale.multiplyScalar(0.955 + (1 - wave) * 0.03)
          tempMatrix.compose(tempPos, tempQuat, tempScale)
          displayMatrix = tempMatrix
        }
      }
      present(displayProxy, mesh, Math.min(ready, entry.displayLevel), index, atlas.display, displayMatrix)
      // 面陈钢架书使用 display 批次（含 front + spine UV），避免远景缩略图误画成纯书脊。
      const wallBatch = wallPlacement?.style === 'face' ? atlas.display : atlas.wall
      present(wallProxy, wall, Math.min(ready, entry.wallLevel), index, wallBatch, wallMatrix)
    }
    if (animating) invalidate()
    atlas.display.flush()
    atlas.wall.flush()
  }

  function dispose() {
    if (disposed) return
    disposed = true
    for (const entry of entries.values()) remove(entry)
    targets.length = 0
    companionBatch?.dispose()
    atlas.dispose()
    pickMaterial.dispose()
    cueGeo.dispose()
    readingRibbonMat.dispose()
    doneRibbonMat.dispose()
    barTrackMat.dispose()
    barFillMat.dispose()
    barDoneMat.dispose()
    wallGeo.dispose()
    geometry.dispose()
    cut.dispose()
    edges.dispose()
    agedCut.dispose()
    agedEdges.dispose()
    for (const entry of foreEdgeMats.values()) {
      entry.mat.dispose()
      entry.tex.dispose()
    }
    foreEdgeMats.clear()
    plain.dispose()
    side.dispose()
    top.dispose()
  }

  return { targets, update, reconcile, setExploreLoading, setStill, dispose }
}
