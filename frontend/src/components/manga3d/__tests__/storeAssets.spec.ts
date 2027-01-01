import * as THREE from 'three'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { bookAppearance } from '../bookAppearance'
import { drawRealImageOnFrontCover } from '../coverArt'
import type { CoverCache } from '../coverCache'
import { createBooks } from '../modernBookstore/books'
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
    save: vi.fn(),
    restore: vi.fn(),
    resetTransform: vi.fn(),
    clearRect: vi.fn(),
    drawImage: vi.fn(),
    fillRect: vi.fn(),
    strokeRect: vi.fn(),
    beginPath: vi.fn(),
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

function setup() {
  const camera = new THREE.PerspectiveCamera(60, 1, 0.04, 35)
  camera.position.set(0, 2, 10)
  const scene = new THREE.Scene()
  const request = vi.fn<CoverCache['request']>(() => vi.fn())
  const collection = createBooks(scene, slots, 'standard', vi.fn(), {
    request,
    dispose: vi.fn(),
    setQuality: vi.fn(),
    setPaused: vi.fn(),
  })
  for (let i = 0; i < slots.length; i++) collection.update(camera)
  return { camera, scene, collection, request }
}

it('目录重排后同一本书仍复用展台和侧柜实体、共享书脊；按书目 ID 更新拾取数据', () => {
  const { collection, scene, request, camera } = setup()
  const { targets } = collection
  const target = targets[1]
  const wall = scene.children.find(
    node => node.userData.wallBook && node.userData.slot.book.id === 'b',
  ) as typeof target
  const cover = target.material[3]
  expect(cover.map).toBeTruthy()
  expect(wall.material[1]).toBe(target.material[1])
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
  expect(target.material[3]).toBe(cover)
  expect(wall.parent).toBe(scene)
  expect(request).toHaveBeenCalledTimes(books.length)
  collection.dispose()
  expect(scene.children).toHaveLength(0)
})

it('未读腰封随进度变化更新，书体和无关书衣不重建', () => {
  const { collection, camera } = setup()
  const target = collection.targets[1]
  const old = target.material[3]
  const other = collection.targets[0].material[3]
  collection.reconcile(
    planModernBookstoreLayout(books.map(book => (book.id === 'b' ? { ...book, progress: 0 } : book))),
  )
  collection.update(camera)
  expect(collection.targets[1]).toBe(target)
  expect(target.material[3]).not.toBe(old)
  expect(collection.targets[0].material[3]).toBe(other)
  collection.dispose()
})

it('替换封面只释放旧贴图和旧请求，迟到的回调不会污染新书衣，缩页移除两处实体', () => {
  const { collection, scene, request, camera } = setup()
  const target = collection.targets[1]
  const old = target.material[3].map!
  const release = vi.spyOn(old, 'dispose')
  const index = request.mock.calls.findIndex(([url]) => url === '/b')
  const done = request.mock.calls[index][2]
  const cancel = request.mock.results[index].value
  collection.reconcile(planModernBookstoreLayout([books[0], { ...books[1], coverUrl: '/new' }]))
  expect(scene.children).toHaveLength(4)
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
