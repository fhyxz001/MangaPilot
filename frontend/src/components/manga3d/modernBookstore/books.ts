import * as THREE from 'three'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateFrontCoverCanvas,
  generateSpineCanvas,
} from '../coverArt'
import type { Quality } from '../shelfState'
import { createPageBlockTextures } from '../shelfTextures'
import { jacketFinish, printJacketFinish } from './jacketFinish'
import { store, wallShelf, type BookSlot } from './layout'

const resolution = {
  low: { front: 192, spine: 54, anisotropy: 1 },
  standard: { front: 360, spine: 90, anisotropy: 4 },
  high: { front: 600, spine: 144, anisotropy: 8 },
}
const MAX_JACKETS = 24
const MAX_REQUESTS = 4
const IMAGE_TIMEOUT = 10000

function resizeSpine(canvas: HTMLCanvasElement, width: number) {
  if (width >= canvas.width) return canvas
  const scaled = document.createElement('canvas')
  scaled.width = width
  scaled.height = Math.round((canvas.height * width) / canvas.width)
  scaled.getContext('2d')!.drawImage(canvas, 0, 0, scaled.width, scaled.height)
  return scaled
}

// 按目录顺序从左架排到右架；每侧最多半页，放在靠后墙、视线高度的格子里。
function createWallBooks(scene: THREE.Scene, slots: BookSlot[], paper: THREE.Material, plain: THREE.Material) {
  const { start, span, pitch, base, depth } = wallShelf
  const geometry = new THREE.BoxGeometry()
  // 把朝向过道的 +Z 书脊排到末尾，五个纸面合并成一次绘制。
  const indices = Array.from(geometry.getIndex()!.array)
  geometry.setIndex([...indices.slice(0, 24), ...indices.slice(30), ...indices.slice(24, 30)])
  geometry.clearGroups()
  geometry.addGroup(0, 30, 0)
  geometry.addGroup(30, 6, 1)
  const split = Math.ceil(slots.length / 2)
  const meshes = slots.map((slot, index) => {
    const side = index < split ? -1 : 1
    const count = side < 0 ? split : slots.length - split
    const column = side < 0 ? index : index - split
    const height = slot.height * 0.79
    const thickness = slot.depth * 0.84
    const lean = count > 1 && column === count - 1 ? 0.085 : 0
    const mesh = new THREE.Mesh(geometry, [paper, plain])
    mesh.rotation.y = (-side * Math.PI) / 2
    mesh.rotateZ(-lean)
    mesh.scale.set(thickness, height, 0.31)
    mesh.position.set(
      side * (store.width / 2 - depth + 0.18 + slot.rotationY * 0.26),
      base + 2 * pitch + (height * Math.cos(lean) + thickness * Math.sin(lean)) / 2,
      start + span / 2 + side * ((column - (count - 1) / 2) * 0.079 + (Math.sin(lean) * height) / 2),
    )
    mesh.userData.slot = slot
    mesh.userData.wallBook = true
    mesh.updateMatrixWorld()
    scene.add(mesh)
    return mesh
  })
  return {
    meshes,
    dispose() {
      for (const mesh of meshes) mesh.removeFromParent()
      geometry.dispose()
    },
  }
}

/** 每个场景独占一页书衣缓存。书体直接挂在场景下，供拾取和悬停共用。 */
export function createBooks(
  scene: THREE.Scene,
  slots: BookSlot[],
  quality: Quality,
  invalidate: () => void,
  pinIds?: ReadonlySet<string>,
) {
  const detail = resolution[quality]
  const finishes = slots.map(slot => jacketFinish(slot, pinIds?.has(slot.book.id) ?? false))
  const geometry = new THREE.BoxGeometry()
  // ±Y 的两个切口使用同一种纸张，合并连续的索引区间，共用一次绘制。
  geometry.clearGroups()
  geometry.addGroup(0, 6, 0)
  geometry.addGroup(6, 6, 1)
  geometry.addGroup(12, 12, 2)
  geometry.addGroup(24, 6, 3)
  geometry.addGroup(30, 6, 4)
  const top = createPageBlockTextures(true)
  const side = createPageBlockTextures(false)
  function paper(textures: typeof top, aged = false) {
    return new THREE.MeshStandardMaterial({
      map: textures.map,
      color: aged ? 0xf5e5c9 : 0xfff9ee,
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
  const wall = createWallBooks(scene, slots, edges, plain)
  const targets = slots.map((slot, index) => {
    // BoxGeometry 的面序为 +X 小口、-X 书脊、±Y 纸边、+Z 封面、-Z 封底。
    const { aged } = finishes[index]
    const mesh = new THREE.Mesh(geometry, [aged ? agedCut : cut, plain, aged ? agedEdges : edges, plain, plain])
    mesh.userData.slot = slot
    mesh.position.fromArray(slot.position)
    mesh.scale.set(slot.width, slot.height, slot.depth)
    mesh.rotation.y = slot.rotationY
    if (slot.style === 'flat') mesh.rotateX(-Math.PI / 2)
    mesh.castShadow = quality !== 'low'
    mesh.receiveShadow = true
    scene.add(mesh)
    return mesh
  })

  function cover(canvas: HTMLCanvasElement, index: number, spine = false) {
    const finish = finishes[index]
    printJacketFinish(canvas, finish, spine)
    const map = new THREE.CanvasTexture(canvas)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = detail.anisotropy
    const material = new THREE.MeshStandardMaterial({ map, roughness: finish.wrapped ? 0.38 : 0.69 })
    return { canvas, map, material }
  }

  function makeJacket(index: number) {
    const { book } = slots[index]
    return {
      front: cover(generateFrontCoverCanvas(book, detail.front), index),
      spine: cover(resizeSpine(generateSpineCanvas(book), detail.spine), index, true),
      requested: false,
    }
  }

  type Jacket = ReturnType<typeof makeJacket>
  const cache = new Map<number, Jacket>()
  const pending = new Map<number, () => void>()
  let disposed = false

  // 先显示生成的书衣。失败或超时保留原图，不在后续重绘中反复请求。
  function request(index: number, jacket: Jacket, url: string) {
    jacket.requested = true
    const image = new Image()
    image.crossOrigin = 'anonymous'
    image.decoding = 'async'
    const timer = window.setTimeout(() => finish(false), IMAGE_TIMEOUT)
    function cancel() {
      window.clearTimeout(timer)
      image.onload = image.onerror = null
      pending.delete(index)
      image.removeAttribute('src')
    }
    function finish(loaded: boolean) {
      if (disposed || pending.get(index) !== cancel) return
      try {
        if (loaded && image.naturalWidth && image.naturalHeight) {
          drawRealImageOnFrontCover(jacket.front.canvas, image)
          // 正面被完整替换，书脊则只换缩略图窗口，不重复叠加折痕。
          printJacketFinish(jacket.front.canvas, finishes[index])
          drawRealImageOnSpine(jacket.spine.canvas, image)
          jacket.front.map.needsUpdate = jacket.spine.map.needsUpdate = true
        }
      } finally {
        cancel()
        invalidate()
      }
    }
    pending.set(index, cancel)
    image.onload = () => finish(true)
    image.onerror = () => finish(false)
    image.src = url
  }

  function release(index: number, jacket: Jacket) {
    pending.get(index)?.()
    const faces = targets[index].material
    faces[1] = faces[3] = wall.meshes[index].material[1] = plain
    for (const { map, material } of [jacket.front, jacket.spine]) {
      material.dispose()
      map.dispose()
    }
    cache.delete(index)
  }

  const frustum = new THREE.Frustum()
  const matrix = new THREE.Matrix4()
  const eye = new THREE.Vector3()
  function update(camera: THREE.PerspectiveCamera) {
    if (disposed) return
    camera.updateWorldMatrix(true, false)
    eye.setFromMatrixPosition(camera.matrixWorld)
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse))
    const visible: number[] = []
    targets.forEach((mesh, index) => {
      mesh.updateMatrixWorld()
      if ((mesh.visible && frustum.intersectsObject(mesh)) || frustum.intersectsObject(wall.meshes[index])) {
        visible.push(index)
      }
    })
    visible.sort((a, b) => eye.distanceToSquared(targets[a].position) - eye.distanceToSquared(targets[b].position))
    const wanted = new Set(visible.slice(0, MAX_JACKETS))
    let generated = false
    for (const index of wanted) {
      let jacket = cache.get(index)
      if (!jacket) {
        // 每帧最多绘制一套书衣，缓存满时只淘汰视野优先队列外的书。
        if (generated) {
          invalidate()
          break
        }
        if (cache.size >= MAX_JACKETS) {
          for (const [key, old] of cache) {
            if (!wanted.has(key)) {
              release(key, old)
              break
            }
          }
        }
        jacket = makeJacket(index)
        cache.set(index, jacket)
        const faces = targets[index].material
        faces[1] = wall.meshes[index].material[1] = jacket.spine.material
        faces[3] = jacket.front.material
        generated = true
      }
      const url = slots[index].book.coverUrl
      if (url && !jacket.requested && pending.size < MAX_REQUESTS) request(index, jacket, url)
    }
  }

  function dispose() {
    if (disposed) return
    disposed = true
    for (const [index, jacket] of cache) release(index, jacket)
    wall.dispose()
    for (const mesh of targets) scene.remove(mesh)
    targets.length = 0
    geometry.dispose()
    cut.dispose()
    edges.dispose()
    agedCut.dispose()
    agedEdges.dispose()
    plain.dispose()
    side.dispose()
    top.dispose()
  }

  return { targets, update, dispose }
}
