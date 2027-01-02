import * as THREE from 'three'
import type { StoreFinish } from './shelfState'
import { stageLighting } from './stageLighting'
import { createBackPanelTexture, createBrassTexture, createWoodShelfTextures } from './shelfTextures'
import type { StageMood } from './types'

/** 书本和层板共用同一条轨道，书底位于 y = 0，正向深度朝向读者。 */
export const ARC_RADIUS = 10.8
export const SHELF_FRONT = 1.38
const BACK = -1.32
const TOP = 3.42
const THICKNESS = 0.25
const GRAIN_LENGTH = 8

type ProfilePoint = [height: number, depth: number, shade: number]

// 下层板截面：顶面平整承书，前缘磨圆，底缘收暗。颜色仅烘焙接缝遮蔽。
const plank: ProfilePoint[] = [
  [0, BACK, 0.48],
  [0, BACK + 0.18, 0.78],
  [0, -0.2, 0.96],
  [0, SHELF_FRONT - 0.06, 1],
  [-0.004, SHELF_FRONT - 0.028, 1],
  [-0.014, SHELF_FRONT - 0.01, 1],
  [-0.035, SHELF_FRONT, 1],
  [-0.056, SHELF_FRONT, 0.97],
  [-THICKNESS + 0.04, SHELF_FRONT, 0.93],
  [-THICKNESS + 0.012, SHELF_FRONT - 0.007, 0.85],
  [-THICKNESS, SHELF_FRONT - 0.028, 0.72],
  [-THICKNESS, SHELF_FRONT - 0.06, 0.64],
  [-THICKNESS, BACK, 0.28],
]

// 独立顶板截面：底面内侧靠近灯槽略亮，前缘朝上倒角收口，不再复用下层板几何体。
const canopyPlank: ProfilePoint[] = [
  [THICKNESS, BACK, 0.46],
  [THICKNESS, SHELF_FRONT - 0.05, 0.82],
  [THICKNESS - 0.014, SHELF_FRONT - 0.012, 0.92],
  [THICKNESS - 0.04, SHELF_FRONT, 0.96],
  [0.05, SHELF_FRONT, 0.9],
  [0.016, SHELF_FRONT - 0.008, 0.78],
  [0, SHELF_FRONT - 0.032, 0.68],
  [0, 0.15, 0.72],
  [0, BACK + 0.45, 0.88],
  [0, BACK + 0.12, 0.94],
  [0, BACK, 0.7],
]

// 极细拉丝黄铜收口线，嵌在层板前沿中下部，克制体现建筑家具质感。
const trimProfile: ProfilePoint[] = [
  [-0.105, SHELF_FRONT + 0.003, 1],
  [-0.108, SHELF_FRONT + 0.009, 1],
  [-0.124, SHELF_FRONT + 0.009, 0.92],
  [-0.127, SHELF_FRONT + 0.003, 0.82],
]

// 顶板内缘隐蔽暖白灯槽亚克力条。
const lightStripProfile: ProfilePoint[] = [
  [TOP - 0.002, BACK + 0.26, 1],
  [TOP - 0.002, BACK + 0.12, 1],
]

// 背墙护墙板：顶板下方烘焙柔和洗墙光带（夜间增强氛围，零额外实时阴影灯开销）。
const panel: ProfilePoint[] = [
  [5, BACK, 0.84],
  [TOP + THICKNESS, BACK, 0.56],
  [TOP, BACK, 0.78],
  [TOP - 0.09, BACK, 1.0],
  [TOP - 0.36, BACK, 0.97],
  [TOP - 0.78, BACK, 0.88],
  [2.18, BACK, 0.74],
  [1.42, BACK, 0.64],
  [0.36, BACK, 0.52],
  [0, BACK, 0.34],
  [-THICKNESS, BACK, 0.2],
  [-0.55, BACK, 0.32],
  [-1.25, BACK, 0.5],
  [-3.8, BACK, 0.72],
]

function buildSurface(profile: ProfilePoint[], mode: 'wood' | 'panel' | 'trim', washBoost = 0) {
  // 两端沿切线延伸，保留直架的超宽视野；两种形状共享拓扑和纹理坐标。
  const segments = 160
  const span = 48
  const positions: number[] = []
  const bent: number[] = []
  const colors: number[] = []
  const uvs: number[] = []
  const indices: number[] = []
  let length = 0
  profile.forEach(([height, depth, shade], row) => {
    if (row) length += Math.hypot(height - profile[row - 1][0], depth - profile[row - 1][1])
    for (let i = 0; i <= segments; i++) {
      const track = span * (i / segments - 0.5)
      const angle = THREE.MathUtils.clamp(track / ARC_RADIUS, -1.425, 1.425)
      const tail = track - angle * ARC_RADIUS
      const radius = ARC_RADIUS - depth
      const x = radius * Math.sin(angle) + tail * Math.cos(angle)
      const z = ARC_RADIUS - radius * Math.cos(angle) + tail * Math.sin(angle)
      bent.push(x, height, z)
      positions.push(track, height, depth)
      if (mode === 'panel') {
        uvs.push(track / 4, height / 4)
      } else if (mode === 'trim') {
        uvs.push(track / 2, length / 0.2)
      } else {
        uvs.push(track / GRAIN_LENGTH, length / 3.5)
      }
      // 固定在书柜左上方的柔和建筑窗光 + 夜间背板顶部暖白洗墙提亮
      const windowFalloff = 0.76 + 0.24 * Math.exp(-(((x + 2.4 + height * 0.45) / 5.4) ** 2))
      const wash =
        mode === 'panel' && washBoost > 0 ? washBoost * Math.exp(-(((height - (TOP - 0.26)) / 0.72) ** 2)) : 0
      const baseLight = shade * windowFalloff
      colors.push(
        Math.min(1.12, baseLight + wash * 1.06),
        Math.min(1.08, baseLight + wash * 0.94),
        Math.min(1.02, baseLight + wash * 0.78),
      )
      if (row && i) {
        const end = positions.length / 3 - 1
        const start = end - segments - 2
        indices.push(start, end - 1, start + 1, start + 1, end - 1, end)
      }
    }
  })
  const geometry = new THREE.BufferGeometry()
  geometry.setIndex(indices)
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(bent, 3))
  geometry.computeVertexNormals()
  geometry.morphAttributes.position = [geometry.getAttribute('position')]
  geometry.morphAttributes.normal = [geometry.getAttribute('normal')]
  geometry.deleteAttribute('normal')
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
  geometry.computeVertexNormals()
  return geometry
}

/** 直架与弧架在 GPU 上连续变形；切换木色时重建材质并复用画布缓存。 */
export function createCabinet(mood: StageMood, curved: boolean, anisotropy: number, finish?: StoreFinish) {
  const light = mood !== 'obsidian'
  const profile = stageLighting(mood)
  const wood = createWoodShelfTextures(mood, anisotropy, finish)
  const wall = createBackPanelTexture(mood, anisotropy)
  const brass = createBrassTexture(mood, anisotropy)
  const washBoost = profile.wash

  const surface = new THREE.MeshStandardMaterial({
    map: wood.map,
    bumpMap: wood.bumpMap,
    bumpScale: 0.013,
    roughnessMap: wood.roughnessMap,
    roughness: 1.0,
    metalness: 0.0,
    envMapIntensity: light ? 0.28 : 0.34,
    vertexColors: true,
  })
  const backing = new THREE.MeshStandardMaterial({
    map: wall,
    roughness: 0.96,
    metalness: 0.0,
    envMapIntensity: 0.08,
    vertexColors: true,
  })
  const trimMat = new THREE.MeshStandardMaterial({
    map: brass,
    roughness: light ? 0.36 : 0.42,
    metalness: 0.84,
    envMapIntensity: light ? 0.72 : 0.65,
    vertexColors: true,
  })
  const stripMat = new THREE.MeshStandardMaterial({
    color: profile.strip,
    emissive: new THREE.Color(profile.strip),
    emissiveIntensity: light ? 0.24 : 0.78,
    roughness: 0.4,
    side: THREE.DoubleSide,
  })

  const group = new THREE.Group()
  const shelf = new THREE.Mesh(buildSurface(plank, 'wood'), surface)
  const canopy = new THREE.Mesh(buildSurface(canopyPlank, 'wood'), surface)
  canopy.position.y = TOP
  const trim = new THREE.Mesh(buildSurface(trimProfile, 'trim'), trimMat)
  const canopyTrim = new THREE.Mesh(trim.geometry, trimMat)
  canopyTrim.position.y = TOP + THICKNESS + 0.105 - 0.12
  const lightStrip = new THREE.Mesh(buildSurface(lightStripProfile, 'trim'), stripMat)
  const back = new THREE.Mesh(buildSurface(panel, 'panel', washBoost), backing)

  shelf.castShadow = true
  shelf.receiveShadow = back.receiveShadow = canopy.receiveShadow = true
  const pieces = [shelf, canopy, trim, canopyTrim, lightStrip, back]
  group.add(...pieces)
  function setCurve(amount: number) {
    for (const piece of pieces) piece.morphTargetInfluences![0] = amount
  }
  setCurve(curved ? 1 : 0)

  return {
    group,
    setCurve,
    scroll(distance: number) {
      const woodOffset = (-distance / GRAIN_LENGTH) % 1
      wood.map.offset.x = wood.bumpMap.offset.x = wood.roughnessMap.offset.x = woodOffset
      wall.offset.x = (-distance / 4) % 1
      brass.offset.x = (-distance / 2) % 1
    },
    dispose() {
      group.removeFromParent()
      shelf.geometry.dispose()
      canopy.geometry.dispose()
      trim.geometry.dispose()
      lightStrip.geometry.dispose()
      back.geometry.dispose()
      surface.dispose()
      backing.dispose()
      trimMat.dispose()
      stripMat.dispose()
      wood.dispose()
      wall.dispose()
      brass.dispose()
    },
  }
}

/** 创建极简 L 型拉丝铜书挡，仅在小书库非循环模式下收束左右两端书籍。 */
export function createBookendPair(mood: StageMood, anisotropy: number) {
  const light = mood !== 'obsidian'
  const brass = createBrassTexture(mood, anisotropy)
  const mat = new THREE.MeshStandardMaterial({
    map: brass,
    roughness: light ? 0.34 : 0.4,
    metalness: 0.84,
    envMapIntensity: light ? 0.78 : 0.7,
  })
  const plateGeom = new THREE.BoxGeometry(0.06, 1.32, 0.78)
  const baseGeom = new THREE.BoxGeometry(0.46, 0.04, 0.78)
  const braceGeom = new THREE.BoxGeometry(0.18, 0.14, 0.04)

  const makeOne = (dir: 1 | -1) => {
    const g = new THREE.Group()
    const plate = new THREE.Mesh(plateGeom, mat)
    plate.position.set(dir * 0.03, 0.66, 0)
    const base = new THREE.Mesh(baseGeom, mat)
    base.position.set(dir * -0.19, 0.02, 0)
    const braceA = new THREE.Mesh(braceGeom, mat)
    braceA.position.set(dir * -0.06, 0.09, 0.37)
    const braceB = new THREE.Mesh(braceGeom, mat)
    braceB.position.set(dir * -0.06, 0.09, -0.37)
    plate.castShadow = base.castShadow = true
    plate.receiveShadow = base.receiveShadow = true
    g.add(plate, base, braceA, braceB)
    return g
  }

  const left = makeOne(-1)
  const right = makeOne(1)

  return {
    left,
    right,
    dispose() {
      left.removeFromParent()
      right.removeFromParent()
      plateGeom.dispose()
      baseGeom.dispose()
      braceGeom.dispose()
      mat.dispose()
      brass.dispose()
    },
  }
}

/** 程序化中性室内软箱环境贴图（零外部 HDR 资源），为倒角木缘、书脊和拉丝铜提供克制反光。 */
export function createRoomEnvMap(renderer: THREE.WebGLRenderer, mood: StageMood) {
  const light = mood !== 'obsidian'
  const profile = stageLighting(mood)
  const pmrem = new THREE.PMREMGenerator(renderer)
  pmrem.compileEquirectangularShader()

  const envScene = new THREE.Scene()
  envScene.background = new THREE.Color(profile.backdrop)

  const makePanel = (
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
    return () => {
      geom.dispose()
      mat.dispose()
    }
  }

  const cleaners = [
    // 左前主软窗光
    makePanel(12, 9, profile.sun, light ? 2.4 : 1.75, [-8, 4.5, 8], [0, 1, 0]),
    // 右侧柔和反光板
    makePanel(10, 7, light ? 0xefe9df : 0x6f655c, light ? 1.15 : 0.85, [9, 3, 6], [0, 1, 0]),
    // 顶部灯槽漫反射
    makePanel(14, 5, profile.strip, light ? 1.45 : 1.35, [0, 9, 1], [0, 0, 0]),
    // 地面木色微弱反射
    makePanel(16, 12, light ? 0xc3ad8f : 0x3b2c23, 0.75, [0, -5, 2], [0, 1, 0]),
  ]

  const target = pmrem.fromScene(envScene, 0.04)
  cleaners.forEach(fn => fn())
  pmrem.dispose()
  return {
    texture: target.texture,
    dispose() {
      target.dispose()
    },
  }
}

/** 中性自然窗光与室内漫反射；配合 NeutralToneMapping 忠实还原真实封面色彩。 */
export function createDaylight(scene: THREE.Scene) {
  const sky = new THREE.HemisphereLight(0xfefcf8, 0xd8ccb8)
  const windowLight = new THREE.DirectionalLight(0xfffaf0)
  windowLight.position.set(-5.5, 7.2, 8.8)
  windowLight.castShadow = true
  const shadow = windowLight.shadow
  shadow.mapSize.set(2048, 1024)
  Object.assign(shadow.camera, { left: -12, right: 12, top: 6, bottom: -6, near: 0.5, far: 30 })
  shadow.camera.updateProjectionMatrix()
  shadow.bias = -0.00025
  shadow.normalBias = 0.012
  shadow.radius = 4.5
  shadow.intensity = 0.72
  scene.add(sky, windowLight)
  return {
    setMood(mood: StageMood, renderer?: THREE.WebGLRenderer) {
      const p = stageLighting(mood)
      scene.background = new THREE.Color(p.backdrop)
      sky.color.setHex(p.sky)
      sky.groundColor.setHex(p.ground)
      sky.intensity = p.shelfFill
      windowLight.color.setHex(p.sun)
      windowLight.position.set(-5.5, mood === 'afternoon' ? 4.6 : 7.2, 8.8)
      windowLight.intensity = p.shelfKey
      shadow.intensity = p.shelfShadow
      if (renderer) renderer.toneMappingExposure = mood === 'obsidian' ? 0.96 : 1
    },
    dispose() {
      shadow.dispose()
    },
  }
}
