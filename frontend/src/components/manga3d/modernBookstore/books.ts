import * as THREE from 'three'
import {
  drawRealImageOnFrontCover,
  drawRealImageOnSpine,
  generateFrontCoverCanvas,
  generateSpineCanvas,
} from '../coverArt'
import type { Quality } from '../shelfState'
import { createPageBlockTextures } from '../shelfTextures'
import type { BookSlot } from './layout'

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

/** 每个场景独占一页书衣缓存。书体直接挂在场景下，供拾取和悬停共用。 */
export function createBooks(scene: THREE.Scene, slots: BookSlot[], quality: Quality, invalidate: () => void) {
  const detail = resolution[quality]
  const geometry = new THREE.BoxGeometry()
  const top = createPageBlockTextures(true)
  const side = createPageBlockTextures(false)
  function paper(textures: typeof top) {
    return new THREE.MeshStandardMaterial({
      map: textures.map,
      bumpMap: quality === 'low' ? null : textures.bumpMap,
      bumpScale: 0.0004,
      roughness: 0.94,
    })
  }
  const cut = paper(side)
  const edges = paper(top)
  const plain = new THREE.MeshStandardMaterial({ color: 0xf4efe4, roughness: 0.65 })
  const targets = slots.map(slot => {
    // BoxGeometry 的面序为 +X 小口、-X 书脊、±Y 纸边、+Z 封面、-Z 封底。
    const mesh = new THREE.Mesh(geometry, [cut, plain, edges, edges, plain, plain])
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

  function cover(canvas: HTMLCanvasElement) {
    const map = new THREE.CanvasTexture(canvas)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = detail.anisotropy
    const material = new THREE.MeshStandardMaterial({ map, roughness: 0.58 })
    return { canvas, map, material }
  }

  function makeJacket({ book }: BookSlot) {
    return {
      front: cover(generateFrontCoverCanvas(book, detail.front)),
      spine: cover(resizeSpine(generateSpineCanvas(book), detail.spine)),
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
    faces[1] = faces[4] = plain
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
      if (mesh.visible && frustum.intersectsObject(mesh)) visible.push(index)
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
        jacket = makeJacket(slots[index])
        cache.set(index, jacket)
        const faces = targets[index].material
        faces[1] = jacket.spine.material
        faces[4] = jacket.front.material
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
    for (const mesh of targets) scene.remove(mesh)
    targets.length = 0
    geometry.dispose()
    cut.dispose()
    edges.dispose()
    plain.dispose()
    side.dispose()
    top.dispose()
  }

  return { targets, update, dispose }
}
