import * as THREE from 'three'
import { paperColors } from '../bookAppearance'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateFrontCoverCanvas,
  generateSpineCanvas,
} from '../coverArt'
import type { CoverCache } from '../coverCache'
import type { Quality } from '../shelfState'
import { createPageBlockTextures } from '../shelfTextures'
import { createBookAtlas } from './bookAtlas'
import { jacketFinish, printJacketFinish } from './jacketFinish'
import { store, wallShelf, type BookSlot } from './layout'

const resolution = {
  low: { front: 192, spine: 54, anisotropy: 1, budgetMiB: 10 },
  standard: { front: 360, spine: 90, anisotropy: 4, budgetMiB: 32 },
  high: { front: 600, spine: 144, anisotropy: 8, budgetMiB: 84 },
}

type Finish = ReturnType<typeof jacketFinish>
type BookMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial[]>
type ProxyMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshBasicMaterial>

// 远景图集、缩略图简模、完整书衣、特写。回退阈值略低，避免临界处反复切换。
function lod(ratio: number, previous: number) {
  if (ratio >= (previous >= 3 ? 0.31 : 0.36)) return 3
  if (ratio >= (previous >= 2 ? 0.14 : 0.17)) return 2
  if (ratio >= (previous >= 1 ? 0.055 : 0.07)) return 1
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

// 按目录顺序从左架排到右架。更新时从绝对姿态开始，防止多次重排累加旋转。
function placeWall(mesh: ProxyMesh, slot: BookSlot, index: number, total: number) {
  const { start, span, pitch, base, depth } = wallShelf
  const split = Math.ceil(total / 2)
  const side = index < split ? -1 : 1
  const count = side < 0 ? split : total - split
  const column = side < 0 ? index : index - split
  const height = slot.height * 0.79
  const thickness = slot.depth * 0.84
  const lean = count > 1 && column === count - 1 ? 0.085 : 0
  mesh.rotation.set(0, (-side * Math.PI) / 2, -lean)
  mesh.scale.set(thickness, height, slot.width * 0.79)
  mesh.position.set(
    side * (store.width / 2 - depth + 0.18 + slot.rotationY * 0.26),
    base + 2 * pitch + (height * Math.cos(lean) + thickness * Math.sin(lean)) / 2,
    start + span / 2 + side * ((column - (count - 1) / 2) * 0.079 + (Math.sin(lean) * height) / 2),
  )
  mesh.userData.slot = slot
  mesh.updateMatrixWorld()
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

/** 每个书目一套书衣、两个可独立拾取的实体。目录重排不会更换交互层持有的 targets 数组。 */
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
  const wall = wallGeometry()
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
  const plain = new THREE.MeshStandardMaterial({ color: 0xf4efe4, roughness: 0.65 })
  // 材质不参与绘制，射线仍命中完整盒体。动画、拿放和推镜只读写代理。
  const pickMaterial = new THREE.MeshBasicMaterial({ visible: false })
  const targets: ProxyMesh[] = []
  let atlas: ReturnType<typeof createBookAtlas>
  let disposed = false

  function cover(canvas: HTMLCanvasElement, finish: Finish, spine = false) {
    printJacketFinish(canvas, finish, spine)
    const map = new THREE.CanvasTexture(canvas)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = detail.anisotropy
    const material = new THREE.MeshStandardMaterial({ map, roughness: finish.roughness })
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
    mesh: BookMesh
    wall: BookMesh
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
    for (const { map, material } of [jacket.front, jacket.spine]) {
      material.dispose()
      map.dispose()
      map.image.width = map.image.height = 0
    }
  }

  function remove(entry: Entry) {
    releaseJacket(entry)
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
    const ids = new Set(next.map(slot => slot.book.id))
    for (const [id, entry] of entries) if (!ids.has(id)) remove(entry)
    targets.length = 0
    next.forEach((slot, index) => {
      const id = slot.book.id
      const finish = jacketFinish(slot, pins?.has(id) ?? false)
      const key = artworkKey(slot, finish)
      let entry = entries.get(id)
      if (!entry) {
        const edge = finish.aged ? agedEdges : edges
        // +X 小口、-X 书脊、±Y 纸边、+Z 封面、-Z 封底。
        const mesh = new THREE.Mesh(geometry, [finish.aged ? agedCut : cut, plain, edge, plain, plain])
        const upright = new THREE.Mesh(wall, [edge, plain])
        mesh.name = `display:${id}`
        upright.name = `wall:${id}`
        const displayProxy = new THREE.Mesh(geometry, pickMaterial)
        const wallProxy = new THREE.Mesh(wall, pickMaterial)
        wallProxy.userData.wallBook = true
        mesh.raycast = upright.raycast = () => {}
        mesh.matrixAutoUpdate = upright.matrixAutoUpdate = false
        mesh.castShadow = quality !== 'low'
        mesh.receiveShadow = true
        scene.add(mesh, upright, displayProxy, wallProxy)
        entry = {
          mesh,
          wall: upright,
          slot,
          finish,
          key,
          index,
          displayProxy,
          wallProxy,
          displayLevel: 0,
          wallLevel: 0,
        }
        entries.set(id, entry)
      } else {
        if (entry.key !== key) releaseJacket(entry)
        Object.assign(entry, { slot, finish, key, index })
      }
      const { displayProxy: mesh, jacket } = entry
      if (jacket) atlas.paint(index, jacket.front.canvas, jacket.spine.canvas)
      mesh.userData.slot = slot
      mesh.position.fromArray(slot.position)
      mesh.scale.set(slot.width, slot.height, slot.depth)
      mesh.rotation.set(0, slot.rotationY, 0)
      if (slot.style === 'flat') mesh.rotateX(-Math.PI / 2)
      mesh.updateMatrixWorld()
      targets.push(mesh)
      placeWall(entry.wallProxy, slot, index, next.length)
    })
    invalidate()
  }
  reconcile(slots, pinIds)

  function makeJacket(entry: Entry, level: number) {
    const {
      slot: { book },
      finish,
    } = entry
    const width = level === 1 ? 96 : level === 2 ? Math.round(detail.front * 0.7) : detail.front
    const spineWidth = level === 1 ? 20 : level === 2 ? Math.round(detail.spine * 0.7) : detail.spine
    const front = cover(generateFrontCoverCanvas(book, width), finish)
    const spine = cover(resizeSpine(generateSpineCanvas(book), spineWidth), finish, true)
    atlas.paint(entry.index, front.canvas, spine.canvas)
    entry.mesh.material[1] = entry.wall.material[1] = spine.material
    entry.mesh.material[3] = front.material
    entry.jacket = { front, spine, level, settled: false }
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
  // 在 NDC 中量取投影盒的最长边，包括平放展品的透视缩短；不跟随运动降采样波动。
  function projection(proxy: ProxyMesh) {
    if (!frustum.intersectsObject(proxy)) return 0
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
  function present(proxy: ProxyMesh, visual: BookMesh, level: number, index: number, batch: typeof atlas.wall) {
    visual.visible = proxy.visible && level >= 2
    if (visual.visible) {
      visual.matrix.copy(proxy.matrix)
      visual.matrixWorldNeedsUpdate = true
    }
    batch.set(index, proxy, proxy.visible && !visual.visible)
  }
  function update(camera: THREE.PerspectiveCamera) {
    if (disposed) return
    camera.updateWorldMatrix(true, false)
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse))
    const visible: { entry: Entry; score: number; level: number }[] = []
    let resident = 0
    for (const entry of entries.values()) {
      if (entry.jacket) resident++
      const { displayProxy, wallProxy } = entry
      displayProxy.updateMatrixWorld()
      const display = projection(displayProxy)
      const wall = projection(wallProxy)
      entry.displayLevel = lod(display, entry.displayLevel)
      entry.wallLevel = lod(wall, entry.wallLevel)
      const level = Math.max(entry.displayLevel, entry.wallLevel)
      if (!level) continue
      position.copy(display >= wall ? displayProxy.position : wallProxy.position).applyMatrix4(matrix)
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
        // 每帧最多生成一套，避免一帧绘制整页。其余任务下一帧按最新视野重排。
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
    for (const entry of entries.values()) {
      const { displayProxy, wallProxy, mesh, wall, index } = entry
      const ready = entry.jacket?.level ?? 0
      present(displayProxy, mesh, Math.min(ready, entry.displayLevel), index, atlas.display)
      present(wallProxy, wall, Math.min(ready, entry.wallLevel), index, atlas.wall)
    }
    atlas.display.flush()
    atlas.wall.flush()
  }

  function dispose() {
    if (disposed) return
    disposed = true
    for (const entry of entries.values()) remove(entry)
    targets.length = 0
    atlas.dispose()
    pickMaterial.dispose()
    wall.dispose()
    geometry.dispose()
    cut.dispose()
    edges.dispose()
    agedCut.dispose()
    agedEdges.dispose()
    plain.dispose()
    side.dispose()
    top.dispose()
  }

  return { targets, update, reconcile, dispose }
}
