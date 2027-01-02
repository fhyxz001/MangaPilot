import * as THREE from 'three'
import { expect, it, vi } from 'vitest'
import { createInteraction } from '../modernBookstore/interaction'
import { partitionStoreBooks, planModernBookstoreLayout, store, wallShelf, type CompanionSpine } from '../modernBookstore/layout'
import { smartApproachTarget, stepWalk, walkRoute, walkTarget } from '../modernBookstore/walking'
import type { ShelfBookData } from '../types'

const books = Array.from({ length: 24 }, (_, i) => ({ id: `book-${i}`, title: `Book ${i}` }) as ShelfBookData)
const exploreBooks = Array.from(
  { length: 12 },
  (_, i) => ({ id: `explore-${i}`, exploreComicId: `comic-${i}`, title: `Explore ${i}` }) as ShelfBookData,
)

function makeCanvas(width = 400, height = 400) {
  const canvas = document.createElement('canvas')
  canvas.setPointerCapture = vi.fn()
  canvas.releasePointerCapture = vi.fn()
  canvas.hasPointerCapture = () => false
  Object.defineProperty(canvas, 'clientWidth', { value: width, configurable: true })
  Object.defineProperty(canvas, 'clientHeight', { value: height, configurable: true })
  vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, width, height))
  return canvas
}

function dispatchPointer(
  canvas: HTMLCanvasElement,
  type: 'pointerdown' | 'pointermove' | 'pointerup',
  x: number,
  y: number,
  pointerType: 'mouse' | 'pen' | 'touch' = 'mouse',
  pointerId = 1,
) {
  const evt = new MouseEvent(type, { clientX: x, clientY: y, button: 0, bubbles: true, cancelable: true })
  Object.defineProperty(evt, 'pointerType', { value: pointerType })
  Object.defineProperty(evt, 'pointerId', { value: pointerId })
  canvas.dispatchEvent(evt)
}

function clickAt(canvas: HTMLCanvasElement, x = 200, y = 200, pointerType: 'mouse' | 'pen' | 'touch' = 'mouse') {
  dispatchPointer(canvas, 'pointerdown', x, y, pointerType)
  dispatchPointer(canvas, 'pointerup', x, y, pointerType)
}

it('岛台在左、精选在右，置顶不改变目录顺序，书本不超出台面（含显式 featuredBooks 与 01 exploreBooks）', () => {
  const legacySlots = planModernBookstoreLayout(books, store, new Set(['book-23']))
  expect(legacySlots.map(slot => slot.book)).toEqual(books)
  expect(legacySlots.filter(slot => slot.region === 'featured')).toHaveLength(6)
  expect(legacySlots.at(-1)?.region).toBe('featured')
  expect(store.island.x + store.island.width / 2).toBeLessThan(0)
  expect(store.featured.x - store.featured.width / 2).toBeGreaterThan(0)
  for (const slot of legacySlots) {
    const table = store[slot.region]
    const depth = slot.style === 'flat' ? slot.height : slot.depth
    expect(Math.abs(slot.position[0] - table.x) + slot.width / 2).toBeLessThan(table.width / 2)
    expect(Math.abs(slot.position[2] - table.z) + depth / 2).toBeLessThan(table.depth / 2)
  }

  const featuredExplicit = books.slice(2, 6)
  const explicitSlots = planModernBookstoreLayout(books, store, undefined, exploreBooks, featuredExplicit)
  const partitioned = partitionStoreBooks(explicitSlots, store)
  expect(partitioned.featured.map(s => s.book.id)).toEqual(featuredExplicit.map(b => b.id))
  expect(partitioned.island).toHaveLength(exploreBooks.length)
  for (const slot of partitioned.island) {
    expect(Math.abs(slot.position[0] - store.island.x) + slot.width / 2).toBeLessThan(store.island.width / 2 + 0.05)
    expect(Math.abs(slot.position[2] - store.island.z) + slot.depth / 2).toBeLessThan(store.island.depth / 2 + 0.05)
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

it.each(['island', 'featured', 'wall', 'standee', 'leftShelf', 'rightShelf'] as const)(
  '统一点击规则：首次点 %s 靠近，再次点空白保持镜头且不自动跳转，前方书本优先预览',
  region => {
    const canvas = makeCanvas()
    const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
    const scene = new THREE.Scene()
    const group = new THREE.Group()
    group.userData.region = region
    const surface = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.5), new THREE.MeshBasicMaterial())
    group.add(surface)
    scene.add(group)

    const openDisplay = vi.fn()
    const openWall = vi.fn()
    const openStandee = vi.fn()
    const select = vi.fn()
    const regionChange = vi.fn()
    const controls = createInteraction({
      canvas,
      camera,
      scene,
      targets: [],
      invalidate: vi.fn(),
      still: true,
      hover: vi.fn(),
      select,
      openDisplay,
      openWall,
      openStandee,
      regionChange,
    })

    function placeInFront(obj: THREE.Object3D, dist = 3) {
      const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion)
      obj.position.copy(camera.position).addScaledVector(dir, dist)
      obj.quaternion.copy(camera.quaternion)
      scene.updateMatrixWorld(true)
    }

    controls.update(0)
    placeInFront(group)
    clickAt(canvas)
    expect(controls.snapshot().region).toBe(region)
    expect(regionChange).toHaveBeenCalledWith(region)
    expect(openDisplay).not.toHaveBeenCalled()
    expect(openWall).not.toHaveBeenCalled()
    expect(openStandee).not.toHaveBeenCalled()

    const saved = { region, yaw: 0, pitch: 0, zoom: 1.3 }
    controls.restore(saved)
    controls.update(0)
    placeInFront(group)
    clickAt(canvas)
    expect(controls.snapshot()).toEqual(saved)
    expect(openDisplay).not.toHaveBeenCalled()
    expect(openWall).not.toHaveBeenCalled()
    expect(openStandee).not.toHaveBeenCalled()

    const book = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 0.2), new THREE.MeshBasicMaterial())
    book.userData.slot = { book: books[0] }
    group.add(book)
    book.position.set(0, 0, 0.8)
    scene.updateMatrixWorld(true)
    clickAt(canvas)
    expect(select).toHaveBeenCalledWith(books[0], saved)

    controls.dispose()
    surface.geometry.dispose()
    surface.material.dispose()
    book.geometry.dispose()
    book.material.dispose()
  },
)

it('点击分类标牌触发 onCategory 并聚焦对应左架分区，点击 02 铭牌触发 onToggleFeatured 且不移动镜头', () => {
  const canvas = makeCanvas()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const scene = new THREE.Scene()
  const bayHeader = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.2), new THREE.MeshBasicMaterial())
  bayHeader.userData.bayIndex = 2
  const featuredToggle = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.2), new THREE.MeshBasicMaterial())
  featuredToggle.userData.featuredToggle = true
  scene.add(bayHeader, featuredToggle)

  const onCategory = vi.fn()
  const onToggleFeatured = vi.fn()
  const controls = createInteraction({
    canvas,
    camera,
    scene,
    targets: [],
    invalidate: vi.fn(),
    still: true,
    hover: vi.fn(),
    select: vi.fn(),
    onCategory,
    onToggleFeatured,
  })
  controls.update(0)
  const overviewSnap = controls.snapshot()

  const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion)
  featuredToggle.position.copy(camera.position).addScaledVector(dir, 2.5)
  featuredToggle.quaternion.copy(camera.quaternion)
  bayHeader.position.set(0, 100, 0)
  scene.updateMatrixWorld(true)

  clickAt(canvas)
  expect(onToggleFeatured).toHaveBeenCalledTimes(1)
  expect(controls.snapshot()).toEqual(overviewSnap)

  featuredToggle.position.set(0, 100, 0)
  bayHeader.position.copy(camera.position).addScaledVector(dir, 2.5)
  bayHeader.quaternion.copy(camera.quaternion)
  scene.updateMatrixWorld(true)

  clickAt(canvas)
  expect(onCategory).toHaveBeenCalledWith(2)
  expect(controls.snapshot().region).toBe('leftShelf')
  expect(controls.snapshot().bayIndex).toBe(2)

  controls.dispose()
  bayHeader.geometry.dispose()
  bayHeader.material.dispose()
  featuredToggle.geometry.dispose()
  featuredToggle.material.dispose()
})

it('伴随书脊在远景先靠近侧架，在同侧书架时直接选中具体卷（含缺卷与禁用卷）', () => {
  const canvas = makeCanvas()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const scene = new THREE.Scene()
  const gapVolume = { label: '缺03', number: 3, gap: true }
  const companionEntry: CompanionSpine = {
    slot: {
      book: books[1],
      region: 'island',
      style: 'face',
      position: [-3.8, 1.5, 0.4],
      rotationY: 0,
      width: 0.25,
      height: 0.36,
      depth: 0.03,
    },
    volume: gapVolume,
    side: -1,
    position: [-3.8, 1.5, 0.4],
    thickness: 0.044,
    height: 0.34,
    depth: 0.22,
  }
  const companionMesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.5), new THREE.MeshBasicMaterial())
  companionMesh.userData.companionSlots = [companionEntry]
  scene.add(companionMesh)

  const select = vi.fn()
  const controls = createInteraction({
    canvas,
    camera,
    scene,
    targets: [],
    invalidate: vi.fn(),
    still: true,
    hover: vi.fn(),
    select,
  })
  controls.update(0)

  function aimAtCompanion() {
    const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion)
    companionMesh.position.copy(camera.position).addScaledVector(dir, 2.5)
    companionMesh.quaternion.copy(camera.quaternion)
    scene.updateMatrixWorld(true)
  }

  aimAtCompanion()
  clickAt(canvas)
  expect(controls.snapshot().region).toBe('leftShelf')
  expect(select).not.toHaveBeenCalled()

  controls.update(0)
  aimAtCompanion()
  clickAt(canvas)
  expect(select).toHaveBeenCalledTimes(1)
  expect(select.mock.calls[0][0]).toMatchObject({ id: books[1].id, selectedVolume: gapVolume })

  controls.dispose()
  companionMesh.geometry.dispose()
  companionMesh.material.dispose()
})

it('previewing 模式阻止点击选中与导航，但仍允许拖拽环顾', () => {
  const canvas = makeCanvas()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const scene = new THREE.Scene()
  const book = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.4), new THREE.MeshBasicMaterial())
  book.userData.slot = { book: books[0] }
  scene.add(book)

  const select = vi.fn()
  const onCategory = vi.fn()
  const controls = createInteraction({
    canvas,
    camera,
    scene,
    targets: [],
    invalidate: vi.fn(),
    still: true,
    previewing: true,
    hover: vi.fn(),
    select,
    onCategory,
  })
  controls.update(0)
  const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion)
  book.position.copy(camera.position).addScaledVector(dir, 2.5)
  book.quaternion.copy(camera.quaternion)
  scene.updateMatrixWorld(true)

  clickAt(canvas)
  expect(select).not.toHaveBeenCalled()
  expect(onCategory).not.toHaveBeenCalled()

  const yawBefore = controls.snapshot().yaw
  dispatchPointer(canvas, 'pointerdown', 200, 200, 'mouse')
  dispatchPointer(canvas, 'pointermove', 260, 200, 'mouse')
  dispatchPointer(canvas, 'pointerup', 260, 200, 'mouse')
  expect(controls.snapshot().yaw).not.toBe(yawBefore)

  controls.dispose()
  book.geometry.dispose()
  book.material.dispose()
})

it('步行模式避开立牌、展台与墙体，退出及 back() 优先恢复进入前视角', () => {
  const standee = { x: store.standee.x, z: store.standee.z, radius: 0.45 }
  const clamped = walkTarget(standee.x, standee.z, standee)
  expect(Math.hypot(clamped.x - standee.x, clamped.z - standee.z)).toBeGreaterThanOrEqual(standee.radius + 0.23)

  const clampedWall = walkTarget(99, -99, standee)
  expect(clampedWall.x).toBeLessThan(store.width / 2 - wallShelf.depth)
  expect(clampedWall.z).toBeGreaterThan(store.backZ)

  const route = walkRoute(new THREE.Vector3(1.5, 1.6, 3.5), { x: 2.9, z: 0.8 }, standee)
  expect(route.length).toBeGreaterThan(0)
  for (const pt of route) {
    expect(Math.hypot(pt.x - standee.x, pt.z - standee.z)).toBeGreaterThanOrEqual(standee.radius + 0.23)
  }

  for (const region of ['overview', 'island', 'featured', 'leftShelf', 'rightShelf', 'wall', 'standee'] as const) {
    const pose = smartApproachTarget(region, region === 'leftShelf' ? 1 : undefined, standee)
    expect(Math.hypot(pose.x - standee.x, pose.z - standee.z)).toBeGreaterThanOrEqual(standee.radius + 0.23)
  }

  const stepped = stepWalk({ x: standee.x - 0.7, z: standee.z }, -Math.PI / 2, 1, 0, 0.5, standee)
  expect(Math.hypot(stepped.x - standee.x, stepped.z - standee.z)).toBeGreaterThanOrEqual(standee.radius + 0.23)

  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const onWalkingChange = vi.fn()
  const controls = createInteraction({
    canvas: makeCanvas(),
    camera,
    scene: new THREE.Scene(),
    targets: [],
    invalidate: vi.fn(),
    still: true,
    standeeBounds: standee,
    hover: vi.fn(),
    select: vi.fn(),
    onWalkingChange,
  })
  const saved = { region: 'featured' as const, yaw: 0.2, pitch: -0.1, zoom: 1.4 }
  controls.restore(saved)
  controls.update(0)

  controls.setWalking(true)
  expect(onWalkingChange).toHaveBeenCalledWith(true)
  expect(controls.back()).toBe(true)
  expect(onWalkingChange).toHaveBeenCalledWith(false)
  expect(controls.snapshot()).toMatchObject(saved)

  expect(controls.back()).toBe(true)
  expect(controls.snapshot().region).toBe('overview')
  expect(controls.back()).toBe(false)
  controls.dispose()
})

it('设备感知点击容差：触控 12px 仍判定为点击，鼠标 5px 判定为拖动', () => {
  const canvas = makeCanvas()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const scene = new THREE.Scene()
  const book = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.4), new THREE.MeshBasicMaterial())
  book.userData.slot = { book: books[0] }
  scene.add(book)

  const select = vi.fn()
  const controls = createInteraction({
    canvas,
    camera,
    scene,
    targets: [],
    invalidate: vi.fn(),
    still: true,
    hover: vi.fn(),
    select,
  })
  controls.update(0)
  const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion)
  book.position.copy(camera.position).addScaledVector(dir, 2.5)
  book.quaternion.copy(camera.quaternion)
  scene.updateMatrixWorld(true)

  // 鼠标移动 8px (>= 5px) 视为拖动，不触发选择
  dispatchPointer(canvas, 'pointerdown', 200, 200, 'mouse')
  dispatchPointer(canvas, 'pointermove', 208, 200, 'mouse')
  dispatchPointer(canvas, 'pointerup', 208, 200, 'mouse')
  expect(select).not.toHaveBeenCalled()

  // 触控移动 8px (< 12px) 仍视为点击，触发选择
  dispatchPointer(canvas, 'pointerdown', 200, 200, 'touch')
  dispatchPointer(canvas, 'pointermove', 208, 200, 'touch')
  dispatchPointer(canvas, 'pointerup', 208, 200, 'touch')
  expect(select).toHaveBeenCalledTimes(1)

  controls.dispose()
  book.geometry.dispose()
  book.material.dispose()
})

it('右键 contextmenu 在书本上触发 quick 菜单回调并阻止浏览器默认菜单', () => {
  const canvas = makeCanvas()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  const scene = new THREE.Scene()
  const book = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.4), new THREE.MeshBasicMaterial())
  book.userData.slot = { book: books[3] }
  scene.add(book)

  const quick = vi.fn()
  const controls = createInteraction({
    canvas,
    camera,
    scene,
    targets: [],
    invalidate: vi.fn(),
    still: true,
    hover: vi.fn(),
    select: vi.fn(),
    quick,
  })
  controls.update(0)
  const dir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion)
  book.position.copy(camera.position).addScaledVector(dir, 2.5)
  book.quaternion.copy(camera.quaternion)
  scene.updateMatrixWorld(true)

  const evt = new MouseEvent('contextmenu', { clientX: 200, clientY: 200, bubbles: true, cancelable: true })
  canvas.dispatchEvent(evt)
  expect(evt.defaultPrevented).toBe(true)
  expect(quick).toHaveBeenCalledWith(books[3], { x: 200, y: 200 })

  controls.dispose()
  book.geometry.dispose()
  book.material.dispose()
})
