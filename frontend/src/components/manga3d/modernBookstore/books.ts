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
import { jacketFinish, printJacketFinish } from './jacketFinish'
import { store, wallShelf, type BookSlot } from './layout'

const resolution = {
  low: { front: 192, spine: 54, anisotropy: 1, budgetMiB: 10 },
  standard: { front: 360, spine: 90, anisotropy: 4, budgetMiB: 32 },
  high: { front: 600, spine: 144, anisotropy: 8, budgetMiB: 84 },
}

type Finish = ReturnType<typeof jacketFinish>
type BookMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial[]>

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
function placeWall(mesh: BookMesh, slot: BookSlot, index: number, total: number) {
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
  const targets: BookMesh[] = []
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
    mesh: BookMesh
    wall: BookMesh
    jacket?: {
      front: ReturnType<typeof cover>
      spine: ReturnType<typeof cover>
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
    }
  }

  function remove(entry: Entry) {
    releaseJacket(entry)
    entry.mesh.removeFromParent()
    entry.wall.removeFromParent()
    entries.delete(entry.slot.book.id)
  }

  function reconcile(next: BookSlot[], pins?: ReadonlySet<string>) {
    if (disposed) return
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
        upright.userData.wallBook = true
        mesh.castShadow = quality !== 'low'
        mesh.receiveShadow = true
        scene.add(mesh, upright)
        entry = { mesh, wall: upright, slot, finish, key }
        entries.set(id, entry)
      } else {
        if (entry.key !== key) releaseJacket(entry)
        Object.assign(entry, { slot, finish, key })
      }
      const { mesh } = entry
      mesh.userData.slot = slot
      mesh.position.fromArray(slot.position)
      mesh.scale.set(slot.width, slot.height, slot.depth)
      mesh.rotation.set(0, slot.rotationY, 0)
      if (slot.style === 'flat') mesh.rotateX(-Math.PI / 2)
      mesh.updateMatrixWorld()
      targets.push(mesh)
      placeWall(entry.wall, slot, index, next.length)
    })
    invalidate()
  }
  reconcile(slots, pinIds)

  function makeJacket(entry: Entry) {
    const {
      slot: { book },
      finish,
    } = entry
    const front = cover(generateFrontCoverCanvas(book, detail.front), finish)
    const spine = cover(resizeSpine(generateSpineCanvas(book), detail.spine), finish, true)
    entry.mesh.material[1] = entry.wall.material[1] = spine.material
    entry.mesh.material[3] = front.material
    entry.jacket = { front, spine, settled: false }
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
      jacket.front.map.needsUpdate = jacket.spine.map.needsUpdate = true
      invalidate()
    })
  }

  // 同一画质的两面纹理尺寸固定，RGBA8 + 完整 mip 链；一页能放下时保留全部已生成书衣。
  const pixels =
    detail.front * Math.round((detail.front * 860) / 600) + detail.spine * Math.round((detail.spine * 1024) / 144)
  const capacity = Math.max(1, Math.floor((detail.budgetMiB * 1024 * 1024) / ((pixels * 4 * 4) / 3)))
  const frustum = new THREE.Frustum()
  const matrix = new THREE.Matrix4()
  const position = new THREE.Vector3()
  function update(camera: THREE.PerspectiveCamera) {
    if (disposed) return
    camera.updateWorldMatrix(true, false)
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse))
    const visible: { entry: Entry; score: number }[] = []
    let resident = 0
    for (const entry of entries.values()) {
      if (entry.jacket) resident++
      const { mesh, wall } = entry
      mesh.updateMatrixWorld()
      // 预览中的展品暂时不可见，仍保留原书位的书衣请求，放回不重新下载。
      const target = frustum.intersectsObject(mesh) ? mesh : frustum.intersectsObject(wall) ? wall : null
      if (!target) continue
      position.copy(target.position).applyMatrix4(matrix)
      visible.push({ entry, score: position.x ** 2 + position.y ** 2 })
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
    for (const [priority, { entry }] of visible.entries()) {
      if (priority >= capacity) break
      if (!entry.jacket) {
        // 每帧最多生成一套，避免一帧绘制整页。其余任务下一帧按最新视野重排。
        if (generated) {
          invalidate()
          break
        }
        if (resident >= capacity) {
          for (const old of entries.values()) {
            if (old.jacket && !wanted.has(old)) {
              releaseJacket(old)
              break
            }
          }
        }
        makeJacket(entry)
        generated = true
      }
      request(entry, priority)
    }
  }

  function dispose() {
    if (disposed) return
    disposed = true
    for (const entry of entries.values()) remove(entry)
    targets.length = 0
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
