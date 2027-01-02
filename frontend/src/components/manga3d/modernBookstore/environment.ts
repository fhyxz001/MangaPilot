import * as THREE from 'three'
import type { CoverCache } from '../coverCache'
import { addStoreDecor } from './decor'
import { addPiles } from './piles'
import { addPosters } from './posters'
import { addWallStock } from './stock'
import type { Quality, StoreFinish } from '../shelfState'
import { stageLighting } from '../stageLighting'
import type { StageMood } from '../types'
import { store, type BookSlot } from './layout'
import { createMaterials, type StoreMaterials } from './materials'
import { addShelves, boxBatch } from './shelves'
import { wallSize } from './wallStickers'

function addRoom(
  root: THREE.Group,
  m: StoreMaterials,
  cube: THREE.BoxGeometry,
  shadows: boolean,
  ceiling?: THREE.MeshBasicMaterial,
) {
  const { width: w, depth: d, height: h } = store
  // 竖屏全景的下缘会看到入口前方，地板向入口外延伸，后墙位置不变。
  const front = d / 2 + 3
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, front - store.backZ), m.floor)
  floor.position.z = (front + store.backZ) / 2
  floor.userData.region = 'overview'
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = shadows
  root.add(floor)

  // 入口敞开；外壳与吊顶不参与投影，避免来自室外的主方向光被整片截断。
  const { box, build } = boxBatch(root, cube, false)
  const z = store.backZ
  const back = new THREE.Mesh(cube, m.wall)
  back.scale.set(w, h, 0.12)
  back.position.set(0, h / 2, z - 0.06)
  back.userData.region = 'wall'
  root.add(back)
  if (ceiling) {
    const panel = new THREE.Mesh(new THREE.PlaneGeometry(w, d), ceiling)
    panel.rotation.x = Math.PI / 2
    panel.position.y = h
    panel.raycast = () => {}
    root.add(panel)
  } else box(m.wall, w, 0.12, d, 0, h + 0.06, 0)
  box(m.oak, w, 0.092, 0.018, 0, 0.046, z + 0.009)
  for (const side of [-1, 1]) {
    box(m.wall, 0.12, h, d, side * (w / 2 + 0.06), h / 2, 0)
    box(m.oak, 0.018, 0.092, d, side * (w / 2 - 0.009), 0.046, 0)
  }
  build()
  return z
}

function addFixtures(root: THREE.Group, m: StoreMaterials, cube: THREE.BoxGeometry, quality: Quality) {
  const h = store.height
  const { box, build } = boxBatch(root, cube, false)
  const fixtures = new THREE.Group()
  root.add(fixtures)
  const cylinder = new THREE.CylinderGeometry(1, 1, 1, quality === 'high' ? 32 : 16)
  const transforms: THREE.Matrix4[] = []
  const lenses: THREE.Matrix4[] = []
  const up = new THREE.Vector3(0, 1, 0)
  function fixture(position: THREE.Vector3, axis: THREE.Vector3, radius: number, length: number) {
    const rotation = new THREE.Quaternion().setFromUnitVectors(up, axis)
    transforms.push(new THREE.Matrix4().compose(position, rotation, new THREE.Vector3(radius, length, radius)))
    const lens = position.clone().addScaledVector(axis, length / 2 + 0.002)
    lenses.push(new THREE.Matrix4().compose(lens, rotation, new THREE.Vector3(radius * 0.8, 0.005, radius * 0.8)))
  }
  for (const table of [store.island, store.featured]) {
    const z = table.z + 0.85
    box(m.metal, table.width, 0.032, 0.045, table.x, h - 0.016, z)
    const axis = new THREE.Vector3(0, -1, -0.28).normalize()
    for (const offset of [-1, 0, 1]) {
      const x = table.x + offset
      box(m.metal, 0.033, 0.115, 0.033, x, h - 0.087, z)
      fixture(new THREE.Vector3(x, h - 0.18, z), axis, 0.071, 0.18)
    }
  }
  for (const x of [-2.2, 2.2]) {
    for (const z of [-1.9, 1.4, 3.7]) {
      fixture(new THREE.Vector3(x, h - 0.007, z), new THREE.Vector3(0, -1, 0), 0.097, 0.016)
    }
  }
  build()
  for (const matrices of [transforms, lenses]) {
    const mesh = new THREE.InstancedMesh(cylinder, matrices === lenses ? m.strip : m.metal, matrices.length)
    matrices.forEach((matrix, index) => mesh.setMatrixAt(index, matrix))
    fixtures.add(mesh)
  }
}

/** 装饰使用同一封面缓存和按需调度器，不持有运行时。 */
interface Merchandising {
  covers: CoverCache
  invalidate: () => void
  pinIds?: ReadonlySet<string>
}

// 书墙密度、展台轮廓、印刷文案和主海报的失效条件不同。切换精选不重建建筑或背景书墙。
function displays(root: THREE.Group, quality: Quality, wall: HTMLCanvasElement, options: Merchandising) {
  let count = -1
  let pileKey = '',
    cardKey = '',
    posterKey = ''
  let stock: (() => void) | undefined
  let piles: (() => void) | undefined
  let cards: (() => void) | undefined
  let posters: ReturnType<typeof addPosters> | undefined
  function update(slots: BookSlot[], pins: ReadonlySet<string> = new Set()) {
    if (slots.length !== count) {
      stock?.()
      stock = addWallStock(root, slots, quality)
      count = slots.length
    }
    const geometry = JSON.stringify(slots.map(({ book, ...slot }) => [slot, book.bgPrimary]))
    if (geometry !== pileKey) {
      piles?.()
      piles = addPiles(root, slots, quality)
      pileKey = geometry
    }
    const text = JSON.stringify(
      slots.map(({ book, region }) => [
        book.source,
        book.id,
        region,
        book.title,
        book.author,
        book.volumeLabel,
        (book.progress ?? 0) > 0 && (book.progress ?? 0) < 1,
        pins.has(book.id),
      ]),
    )
    if (text !== cardKey) {
      cards?.()
      cards = addStoreDecor(root, slots, pins, quality)
      cardKey = text
    }
    const art = JSON.stringify(
      slots
        .filter(({ book }) => pins.has(book.id))
        .map(({ book }) => [book.source, book.id, book.title, book.coverUrl]),
    )
    if (art !== posterKey) {
      posters?.dispose()
      posters = addPosters(root, slots, pins, quality, wall, options.covers, options.invalidate)
      posterKey = art
    }
  }
  return {
    update,
    refreshWall: () => posters?.refreshWall(),
    dispose() {
      posters?.dispose()
      cards?.()
      piles?.()
      stock?.()
    },
  }
}

/** 创建展厅，统一管理室内几何体、材质和灯光。 */
export function createEnvironment(
  scene: THREE.Scene,
  quality: Quality,
  mood: StageMood,
  wall: HTMLCanvasElement,
  slots: BookSlot[],
  finish?: StoreFinish,
  options?: Merchandising,
) {
  const root = new THREE.Group()
  root.name = 'modern-bookstore'
  const palette = createMaterials(quality, mood, slots, finish, !!options)
  const profile = stageLighting(mood)
  const cube = new THREE.BoxGeometry()
  const shadows = quality !== 'low'
  const wallZ = addRoom(root, palette.materials, cube, shadows, palette.ceiling)
  const map = new THREE.CanvasTexture(wall)
  map.colorSpace = THREE.SRGBColorSpace
  const paper = new THREE.MeshBasicMaterial({ map, color: profile.poster })
  const stickers = new THREE.Mesh(new THREE.PlaneGeometry(wallSize.width, wallSize.height), paper)
  stickers.position.set(0, store.height - wallSize.height / 2, wallZ + 0.005)
  stickers.userData.region = 'wall'
  root.add(stickers)
  addFixtures(root, palette.materials, cube, quality)
  addShelves(root, palette.materials, quality, cube)

  // 两组轨道灯共用大面积补光和一个投影源。
  const fill = new THREE.HemisphereLight(profile.sky, profile.ground, profile.storeFill)
  const key = new THREE.DirectionalLight(profile.sun, profile.storeKey)
  key.position.set(-3, mood === 'afternoon' ? 7 : 10, 8)
  key.target.position.set(0, 1.2, -1)
  if (shadows) {
    key.castShadow = true
    const high = quality === 'high'
    key.shadow.mapSize.setScalar(high ? 2048 : 1024)
    Object.assign(key.shadow.camera, { left: -10, right: 10, top: 8, bottom: -8, near: 0.5, far: 28 })
    key.shadow.camera.updateProjectionMatrix()
    key.shadow.normalBias = 0.015
    key.shadow.bias = -0.0002
    key.shadow.radius = high ? 3 : 1
    key.shadow.intensity = profile.storeShadow
  }
  root.add(fill, key, key.target)
  scene.add(root)
  const display = options && displays(root, quality, wall, options)
  try {
    display?.update(slots, options?.pinIds)
  } catch (error) {
    dispose()
    throw error
  }

  function dispose() {
    root.removeFromParent()
    display?.dispose()
    map.dispose()
    paper.dispose()
    const geometries = new Set<THREE.BufferGeometry>()
    root.traverse(node => {
      if (node instanceof THREE.Mesh) geometries.add(node.geometry)
      if (node instanceof THREE.InstancedMesh) node.dispose()
    })
    geometries.forEach(geometry => geometry.dispose())
    key.dispose()
    palette.dispose()
    root.clear()
  }
  return {
    dispose,
    updateCatalog(next: BookSlot[], pins?: ReadonlySet<string>) {
      palette.updateCatalog(next)
      display?.update(next, pins)
    },
    refreshWall: () => {
      map.needsUpdate = true
      display?.refreshWall()
    },
  }
}
