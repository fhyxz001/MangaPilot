import * as THREE from 'three'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { bookAppearance } from '../bookAppearance'
import { drawRealImageOnFrontCover } from '../coverArt'
import type { CoverCache } from '../coverCache'
import { createBooks } from '../modernBookstore/books'
import { createEnvironment } from '../modernBookstore/environment'
import { setWallBounds } from '../modernBookstore/posters'
import { planModernBookstoreLayout } from '../modernBookstore/layout'
import { createMaterials } from '../modernBookstore/materials'
import type { ShelfBookData } from '../types'

vi.mock('../coverArt', async importOriginal => ({
  ...(await importOriginal<typeof import('../coverArt')>()),
  generateFrontCoverCanvas: () => document.createElement('canvas'),
  generateSpineCanvas: () => document.createElement('canvas'),
  drawRealImageOnFrontCover: vi.fn(),
  drawRealImageOnSpine: vi.fn(),
}))
vi.mock('../shelfTextures', () => {
  const textures = () => ({
    map: new THREE.CanvasTexture(document.createElement('canvas')),
    bumpMap: null,
    dispose: vi.fn(),
  })
  return { createPageBlockTextures: textures, createWoodShelfTextures: textures }
})

const books = ['a', 'b', 'c', 'd'].map(id => ({ id, title: id, progress: 0.1, coverUrl: `/${id}` }) as ShelfBookData)
const slots = planModernBookstoreLayout(books)
beforeEach(() => {
  const gradient = () => ({ addColorStop: vi.fn() })
  const ctx = {
    canvas: { width: 1024, height: 1024 },
    rect: vi.fn(),
    clip: vi.fn(),
    ellipse: vi.fn(),
    quadraticCurveTo: vi.fn(),
    save: vi.fn(),
    restore: vi.fn(),
    resetTransform: vi.fn(),
    clearRect: vi.fn(),
    drawImage: vi.fn(),
    fillRect: vi.fn(),
    strokeRect: vi.fn(),
    beginPath: vi.fn(),
    closePath: vi.fn(),
    fill: vi.fn(),
    arc: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    stroke: vi.fn(),
    scale: vi.fn(),
    translate: vi.fn(),
    rotate: vi.fn(),
    fillText: vi.fn(),
    createLinearGradient: gradient,
    createRadialGradient: gradient,
  }
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(ctx as unknown as CanvasRenderingContext2D)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

function setup(far = false) {
  const camera = new THREE.PerspectiveCamera(50, 1.7, 0.04, 35)
  camera.position.set(0, 2.9, far ? 18 : 3.2)
  camera.lookAt(0, 1, 0)
  const scene = new THREE.Scene()
  const request = vi.fn<CoverCache['request']>(() => vi.fn())
  const collection = createBooks(scene, slots, 'standard', vi.fn(), {
    request,
    dispose: vi.fn(),
    setQuality: vi.fn(),
    setPaused: vi.fn(),
  })
  for (let i = 0; i < slots.length; i++) collection.update(camera)
  const visual = (id: string, kind = 'display') =>
    scene.getObjectByName(`${kind}:${id}`) as THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial[]>
  return { camera, scene, collection, request, visual }
}

it('远景合并展台和侧柜，射线穿过图集命中独立代理，推近后仍命中原代理', () => {
  const { camera, scene, collection, request, visual } = setup(true)
  expect(request).not.toHaveBeenCalled()
  const batches = scene.children.filter(
    (node): node is THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial> =>
      node instanceof THREE.Mesh && node.visible && node.material instanceof THREE.MeshStandardMaterial,
  )
  expect(batches).toHaveLength(2)
  expect(batches[0].material.map).toBe(batches[1].material.map)
  const release = vi.spyOn(batches[0].material.map!, 'dispose')
  const ray = new THREE.Raycaster()
  const target = collection.targets[0]
  const wall = scene.children.find(node => node.userData.wallBook && node.userData.slot.book.id === 'a')!
  const pick = (node: THREE.Object3D, direction: THREE.Vector3) => {
    scene.updateMatrixWorld()
    ray.set(node.position.clone().addScaledVector(direction, -1), direction)
    return ray.intersectObjects(scene.children, true)[0]?.object
  }
  expect(visual('a').visible).toBe(false)
  expect(pick(target, new THREE.Vector3(0, 0, -1))).toBe(target)
  expect(pick(wall, new THREE.Vector3(-1, 0, 0))).toBe(wall)
  camera.position.copy(target.position).z += 1
  camera.lookAt(target.position)
  collection.update(camera)
  expect(visual('a').visible).toBe(true)
  expect(pick(target, new THREE.Vector3(0, 0, -1))).toBe(target)
  collection.dispose()
  expect(release).toHaveBeenCalledOnce()
})

it('目录重排后同一本书仍复用展台和侧柜实体、共享书脊；按书目 ID 更新拾取数据', () => {
  const { collection, scene, request, camera, visual } = setup()
  const { targets } = collection
  const target = targets[1]
  const wall = scene.children.find(
    node => node.userData.wallBook && node.userData.slot.book.id === 'b',
  ) as typeof target
  const display = visual('b')
  const upright = visual('b', 'wall')
  const cover = display.material[3]
  expect(cover.map).toBeTruthy()
  expect(upright.material[1]).toBe(display.material[1])
  const { w, h, d } = bookAppearance(books[1])
  expect(target.scale.toArray()).toEqual([w / 4, h / 4, d / 4])
  const changed = { ...books[1], progress: 0.5 }
  const next = planModernBookstoreLayout([books[0], books[2], changed, books[3]])
  collection.reconcile(next)
  collection.update(camera)
  expect(collection.targets).toBe(targets)
  expect(targets[2]).toBe(target)
  expect(target.userData.slot.book).toBe(changed)
  expect(wall.userData.slot.book).toBe(changed)
  expect(visual('b')).toBe(display)
  expect(visual('b', 'wall')).toBe(upright)
  expect(display.material[3]).toBe(cover)
  expect(wall.parent).toBe(scene)
  expect(request).toHaveBeenCalledTimes(books.length)
  collection.dispose()
  expect(scene.children).toHaveLength(0)
})

it('未读腰封随进度变化更新，书体和无关书衣不重建', () => {
  const { collection, camera, visual } = setup()
  const target = collection.targets[1]
  const old = visual('b').material[3]
  const other = visual('a').material[3]
  collection.reconcile(
    planModernBookstoreLayout(books.map(book => (book.id === 'b' ? { ...book, progress: 0 } : book))),
  )
  collection.update(camera)
  expect(collection.targets[1]).toBe(target)
  expect(visual('b').material[3]).not.toBe(old)
  expect(visual('a').material[3]).toBe(other)
  collection.dispose()
})

it('替换封面只释放旧贴图和旧请求，迟到的回调不会污染新书衣，缩页移除两处实体', () => {
  const { collection, scene, request, camera, visual } = setup()
  const target = visual('b')
  const old = target.material[3].map!
  const release = vi.spyOn(old, 'dispose')
  const index = request.mock.calls.findIndex(([url]) => url === '/b')
  const done = request.mock.calls[index][2]
  const cancel = request.mock.results[index].value
  collection.reconcile(planModernBookstoreLayout([books[0], { ...books[1], coverUrl: '/new' }]))
  expect(scene.children.filter(node => node.userData.slot)).toHaveLength(4)
  for (const id of ['c', 'd']) {
    expect(scene.getObjectByName(`display:${id}`)).toBeUndefined()
    expect(scene.getObjectByName(`wall:${id}`)).toBeUndefined()
  }
  expect(release).toHaveBeenCalledOnce()
  expect(cancel).toHaveBeenCalledOnce()
  collection.update(camera)
  expect(target.material[3].map).toBeTruthy()
  expect(target.material[3].map).not.toBe(old)
  done(new Image())
  expect(drawRealImageOnFrontCover).not.toHaveBeenCalled()
  expect(request.mock.calls.at(-1)?.[0]).toBe('/new')
  collection.dispose()
  expect(release).toHaveBeenCalledOnce()
})

it('切换精选只更新陈列，墙贴占满后取消海报请求，离场释放背景批次', () => {
  const scene = new THREE.Scene()
  const wall = document.createElement('canvas')
  const cancel = vi.fn()
  const request = vi.fn<CoverCache['request']>(() => cancel)
  const invalidate = vi.fn()
  const catalog = planModernBookstoreLayout(books, undefined, undefined, true)
  const room = createEnvironment(scene, 'standard', 'afternoon', wall, catalog, 'ash', {
    covers: { request, dispose: vi.fn(), setQuality: vi.fn(), setPaused: vi.fn() },
    invalidate,
  })
  const stock = scene.getObjectByName('wall-stock') as THREE.Mesh
  const piles = scene.getObjectByName('display-piles')
  const cards = scene.getObjectByName('store-decor')
  const free = vi.spyOn(stock.geometry, 'dispose')
  expect(request).not.toHaveBeenCalled()
  room.updateCatalog(catalog, new Set(['a']))
  expect(request.mock.calls.map(call => call[0])).toEqual(['/a'])
  expect(scene.getObjectByName('wall-stock')).toBe(stock)
  expect(scene.getObjectByName('display-piles')).toBe(piles)
  expect(cards?.parent).toBeNull()
  const art = scene.getObjectByName('bookstore-posters')!
  expect(art.visible).toBe(true)
  const ray = new THREE.Raycaster(new THREE.Vector3(0, 3.55, 0), new THREE.Vector3(0, 0, -1))
  scene.updateMatrixWorld()
  expect(ray.intersectObjects(scene.children, true)[0].object.userData.region).toBe('wall')
  setWallBounds(wall, [{ x: 1024, y: 580, canvas: wall, scale: 14, place: 'wall' }])
  room.refreshWall()
  expect(art.visible).toBe(false)
  expect(cancel).toHaveBeenCalledOnce()
  request.mock.calls[0][2](new Image())
  expect(invalidate).not.toHaveBeenCalled()
  room.updateCatalog([])
  expect(scene.getObjectByName('wall-stock')).toBeUndefined()
  room.dispose()
  expect(scene.children).toHaveLength(0)
  expect(free).toHaveBeenCalledOnce()
})

it('更新目录只原位重绘受影响的展台阴影，不替换建筑贴图', () => {
  const palette = createMaterials('low', 'alabaster', slots)
  const { island, featured, floor } = palette.materials
  const table = island.map!
  const versions = [table.version, featured.map!.version, floor.map!.version]
  palette.updateCatalog(slots.map(slot => ({ ...slot, book: { ...slot.book, title: '更名' } })))
  expect([table.version, featured.map!.version, floor.map!.version]).toEqual(versions)
  palette.updateCatalog(slots.slice(0, 1))
  expect(island.map).toBe(table)
  expect(table.version).toBeGreaterThan(versions[0])
  expect([featured.map!.version, floor.map!.version]).toEqual(versions.slice(1))
  palette.dispose()
})
