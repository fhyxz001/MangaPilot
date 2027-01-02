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
import type { Quality } from '../shelfState'
import { createPageBlockTextures, createForeEdgeTexture } from '../shelfTextures'
import { createBookAtlas } from './bookAtlas'
import { jacketFinish, printJacketFinish } from './jacketFinish'
import { partitionStoreBooks, store, wallShelf, type BookSlot, type CompanionSpine, type WallPlacement } from './layout'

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

/**
 * 将所有同系列展开的真实后续卷册（Vol.02..N）合批为单个 Mesh + 单张图集，
 * 每条书脊保留所属真实系列配色、标题与真实卷号，零多余绘制开销。
 */
function createCompanionBatch(scene: THREE.Scene, companions: CompanionSpine[], anisotropy: number) {
  if (!companions.length) return null
  const cols = Math.min(16, Math.max(4, Math.ceil(Math.sqrt(companions.length * 3))))
  const rows = Math.ceil(companions.length / cols)
  const cellW = 48
  const cellH = 256
  const canvas = document.createElement('canvas')
  canvas.width = cols * cellW
  canvas.height = rows * cellH
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#eceef2'
  ctx.fillRect(0, 0, canvas.width, canvas.height)

  const boxes: THREE.BoxGeometry[] = []
  const paperRectX = 0
  companions.forEach((item, idx) => {
    const col = idx % cols
    const row = Math.floor(idx / cols)
    const x = col * cellW
    const y = row * cellH
    const { book } = item.slot
    // 书脊主色（紧扣原系列视觉识别）
    ctx.fillStyle = book.bgPrimary || '#2d3748'
    ctx.fillRect(x, y, cellW, cellH)
    // 右侧极细书脊分缝高光/阴影线
    ctx.fillStyle = '#00000028'
    ctx.fillRect(x, y, 2, cellH)
    ctx.fillStyle = '#ffffff30'
    ctx.fillRect(x + cellW - 2, y, 1, cellH)
    // 顶部系列装饰色条 + 书顶/书底真实装订微暗边
    ctx.fillStyle = book.accent || '#f5c216'
    ctx.fillRect(x + 2, y + 6, cellW - 4, 8)
    const edgeShade = ctx.createLinearGradient(x, y, x, y + cellH)
    edgeShade.addColorStop(0, 'rgba(0,0,0,0.28)')
    edgeShade.addColorStop(0.05, 'rgba(0,0,0,0)')
    edgeShade.addColorStop(0.95, 'rgba(0,0,0,0)')
    edgeShade.addColorStop(1, 'rgba(0,0,0,0.34)')
    ctx.fillStyle = edgeShade
    ctx.fillRect(x, y, cellW, cellH)
    // 两侧微弱弧面阴影，让紧密排布的书脊显出圆润脊背立体感
    const roundShade = ctx.createLinearGradient(x, y, x + cellW, y)
    roundShade.addColorStop(0, 'rgba(0,0,0,0.26)')
    roundShade.addColorStop(0.18, 'rgba(255,255,255,0.12)')
    roundShade.addColorStop(0.55, 'rgba(255,255,255,0)')
    roundShade.addColorStop(1, 'rgba(0,0,0,0.3)')
    ctx.fillStyle = roundShade
    ctx.fillRect(x, y, cellW, cellH)
    // 竖排书名（取前 7 字）
    const ink = book.secondaryAccent || '#ffffff'
    ctx.fillStyle = ink
    ctx.font = 'bold 17px sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    const chars = Array.from(book.title).slice(0, 7)
    chars.forEach((ch, ci) => {
      ctx.fillText(ch, x + cellW / 2, y + 32 + ci * 20, cellW - 8)
    })
    // 统一风格腰封（反映真实系列状态）
    const progress = book.progress
    const bandColor =
      progress != null && progress > 0 && progress < 1
        ? '#f5c21a'
        : progress === 1
          ? '#1e694d'
          : book.accent || '#d9ae70'
    ctx.fillStyle = bandColor
    ctx.fillRect(x + 1, y + 196, cellW - 2, 22)
    // 底部真实卷号徽章（02, 03, ...）
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(x + 6, y + 224, cellW - 12, 24)
    ctx.fillStyle = '#182230'
    ctx.font = 'bold 16px sans-serif'
    ctx.fillText(String(item.volume).padStart(2, '0'), x + cellW / 2, y + 236, cellW - 14)

    const box = new THREE.BoxGeometry(item.thickness, item.height, item.depth)
    box.rotateY((-item.side * Math.PI) / 2)
    box.translate(item.position[0], item.position[1], item.position[2])
    const uv = box.attributes.uv
    const u0 = (x + 2) / canvas.width
    const u1 = (x + cellW - 2) / canvas.width
    const vTop = 1 - (y + 2) / canvas.height
    const vBot = 1 - (y + cellH - 2) / canvas.height
    // +Z 为书脊朝向，其余 5 面采样纸边角落色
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
  const material = new THREE.MeshStandardMaterial({ map, roughness: 0.44, metalness: 0.04, envMapIntensity: 0.68 })
  const mesh = new THREE.Mesh(geometry, material)
  mesh.name = 'companion-spines'
  mesh.castShadow = anisotropy > 1
  mesh.receiveShadow = true
  mesh.userData.companionSlots = companions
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
) {
  const detail = resolution[quality]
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
      bumpMap: quality === 'low' ? null : textures.bumpMap,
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
  const targets: ProxyMesh[] = []
  let atlas: ReturnType<typeof createBookAtlas>
  let companionBatch: ReturnType<typeof createCompanionBatch> = null
  let disposed = false
  let exploreLoading = false
  let previousExploreSig = ''
  const motion = typeof window !== 'undefined' ? window.matchMedia?.('(prefers-reduced-motion: reduce)') : undefined
  const skipMotion = () => quality === 'low' || !!motion?.matches
  const arrivals = new Map<string, { start: number; delay: number }>()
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

  function reconcile(next: BookSlot[], pins?: ReadonlySet<string>) {
    if (disposed) return
    atlas?.dispose()
    atlas = createBookAtlas(scene, next)
    const plan = partitionStoreBooks(next)
    companionBatch?.dispose()
    companionBatch = createCompanionBatch(scene, plan.companions, detail.anisotropy)
    const ids = new Set(next.map(slot => slot.book.id))
    for (const [id, entry] of entries) if (!ids.has(id)) remove(entry)
    targets.length = 0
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
        mesh.castShadow = upright.castShadow = quality !== 'low'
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
      }
    })
    // 记录 01 漫画推荐展台排序顺序；切换排序返回新书目时触发阶梯瀑布落位动画。
    exploreOrder.clear()
    const exploreIds = plan.island.map(slot => slot.book.id)
    exploreIds.forEach((id, i) => exploreOrder.set(id, i))
    const exploreSig = exploreIds.join('|')
    if (exploreSig && exploreSig !== previousExploreSig) {
      if (previousExploreSig && !skipMotion()) {
        arrivals.clear()
        exploreIds.forEach((id, i) => {
          arrivals.set(id, { start: -1, delay: i * 24 })
        })
      }
      previousExploreSig = exploreSig
    } else if (!exploreSig) {
      previousExploreSig = ''
      arrivals.clear()
    }
    invalidate()
  }
  reconcile(slots, pinIds)

  function setExploreLoading(loading: boolean) {
    if (exploreLoading === loading) return
    exploreLoading = loading
    invalidate()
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
      let visualMatrix: THREE.Matrix4 | undefined
      if (!reduced && !wallPlacement && displayProxy.visible && entry.slot.book.exploreComicId) {
        const arrival = arrivals.get(id)
        if (arrival) {
          if (arrival.start < 0) arrival.start = now
          const elapsed = now - arrival.start - arrival.delay
          if (elapsed < 0) {
            // 尚未轮到落位的书先微缩悬停在上方，营造瀑布依次发牌感。
            animating = true
            displayProxy.matrix.decompose(tempPos, tempQuat, tempScale)
            tempPos.y += 0.14
            tempScale.multiplyScalar(0.72)
            tempMatrix.compose(tempPos, tempQuat, tempScale)
            visualMatrix = tempMatrix
          } else if (elapsed < 320) {
            animating = true
            const t = elapsed / 320
            const ease = 1 - (1 - t) ** 3
            displayProxy.matrix.decompose(tempPos, tempQuat, tempScale)
            tempPos.y += (1 - ease) * 0.14
            tempScale.multiplyScalar(0.72 + 0.28 * ease)
            tempMatrix.compose(tempPos, tempQuat, tempScale)
            visualMatrix = tempMatrix
          } else {
            arrivals.delete(id)
          }
        } else if (exploreLoading) {
          animating = true
          const order = exploreOrder.get(id) ?? 0
          const wave = 0.5 + 0.5 * Math.sin(now * 0.0068 - order * 0.42)
          displayProxy.matrix.decompose(tempPos, tempQuat, tempScale)
          tempPos.y -= 0.008 + wave * 0.016
          tempScale.multiplyScalar(0.955 + (1 - wave) * 0.03)
          tempMatrix.compose(tempPos, tempQuat, tempScale)
          visualMatrix = tempMatrix
        }
      }
      present(displayProxy, mesh, Math.min(ready, entry.displayLevel), index, atlas.display, visualMatrix)
      // 面陈钢架书使用 display 批次（含 front + spine UV），避免远景缩略图误画成纯书脊。
      const wallBatch = wallPlacement?.style === 'face' ? atlas.display : atlas.wall
      present(wallProxy, wall, Math.min(ready, entry.wallLevel), index, wallBatch)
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

  return { targets, update, reconcile, setExploreLoading, dispose }
}
