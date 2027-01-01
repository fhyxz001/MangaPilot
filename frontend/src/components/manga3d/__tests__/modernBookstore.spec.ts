import * as THREE from 'three'
import { expect, it, vi } from 'vitest'
import { createInteraction } from '../modernBookstore/interaction'
import { planModernBookstoreLayout, store } from '../modernBookstore/layout'
import type { ShelfBookData } from '../types'

const books = Array.from({ length: 24 }, (_, i) => ({ id: `book-${i}` }) as ShelfBookData)

it('岛台在左、精选在右，置顶不改变目录顺序，书本不超出台面', () => {
  const slots = planModernBookstoreLayout(books, store, new Set(['book-23']))
  expect(slots.map(slot => slot.book)).toEqual(books)
  expect(slots.filter(slot => slot.region === 'featured')).toHaveLength(6)
  expect(slots.at(-1)?.region).toBe('featured')
  expect(store.island.x + store.island.width / 2).toBeLessThan(0)
  expect(store.featured.x - store.featured.width / 2).toBeGreaterThan(0)
  for (const slot of slots) {
    const table = store[slot.region]
    const depth = slot.style === 'flat' ? slot.height : slot.depth
    expect(Math.abs(slot.position[0] - table.x) + slot.width / 2).toBeLessThan(table.width / 2)
    expect(Math.abs(slot.position[2] - table.z) + depth / 2).toBeLessThan(table.depth / 2)
  }
})

it.each([1440 / 900, 390 / 844])('宽高比 %f 下全景与两个近景都能看全对应书本', aspect => {
  const camera = new THREE.PerspectiveCamera(56, aspect, 0.04, 35)
  const controls = createInteraction({
    canvas: document.createElement('canvas'),
    camera,
    scene: new THREE.Scene(),
    targets: [],
    invalidate: vi.fn(),
    hover: vi.fn(),
    select: vi.fn(),
  })
  expect(controls.snapshot().region).toBe('overview')
  for (const region of ['overview', 'island', 'featured'] as const) {
    controls.go(region)
    controls.update(2)
    for (const slot of planModernBookstoreLayout(books)) {
      if (region !== 'overview' && slot.region !== region) continue
      for (const side of [-1, 1]) {
        const corner = new THREE.Vector3(...slot.position)
        corner.x += (side * slot.width) / 2
        if (slot.style === 'flat') corner.z += slot.height / 2
        else corner.y += slot.height / 2
        corner.project(camera)
        expect(Math.abs(corner.x)).toBeLessThan(1)
        expect(Math.abs(corner.y)).toBeLessThan(1)
        if (region === 'overview') expect(Math.sign(corner.x)).toBe(slot.region === 'island' ? -1 : 1)
      }
    }
  }
  controls.dispose()
})

it.each(['island', 'featured'] as const)('点 %s 台面进入布局，前方的书仍优先预览，切换可还原镜头', region => {
  const canvas = document.createElement('canvas')
  canvas.setPointerCapture = vi.fn()
  canvas.hasPointerCapture = () => false
  vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 400, 400))
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const scene = new THREE.Scene()
  const group = new THREE.Group()
  group.userData.region = region
  const surface = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial())
  group.add(surface)
  scene.add(group)
  const openDisplay = vi.fn()
  const select = vi.fn()
  const controls = createInteraction({
    canvas,
    camera,
    scene,
    targets: [],
    invalidate: vi.fn(),
    hover: vi.fn(),
    select,
    openDisplay,
  })
  const saved = { region, yaw: 0, pitch: 0, zoom: 1.3 }
  controls.restore(saved)
  controls.update(0)
  group.position.copy(camera.position)
  group.position.z -= 4
  function click() {
    scene.updateMatrixWorld()
    for (const type of ['pointerdown', 'pointerup']) {
      canvas.dispatchEvent(new MouseEvent(type, { clientX: 200, clientY: 200 }))
    }
  }
  click()
  expect(openDisplay).toHaveBeenCalledWith(region)
  expect(controls.snapshot()).toEqual(saved)
  const book = surface.clone()
  book.userData.slot = { book: books[0] }
  book.position.z = 1
  group.add(book)
  click()
  expect(select).toHaveBeenCalledWith(books[0], saved)
  expect(openDisplay).toHaveBeenCalledTimes(1)
  controls.dispose()
  surface.geometry.dispose()
  surface.material.dispose()
})
