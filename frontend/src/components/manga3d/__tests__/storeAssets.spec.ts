import * as THREE from 'three'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { bookAppearance } from '../bookAppearance'
import { drawRealImageOnFrontCover } from '../coverArt'
import type { CoverCache } from '../coverCache'
import { createBooks } from '../modernBookstore/books'
import {
  classifyLeftBay,
  partitionStoreBooks,
  planModernBookstoreLayout,
  type ShelfBookMeta,
} from '../modernBookstore/layout'
import { createMaterials } from '../modernBookstore/materials'
import { addShelves } from '../modernBookstore/shelves'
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
  return {
    createPageBlockTextures: textures,
    createWoodShelfTextures: textures,
    createForeEdgeTexture: textures,
  }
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

function setup(far = false, initialSlots = slots) {
  const camera = new THREE.PerspectiveCamera(50, 1.7, 0.04, 35)
  camera.position.set(0, 2.9, far ? 18 : 3.2)
  camera.lookAt(0, 1, 0)
  const scene = new THREE.Scene()
  const request = vi.fn<CoverCache['request']>(() => vi.fn())
  const collection = createBooks(scene, initialSlots, 'standard', vi.fn(), {
    request,
    dispose: vi.fn(),
    setQuality: vi.fn(),
    setPaused: vi.fn(),
  })
  for (let i = 0; i < initialSlots.length; i++) collection.update(camera)
  const visual = (id: string, kind = 'display') =>
    scene.getObjectByName(`${kind}:${id}`) as THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial[]>
  return { camera, scene, collection, request, visual }
}

it('远景合并展台和侧柜，射线穿过图集命中独立代理，推近后仍命中原代理', () => {
  // 同一分区放满黄金层后才会出现脊陈；面陈与展台共用另一批次。
  const unread = Array.from({ length: 16 }, (_, i) => ({
    ...books[0],
    id: `unread-${i}`,
    progress: 0,
    tags: ['恋爱'],
  }))
  const { camera, scene, collection, request, visual } = setup(true, planModernBookstoreLayout([...books, ...unread]))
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
  const walls = scene.children.filter(node => node.userData.wallBook)
  expect(walls.map(node => node.userData.slot.book.id)).toEqual(unread.map(book => book.id))
  const wall = walls[0]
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
  expect(scene.children.some(node => node.userData.wallBook)).toBe(false)
  const display = visual('b')
  const upright = visual('b', 'wall')
  const cover = display.material[3]
  expect(cover.map).toBeTruthy()
  expect(upright.material[1]).toBe(display.material[1])
  const { w, h, d } = bookAppearance(books[1])
  expect(target.scale.toArray()).toEqual([w / 4, h / 4, d / 4])
  const changed = { ...books[1], summary: '更新简介' }
  const next = planModernBookstoreLayout([books[0], books[2], changed, books[3]])
  collection.reconcile(next)
  collection.update(camera)
  expect(collection.targets).toBe(targets)
  expect(targets[2]).toBe(target)
  expect(target.userData.slot.book).toBe(changed)
  expect(visual('b')).toBe(display)
  expect(visual('b', 'wall')).toBe(upright)
  expect(display.material[3]).toBe(cover)
  expect(request).toHaveBeenCalledTimes(books.length)
  collection.dispose()
  expect(scene.children).toHaveLength(0)
})

it('在读进度变化时更新腰封，书体和无关书衣不重建', () => {
  const { collection, camera, visual } = setup()
  const target = collection.targets[1]
  const old = visual('b').material[3]
  const other = visual('a').material[3]
  collection.reconcile(
    planModernBookstoreLayout(books.map(book => (book.id === 'b' ? { ...book, progress: 0.5 } : book))),
  )
  collection.update(camera)
  expect(collection.targets[1]).toBe(target)
  expect(visual('b').material[3].map).toBeTruthy()
  expect(visual('b').material[3]).not.toBe(old)
  expect(visual('a').material[3]).toBe(other)
  collection.dispose()
})

it('在读与未读之间切换时仅当前书位可拾取，回到展台复用原代理', () => {
  const { collection, scene } = setup()
  const target = collection.targets[1]
  const unread = { ...books[1], progress: 0 }
  collection.reconcile(planModernBookstoreLayout([books[0], unread, ...books.slice(2)]))
  expect(collection.targets).not.toContain(target)
  expect(target.parent).toBeNull()
  const wall = scene.children.find(node => node.userData.wallBook)!
  expect(wall.userData.slot.book).toBe(unread)
  expect(scene.children.filter(node => node.userData.slot)).toHaveLength(books.length)
  collection.reconcile(slots)
  expect(wall.parent).toBeNull()
  expect(collection.targets[1]).toBe(target)
  expect(target.parent).toBe(scene)
  expect(target.userData.slot.book).toBe(books[1])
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
  expect(scene.children.filter(node => node.userData.slot).map(node => node.userData.slot.book.id)).toEqual(['a', 'b'])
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

it('更新目录只原位重绘受影响的展台阴影，不替换建筑贴图', () => {
  const recommended = [{ ...books[0], id: 'explore-1', exploreComicId: '1' }]
  const withExplore = planModernBookstoreLayout(books, undefined, undefined, recommended)
  const palette = createMaterials('low', 'obsidian', withExplore)
  const { island, featured, floor } = palette.materials
  const table = island.map!
  const versions = [table.version, featured.map!.version, floor.map!.version]
  palette.updateCatalog(withExplore.map(slot => ({ ...slot, book: { ...slot.book, title: '更名' } })))
  expect([table.version, featured.map!.version, floor.map!.version]).toEqual(versions)
  palette.updateCatalog(slots)
  expect(island.map).toBe(table)
  expect(table.version).toBeGreaterThan(versions[0])
  expect([featured.map!.version, floor.map!.version]).toEqual(versions.slice(1))
  palette.dispose()
})

it('同系列展开书脊仅来源于真实 shelfVolumes，缺卷与禁用卷分别渲染并携带原卷信息', () => {
  const noRealVols = { id: 'no-vols', title: '无卷表', volumeCount: 12, progress: 0 } as ShelfBookData
  const oneRealVol = {
    id: 'one-vol',
    title: '单卷',
    volumeCount: 5,
    progress: 0,
    shelfVolumes: [{ label: '01', number: 1 }],
  } as ShelfBookMeta
  const withRealVols = {
    id: 'real-vols',
    title: '真多卷',
    volumeCount: 4,
    progress: 0,
    shelfVolumes: [
      { label: '01', number: 1 },
      { label: '02', number: 2, progress: 0.4 },
      { label: '缺03', number: 3, gap: true },
      { label: '04', number: 4, disabled: true, issue: 'missing' },
    ],
  } as ShelfBookMeta

  const planSlots = planModernBookstoreLayout([noRealVols, oneRealVol, withRealVols], undefined, undefined, undefined, [])
  const partition = partitionStoreBooks(planSlots)
  expect(partition.wallById.get('no-vols')?.companionVolumes).toEqual([])
  expect(partition.wallById.get('one-vol')?.companionVolumes).toEqual([])
  expect(partition.wallById.get('real-vols')?.companionVolumes.map(v => v.label)).toEqual(['02', '缺03', '04'])

  const { scene, collection } = setup(true, planSlots)
  const solid = scene.getObjectByName('companion-spines') as THREE.Mesh<
    THREE.BufferGeometry,
    THREE.MeshStandardMaterial
  >
  const gaps = scene.getObjectByName('companion-gaps') as THREE.Mesh<
    THREE.BufferGeometry,
    THREE.MeshStandardMaterial
  >
  expect(solid).toBeTruthy()
  expect(gaps).toBeTruthy()
  expect(solid.material.transparent).toBe(false)
  expect(gaps.material.transparent).toBe(true)
  expect(solid.userData.companionSlots.map((c: { volume: { label: string } }) => c.volume.label)).toEqual(['02', '04'])
  expect(gaps.userData.companionSlots.map((c: { volume: { label: string; gap?: boolean } }) => c.volume.label)).toEqual([
    '缺03',
  ])
  expect(gaps.userData.companionSlots[0].volume.gap).toBe(true)
  collection.dispose()
  expect(scene.getObjectByName('companion-spines')).toBeUndefined()
  expect(scene.getObjectByName('companion-gaps')).toBeUndefined()
})

it('featuredBooks 独占 02 端台并从左右书墙严格排除，传空数组时保持空台不回退', () => {
  const picked = books[0]
  const withFeatured = planModernBookstoreLayout(books, undefined, undefined, undefined, [picked])
  const part = partitionStoreBooks(withFeatured)
  expect(part.featured.map(s => s.book.id)).toEqual([picked.id])
  expect(part.wallById.has(picked.id)).toBe(false)
  expect(Array.from(part.wallById.keys()).sort()).toEqual(['b', 'c', 'd'])

  const emptyFeatured = planModernBookstoreLayout(books, undefined, undefined, undefined, [])
  const emptyPart = partitionStoreBooks(emptyFeatured)
  expect(emptyPart.featured).toEqual([])
  expect(emptyPart.wallById.size).toBe(books.length)
})

it('classifyLeftBay 严格遵循 bayIndex、规则权重与 defaultBay，无均摊塞柜', () => {
  expect(classifyLeftBay({ ...books[0], tags: ['恋爱'], bayIndex: 3 } as ShelfBookMeta, undefined, 0)).toBe(3)
  expect(classifyLeftBay({ ...books[0], tags: ['恋爱'], bayIndex: 9 } as ShelfBookMeta, undefined, 2)).toBe(0)
  // 自定义规则 + 标签权重 3 高于标题权重 1
  const rules = ['机甲,高达', '推理', '', '异世界']
  expect(
    classifyLeftBay({ ...books[0], title: '推理事件', tags: ['高达'] }, rules, 2),
  ).toBe(0)
  // 空白规则回退该分区默认关键词（bay 2 默认心理/悬疑）
  expect(classifyLeftBay({ ...books[0], tags: ['悬疑'] }, rules, 0)).toBe(2)
  // 无匹配严格回退到 clamped defaultBay，不做均摊
  expect(classifyLeftBay({ ...books[0], title: '无关键词', tags: ['其他'] }, rules, 3)).toBe(3)
  expect(classifyLeftBay({ ...books[0], title: '无关键词' }, rules, 99)).toBe(3)
  expect(classifyLeftBay({ ...books[0], title: '无关键词' }, rules, -5)).toBe(0)

  const unmatched = Array.from({ length: 6 }, (_, i) => ({
    id: `u-${i}`,
    title: `作品${i}`,
    progress: 0,
  })) as ShelfBookData[]
  const part = partitionStoreBooks(
    planModernBookstoreLayout(unmatched, undefined, undefined, undefined, []),
    undefined,
    { defaultBay: 2 },
  )
  expect(Array.from(part.wallById.values()).every(p => p.bay === 2)).toBe(true)
})

it('单分区高密度系列动态收敛 companion 上限并切换紧凑脊陈，确保零系列丢失', () => {
  const crowded = Array.from({ length: 28 }, (_, i) => ({
    id: `series-${i}`,
    title: `系列${i}`,
    progress: 0,
    tags: ['恋爱'],
    shelfVolumes: [
      { label: '01', number: 1 },
      { label: '02', number: 2 },
      { label: '03', number: 3 },
      { label: '04', number: 4 },
    ],
  })) as ShelfBookMeta[]
  const part = partitionStoreBooks(planModernBookstoreLayout(crowded, undefined, undefined, undefined, []))
  expect(part.wallById.size).toBe(crowded.length)
  expect(Array.from(part.wallById.values()).every(p => p.bay === 0)).toBe(true)
})

it('支持自定义分区标签、原地更新 02 铭牌与柔和悬停高亮且不重建贴图', () => {
  const palette = createMaterials('low', 'obsidian', slots, undefined, { labels: ['科幻', '古风', '推理', '短篇'] }, '个人精选')
  const headerTex0 = palette.materials.bayHeaders[0].map!
  const tabTex0 = palette.materials.aisleTabs[0].map!
  const featuredTex = palette.materials.featuredTag.map!
  const headerVer0 = headerTex0.version
  const tabVer0 = tabTex0.version
  const featuredVer0 = featuredTex.version

  // 相同标题不重复重绘
  palette.updateFeaturedLabel('个人精选')
  expect(featuredTex.version).toBe(featuredVer0)
  // 切换标题原地重绘
  palette.updateFeaturedLabel('继续阅读')
  expect(palette.materials.featuredTag.map).toBe(featuredTex)
  expect(featuredTex.version).toBeGreaterThan(featuredVer0)

  // 更新分区名称原地重绘 bayHeaders 与 aisleTabs
  palette.updateCatalog(slots, { labels: ['机甲', '古风', '推理', '短篇'] })
  expect(palette.materials.bayHeaders[0].map).toBe(headerTex0)
  expect(palette.materials.aisleTabs[0].map).toBe(tabTex0)
  expect(headerTex0.version).toBeGreaterThan(headerVer0)
  expect(tabTex0.version).toBeGreaterThan(tabVer0)

  // 悬停高亮温和提升 emissiveIntensity 并保留当前激活排序键亮度
  const baseHeader = palette.materials.bayHeaders[1].emissiveIntensity
  const baseSortActive = palette.materials.sortKeys[0].emissiveIntensity
  expect(palette.setHoverHighlight({ kind: 'bay', index: 1 })).toBe(true)
  expect(palette.materials.bayHeaders[1].emissiveIntensity).toBeGreaterThan(baseHeader)
  expect(palette.materials.aisleTabs[1].emissiveIntensity).toBeGreaterThan(0)
  expect(palette.setHoverHighlight({ kind: 'sort', index: 0 })).toBe(true)
  expect(palette.materials.bayHeaders[1].emissiveIntensity).toBe(baseHeader)
  expect(palette.materials.sortKeys[0].emissiveIntensity).toBeGreaterThan(baseSortActive)
  expect(palette.setHoverHighlight(null)).toBe(true)
  expect(palette.materials.sortKeys[0].emissiveIntensity).toBe(baseSortActive)
  palette.dispose()
})

it('shelves 标注 leftShelf/rightShelf、bayIndex、featuredToggle 与隐形触控热区', () => {
  const palette = createMaterials('low', 'obsidian', slots)
  const root = new THREE.Group()
  const cube = new THREE.BoxGeometry()
  const ctrl = addShelves(root, palette.materials, 'low', cube, palette.setHoverHighlight)
  expect(root.getObjectByName('left-shelf')?.userData.region).toBe('leftShelf')
  expect(root.getObjectByName('right-shelf')?.userData.region).toBe('rightShelf')
  let bayTagged = 0
  let featuredToggleCount = 0
  let sortHitCount = 0
  root.traverse(node => {
    if (typeof node.userData.bayIndex === 'number') bayTagged++
    if (node.userData.featuredToggle === true) featuredToggleCount++
    if (node.userData.exploreSort) sortHitCount++
  })
  // 4 个分区 × (header + headerHit + tab + tabBack + tabHit)
  expect(bayTagged).toBe(20)
  // 02 铭牌 + 隐形放大热区
  expect(featuredToggleCount).toBe(2)
  // 7 个排序键 × (body + face + hitPad)
  expect(sortHitCount).toBe(21)
  expect(ctrl.setHoverHighlight({ kind: 'featuredToggle' })).toBe(true)
  expect(ctrl.setHoverHighlight(null)).toBe(true)
  ctrl.dispose()
  cube.dispose()
  palette.dispose()
})

it('02 端台在读书显示丝带书签与进度细条，still 模式跳过翻页入场动画', () => {
  const reading = { id: 'r1', title: '在读', progress: 0.5, coverUrl: '/r1' } as ShelfBookData
  const done = { id: 'r2', title: '完结', progress: 1, finished: true, coverUrl: '/r2' } as ShelfBookMeta
  const initial = planModernBookstoreLayout([reading, done], undefined, undefined, undefined, [reading, done])
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(50, 1.7, 0.04, 35)
  camera.position.set(1.76, 1.5, 2.5)
  camera.lookAt(1.76, 1.0, 0.1)
  const collection = createBooks(
    scene,
    initial,
    'standard',
    vi.fn(),
    { request: vi.fn(() => vi.fn()), dispose: vi.fn(), setQuality: vi.fn(), setPaused: vi.fn() },
    undefined,
    undefined,
    true,
  )
  const mesh1 = scene.getObjectByName('display:r1') as THREE.Mesh
  const mesh2 = scene.getObjectByName('display:r2') as THREE.Mesh
  expect(mesh1.getObjectByName('ribbon:r1')?.visible).toBe(true)
  expect(mesh1.getObjectByName('progress-fill:r1')?.visible).toBe(true)
  expect(mesh2.getObjectByName('ribbon:r2')?.visible).toBe(true)

  const arriving = { id: 'r3', title: '新入', progress: 0.2, coverUrl: '/r3' } as ShelfBookData
  const next = planModernBookstoreLayout([reading, arriving], undefined, undefined, undefined, [reading, arriving])
  collection.reconcile(next)
  collection.update(camera, 100)
  collection.update(camera, 100)
  const mesh3 = scene.getObjectByName('display:r3') as THREE.Mesh
  const proxy3 = collection.targets.find(t => t.userData.slot.book.id === 'r3')!
  // still=true 时直接落位，不产生 y 偏移动画
  expect(mesh3.matrix.equals(proxy3.matrix)).toBe(true)

  collection.setStill(false)
  const arriving2 = { id: 'r4', title: '滑入', progress: 0.2, coverUrl: '/r4' } as ShelfBookData
  const next2 = planModernBookstoreLayout([arriving2], undefined, undefined, undefined, [arriving2])
  collection.reconcile(next2)
  collection.update(camera, 200)
  const mesh4 = scene.getObjectByName('display:r4') as THREE.Mesh
  const proxy4 = collection.targets.find(t => t.userData.slot.book.id === 'r4')!
  // still=false 时新入书籍处于平滑落位过渡中
  expect(mesh4.matrix.equals(proxy4.matrix)).toBe(false)

  collection.dispose()
  expect(scene.children).toHaveLength(0)
})
