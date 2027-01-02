import * as THREE from 'three'
import { resolveQuality, type ExploreSort, type Quality, type StoreFinish } from '../shelfState'
import { stageLighting } from '../stageLighting'
import type { StageMood } from '../types'
import { store, type BayOptions, type BookSlot } from './layout'
import { addLightSpill } from './lightSpill'
import { createMaterials, type HoverHighlight, type StoreMaterials } from './materials'
import { addShelves, boxBatch } from './shelves'
import { wallSize, type StandeeImage } from './wallStickers'

export type { HoverHighlight }

/**
 * 程序化日系零售店室内环境反射贴图（PMREM，零外部 HDR 资源）：
 * 顶部三条冷白 LED 长灯带 + 两侧亮黄灯箱微弱暖金反光 + 浅灰地面漫反射，
 * 让炭黑烤漆钢架、拉丝铝卡槽、亚克力灯箱与磨面瓷砖自然呈现物理高光过渡。
 */
function createRetailEnvMap(renderer: THREE.WebGLRenderer, mood: StageMood) {
  const dark = mood === 'obsidian'
  const afternoon = mood === 'afternoon'
  const pmrem = new THREE.PMREMGenerator(renderer)
  pmrem.compileEquirectangularShader()
  const envScene = new THREE.Scene()
  envScene.background = new THREE.Color(dark ? 0x1a1f28 : afternoon ? 0xdad5cc : 0xd2d9e4)

  const cleaners: Array<() => void> = []
  const addPanel = (
    w: number,
    h: number,
    color: number,
    intensity: number,
    pos: [number, number, number],
    look: [number, number, number],
  ) => {
    const geom = new THREE.PlaneGeometry(w, h)
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(color).multiplyScalar(intensity),
      side: THREE.DoubleSide,
    })
    const mesh = new THREE.Mesh(geom, mat)
    mesh.position.set(...pos)
    mesh.lookAt(...look)
    envScene.add(mesh)
    cleaners.push(() => {
      geom.dispose()
      mat.dispose()
    })
  }

  // 顶部三条高亮度冷白 LED 长条灯带（决定拉丝铝与烤漆钢架的高光形状）
  const stripColor = dark ? 0xf6f2ea : afternoon ? 0xfff5e6 : 0xf4f8ff
  const stripPower = dark ? 2.6 : 3.4
  for (const x of [-4.5, 0, 4.5]) {
    addPanel(2.2, 16, stripColor, stripPower, [x, 8.2, 0], [x, 0, 0])
  }
  // 左侧亮黄灯箱暖色反射带 + 右侧冷灰裸钢货架中性漫反射
  addPanel(14, 2.2, 0xf5c838, dark ? 0.9 : 1.15, [-9, 4.2, 0], [0, 2.5, 0])
  addPanel(14, 3.0, dark ? 0x6c7a90 : 0xd0d8e4, dark ? 0.65 : 1.05, [9, 3.8, 0], [0, 2.2, 0])
  // 前方入口微弱天光反光板
  addPanel(12, 8, dark ? 0x4b5c78 : 0xeef3fb, dark ? 0.85 : 1.55, [0, 3.5, 11], [0, 1.5, 0])
  // 地面低亮漫反射压暗金属底面，拉出明暗对比
  addPanel(20, 20, dark ? 0x1a1e26 : 0x7c8594, 0.55, [0, -6, 0], [0, 0, 0])

  const target = pmrem.fromScene(envScene, 0.03)
  cleaners.forEach(fn => fn())
  pmrem.dispose()
  return {
    texture: target.texture,
    dispose() {
      target.dispose()
    },
  }
}

function addRoom(root: THREE.Group, m: StoreMaterials, cube: THREE.BoxGeometry, shadows: boolean) {
  const { width: w, depth: d, height: h } = store
  const front = d / 2 + 3
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, front - store.backZ), m.floor)
  floor.position.z = (front + store.backZ) / 2
  floor.userData.region = 'overview'
  floor.rotation.x = -Math.PI / 2
  floor.receiveShadow = shadows
  root.add(floor)

  const { box, build } = boxBatch(root, cube, false)
  const z = store.backZ
  const back = new THREE.Mesh(cube, m.wall)
  back.scale.set(w, h, 0.12)
  back.position.set(0, h / 2, z - 0.06)
  back.receiveShadow = shadows
  back.userData.region = 'wall'
  root.add(back)

  // 吊顶 + 墙顶暗缝阴影线（Shadow Gap Reveal）+ 拉丝银铝踢脚收口
  box(m.wall, w, 0.12, d, 0, h + 0.06, 0)
  box(m.steelDark, w, 0.032, 0.03, 0, h - 0.016, z + 0.012)
  box(m.steelDark, w, 0.088, 0.022, 0, 0.044, z + 0.011)
  box(m.metal, w, 0.014, 0.028, 0, 0.09, z + 0.013)
  // 后墙洗墙灯槽的遮光板：贴顶下垂约 7cm，从店内平视只挡住墙顶窄窄一条
  box(m.steelDark, w, 0.07, 0.03, 0, h - 0.035, z + 0.125)
  box(m.metal, w, 0.008, 0.034, 0, h - 0.072, z + 0.125)
  for (const side of [-1, 1]) {
    box(m.wall, 0.12, h, d, side * (w / 2 + 0.06), h / 2, 0)
    box(m.steelDark, 0.03, 0.032, d, side * (w / 2 - 0.012), h - 0.016, 0)
    box(m.steelDark, 0.022, 0.088, d, side * (w / 2 - 0.011), 0.044, 0)
    box(m.metal, 0.028, 0.014, d, side * (w / 2 - 0.013), 0.09, 0)
  }
  build()
  return z
}

/** 吊顶悬挂式拉丝铝 LED 长条灯槽（带端盖、暗腔边框、发光灯罩及吊杆法兰）。 */
function addFixtures(root: THREE.Group, m: StoreMaterials, cube: THREE.BoxGeometry) {
  const h = store.height
  const drop = 0.12
  const fixtureY = h - drop
  const { box, build } = boxBatch(root, cube, false)
  const fixtures = new THREE.Group()
  root.add(fixtures)
  const rodGeo = new THREE.CylinderGeometry(0.008, 0.008, drop, 8)
  const capGeo = new THREE.CylinderGeometry(0.028, 0.028, 0.012, 12)

  for (const x of [-2.05, 0, 2.05]) {
    box(m.steel, 0.2, 0.052, 6.26, x, fixtureY, 1.0)
    box(m.metal, 0.214, 0.016, 6.28, x, fixtureY - 0.024, 1.0)
    box(m.strip, 0.135, 0.014, 6.14, x, fixtureY - 0.032, 1.0)
    for (const endZ of [-2.12, 4.12]) {
      box(m.steelDark, 0.218, 0.06, 0.03, x, fixtureY - 0.002, endZ)
    }
    for (const rz of [-1.4, 1.0, 3.4]) {
      const rod = new THREE.Mesh(rodGeo, m.metal)
      rod.position.set(x, h - drop / 2, rz)
      fixtures.add(rod)
      const cap = new THREE.Mesh(capGeo, m.steelDark)
      cap.position.set(x, h - 0.006, rz)
      fixtures.add(cap)
    }
  }
  for (const z of [-1.2, 1.1, 3.4]) {
    box(m.steelDark, store.width - 0.1, 0.04, 0.056, 0, h - 0.02, z)
    box(m.metal, store.width - 0.1, 0.008, 0.026, 0, h - 0.042, z)
  }
  build()
}

/** 渲染右前侧可自定义的二次元等身立牌（含磨砂亚克力椭圆底座与双面防镜像立绘）。 */
function createStandeeDisplay(root: THREE.Group, quality: Quality) {
  const group = new THREE.Group()
  group.name = 'custom-standee'
  group.position.set(store.standee.x, 0, store.standee.z)
  group.userData.region = 'standee'
  root.add(group)

  const resolvedQuality = resolveQuality(quality)
  const shadows = resolvedQuality !== 'low'
  const baseYaw = Math.atan2(-store.standee.x, 4.15 - store.standee.z) * 0.72
  let disposers: (() => void)[] = []
  let standeeMats: THREE.MeshStandardMaterial[] = []
  let standeeHovered = false
  let baseRadius = 0
  let currentRadius = 0
  let previousCanvas: HTMLCanvasElement | undefined
  let previousKey = ''

  function applyHover() {
    for (const mat of standeeMats) {
      mat.emissive.setHex(0xfff6e6)
      mat.emissiveIntensity = standeeHovered ? 0.1 : 0
    }
  }

  function clear() {
    disposers.forEach(fn => fn())
    disposers = []
    standeeMats = []
    baseRadius = 0
    currentRadius = 0
    group.clear()
    group.scale.set(1, 1, 1)
    group.rotation.y = 0
  }

  function setHovered(active: boolean) {
    if (standeeHovered === active) return false
    standeeHovered = active
    applyHover()
    return standeeMats.length > 0
  }

  function getBounds(): { x: number; z: number; radius: number } | null {
    if (!group.children.length || currentRadius <= 0) return null
    return { x: group.position.x, z: group.position.z, radius: currentRadius }
  }

  function update(standee?: StandeeImage) {
    if (!standee) {
      if (previousCanvas || group.children.length) {
        previousCanvas = undefined
        previousKey = ''
        clear()
        return true
      }
      return false
    }
    const clampedScale = THREE.MathUtils.clamp(standee.scale || 1, 0.5, 1.4)
    const key = `${clampedScale}:${standee.angle}:${standee.kind}:${standee.canvas.width}x${standee.canvas.height}`
    if (previousCanvas === standee.canvas && previousKey === key) return false

    if (previousCanvas === standee.canvas && group.children.length) {
      const prevScale = Number(previousKey.split(':')[0]) || 1
      group.rotation.y = baseYaw + standee.angle
      const ratio = clampedScale / prevScale
      group.scale.set(ratio, ratio, ratio)
      currentRadius = baseRadius * ratio
      previousKey = `${prevScale}:${standee.angle}:${standee.kind}:${standee.canvas.width}x${standee.canvas.height}`
      return true
    }

    previousCanvas = standee.canvas
    previousKey = key
    clear()
    group.rotation.y = baseYaw + standee.angle

    const aspect = standee.canvas.width / Math.max(1, standee.canvas.height)
    const h = store.standee.baseHeight * clampedScale
    const w = Math.max(0.28, h * aspect)
    const baseHeight = 0.022
    const baseRx = THREE.MathUtils.clamp(w * 0.42, 0.24, 0.58)
    const baseRz = THREE.MathUtils.clamp(baseRx * 0.56, 0.16, 0.34)
    baseRadius = Math.max(baseRx, baseRz)
    currentRadius = baseRadius

    const baseGeo = new THREE.CylinderGeometry(1, 1.03, baseHeight, resolvedQuality === 'high' ? 40 : 28)
    const baseMat = new THREE.MeshStandardMaterial({
      color: 0xe6f2f6,
      roughness: 0.18,
      metalness: 0.08,
      transparent: true,
      opacity: 0.84,
      envMapIntensity: 1.05,
    })
    const base = new THREE.Mesh(baseGeo, baseMat)
    base.scale.set(baseRx, 1, baseRz)
    base.position.y = baseHeight / 2
    base.castShadow = base.receiveShadow = shadows
    base.userData.region = 'standee'
    group.add(base)

    const slotW = Math.min(baseRx * 1.45, Math.max(0.22, w * 0.55))
    const slotGeo = new THREE.BoxGeometry(slotW, 0.016, 0.028)
    const slotMat = new THREE.MeshStandardMaterial({
      color: 0xf4fafc,
      roughness: 0.22,
      metalness: 0.06,
      envMapIntensity: 0.9,
    })
    const slot = new THREE.Mesh(slotGeo, slotMat)
    slot.position.y = baseHeight + 0.008
    slot.castShadow = slot.receiveShadow = shadows
    slot.userData.region = 'standee'
    group.add(slot)

    const map = new THREE.CanvasTexture(standee.canvas)
    map.colorSpace = THREE.SRGBColorSpace
    map.anisotropy = resolvedQuality === 'high' ? 8 : 4
    const planeGeo = new THREE.PlaneGeometry(w, h)
    const frontMat = new THREE.MeshStandardMaterial({
      map,
      alphaTest: 0.45,
      roughness: 0.26,
      metalness: 0.02,
      envMapIntensity: 0.72,
      side: THREE.FrontSide,
    })
    const backMat = new THREE.MeshStandardMaterial({
      map,
      color: 0xd9e5ea,
      alphaTest: 0.45,
      roughness: 0.38,
      metalness: 0.02,
      envMapIntensity: 0.58,
      side: THREE.FrontSide,
    })
    const front = new THREE.Mesh(planeGeo, frontMat)
    front.position.set(0, baseHeight + h / 2, 0.004)
    front.castShadow = front.receiveShadow = shadows
    front.userData.region = 'standee'

    const back = new THREE.Mesh(planeGeo, backMat)
    back.position.set(0, baseHeight + h / 2, -0.004)
    back.rotation.y = Math.PI
    back.receiveShadow = shadows
    back.userData.region = 'standee'

    standeeMats = [baseMat, slotMat, frontMat, backMat]
    applyHover()
    group.add(front, back)
    disposers.push(() => {
      baseGeo.dispose()
      baseMat.dispose()
      slotGeo.dispose()
      slotMat.dispose()
      planeGeo.dispose()
      frontMat.dispose()
      backMat.dispose()
      map.dispose()
    })
    return true
  }

  return {
    group,
    update,
    setHovered,
    getBounds,
    dispose() {
      clear()
      group.removeFromParent()
    },
  }
}

/** 创建展厅，统一管理室内几何体、材质、PMREM 反射与分层物理光影。 */
export function createEnvironment(
  scene: THREE.Scene,
  renderer: THREE.WebGLRenderer,
  quality: Quality,
  mood: StageMood,
  wall: HTMLCanvasElement,
  slots: BookSlot[],
  finish?: StoreFinish,
  standee?: StandeeImage,
  exploreSort: ExploreSort = 'sortpoint',
  bayOptions?: BayOptions,
  featuredTitle?: string,
) {
  const root = new THREE.Group()
  root.name = 'modern-bookstore'
  const dark = mood === 'obsidian'
  const afternoon = mood === 'afternoon'
  const envMap = createRetailEnvMap(renderer, mood)
  scene.environment = envMap.texture
  scene.background = new THREE.Color(dark ? 0x1e232c : afternoon ? 0xdad5cc : 0xd5dce6)

  const palette = createMaterials(quality, mood, slots, finish, bayOptions, featuredTitle)
  const profile = stageLighting(mood)
  const cube = new THREE.BoxGeometry()
  const resolvedQuality = resolveQuality(quality)
  const shadows = resolvedQuality !== 'low'
  const wallZ = addRoom(root, palette.materials, cube, shadows)
  const map = new THREE.CanvasTexture(wall)
  map.colorSpace = THREE.SRGBColorSpace
  // 后墙贴纸层改为受光哑光材质，承接吊灯渐变与立牌/柜体边缘柔和阴影。
  const paper = new THREE.MeshStandardMaterial({
    map,
    color: profile.poster,
    emissive: new THREE.Color(0xfff6e6),
    emissiveIntensity: 0,
    roughness: 0.9,
    metalness: 0.0,
    envMapIntensity: 0.28,
  })
  const stickers = new THREE.Mesh(new THREE.PlaneGeometry(wallSize.width, wallSize.height), paper)
  stickers.position.set(0, store.height - wallSize.height / 2, wallZ + 0.005)
  stickers.receiveShadow = shadows
  stickers.userData.region = 'wall'
  root.add(stickers)
  addFixtures(root, palette.materials, cube)
  const disposeSpill = addLightSpill(root, mood)
  const shelfControls = addShelves(root, palette.materials, quality, cube, palette.setHoverHighlight)
  function updateExploreSort(sort: ExploreSort) {
    palette.updateSortKeys(sort)
    shelfControls.setActiveSort(sort)
  }
  updateExploreSort(exploreSort)

  // --- 多层实体店光影（低环境漫反射 + 强主投影 + 局部 LED 衰减光池） ---
  const fill = new THREE.HemisphereLight(
    dark ? 0xb8cbe6 : afternoon ? 0xfff3e0 : 0xeef4ff,
    dark ? 0x353d4a : 0xb2bac6,
    dark ? 0.46 : afternoon ? 0.56 : 0.64,
  )
  const key = new THREE.DirectionalLight(
    dark ? 0xfff2e2 : afternoon ? 0xffefd6 : 0xffffff,
    dark ? 1.58 : afternoon ? 1.95 : 1.88,
  )
  key.position.set(-3.2, afternoon ? 6.2 : 8.8, 6.8)
  key.target.position.set(0.3, 1.1, -0.4)
  if (shadows) {
    key.castShadow = true
    const high = resolvedQuality === 'high'
    key.shadow.mapSize.setScalar(high ? 2048 : 1536)
    Object.assign(key.shadow.camera, { left: -9.5, right: 9.5, top: 7.5, bottom: -7.5, near: 1.0, far: 26 })
    key.shadow.camera.updateProjectionMatrix()
    key.shadow.normalBias = 0.014
    key.shadow.bias = -0.00035
    key.shadow.radius = high ? 3.2 : 2.2
    key.shadow.intensity = dark ? 0.88 : 0.78
  }
  root.add(fill, key, key.target)

  // 局部 LED 衰减光池（零额外阴影贴图开销，拉出顶部亮、底部深的真实货架纵深）
  const pools: THREE.PointLight[] = []
  // 夜间用暖白光池对比冷灰环境光，让书架和展台从背景中浮出来
  const poolColor = dark ? 0xffeed8 : afternoon ? 0xfff4e2 : 0xf4f8ff
  const poolDefs: Array<[number, number, number, number, number]> =
    resolvedQuality === 'low'
      ? [
          [-2.2, 2.95, 0.7, 5.5, 9],
          [2.2, 2.95, 0.7, 5.5, 9],
        ]
      : [
          [-2.55, 2.88, 0.6, 5.8, 7.5],
          [2.55, 2.88, 0.6, 5.8, 7.5],
          [0.0, 2.92, 0.35, 6.2, 8.2],
          [1.6, 2.45, 2.1, 3.6, 6.5],
        ]
  for (const [x, y, z, intensity, distance] of poolDefs) {
    const light = new THREE.PointLight(poolColor, dark ? intensity * 0.82 : intensity, distance, 2)
    light.position.set(x, y, z)
    pools.push(light)
    root.add(light)
  }

  scene.add(root)
  const standeeDisplay = createStandeeDisplay(root, quality)
  standeeDisplay.update(standee)

  function setHoverHighlight(key: HoverHighlight | null): boolean {
    const shelfChanged = shelfControls.setHoverHighlight(key)
    const wallIntensity = key?.kind === 'wall' ? 0.06 : 0
    const wallChanged = paper.emissiveIntensity !== wallIntensity
    paper.emissiveIntensity = wallIntensity
    const standeeChanged = standeeDisplay.setHovered(key?.kind === 'standee')
    return shelfChanged || wallChanged || standeeChanged
  }

  function dispose() {
    standeeDisplay.dispose()
    shelfControls.dispose()
    root.removeFromParent()
    scene.environment = null
    envMap.dispose()
    map.dispose()
    paper.dispose()
    const geometries = new Set<THREE.BufferGeometry>()
    root.traverse(node => {
      if (node instanceof THREE.Mesh) geometries.add(node.geometry)
      if (node instanceof THREE.InstancedMesh) node.dispose()
    })
    geometries.forEach(geometry => geometry.dispose())
    key.dispose()
    pools.forEach(light => light.dispose())
    disposeSpill()
    palette.dispose()
    root.clear()
  }
  return {
    dispose,
    updateCatalog: palette.updateCatalog,
    updateFeaturedTitle: palette.updateFeaturedLabel,
    setHoverHighlight,
    updateStandee: standeeDisplay.update,
    updateExploreSort,
    standeeGroup: standeeDisplay.group,
    getStandeeBounds: standeeDisplay.getBounds,
    refreshWall: () => {
      map.needsUpdate = true
    },
  }
}
