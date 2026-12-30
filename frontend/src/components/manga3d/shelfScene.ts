import * as THREE from 'three'
import { createBackPanelTexture, createWoodShelfTextures } from './shelfTextures'
import type { StageMood } from './types'

/** 书本和层板共用同一条轨道，书底位于 y = 0，正向深度朝向读者。 */
export const ARC_RADIUS = 10.8
export const SHELF_FRONT = 1.38
const BACK = -1.32
const TOP = 3.42
const THICKNESS = 0.25
const GRAIN_LENGTH = 8

type ProfilePoint = [height: number, depth: number, shade: number]

// 沿横截面放样：前缘磨圆，下缘收口。颜色只烘焙接缝遮蔽，木纹按真实弧长展开。
const plank: ProfilePoint[] = [
  [0, BACK, 0.42],
  [0, BACK + 0.18, 0.74],
  [0, -0.2, 0.94],
  [0, SHELF_FRONT - 0.06, 1],
  [-0.004, SHELF_FRONT - 0.028, 1],
  [-0.014, SHELF_FRONT - 0.01, 1],
  [-0.035, SHELF_FRONT, 1],
  [-0.056, SHELF_FRONT, 0.97],
  [-THICKNESS + 0.04, SHELF_FRONT, 0.93],
  [-THICKNESS + 0.012, SHELF_FRONT - 0.007, 0.86],
  [-THICKNESS, SHELF_FRONT - 0.028, 0.72],
  [-THICKNESS, SHELF_FRONT - 0.06, 0.65],
  [-THICKNESS, BACK, 0.25],
]

// 顶板内侧和层板下方受天光较少，留出柔和的背板暗部而非叠加发光平面。
const panel: ProfilePoint[] = [
  [5, BACK, 0.86],
  [TOP + THICKNESS, BACK, 0.58],
  [TOP, BACK, 0.29],
  [TOP - 0.07, BACK, 0.46],
  [TOP - 0.32, BACK, 0.79],
  [TOP - 0.7, BACK, 0.9],
  [2.46, BACK, 0.8],
  [2.15, BACK, 0.62],
  [1.6, BACK, 0.56],
  [0.28, BACK, 0.44],
  [0, BACK, 0.25],
  [-THICKNESS, BACK, 0.15],
  [-0.55, BACK, 0.27],
  [-1.15, BACK, 0.48],
  [-3.8, BACK, 0.74],
]

function buildSurface(profile: ProfilePoint[], curved: boolean, isPanel = false) {
  const segments = curved ? 128 : 48
  const span = curved ? ARC_RADIUS * 2.85 : 48
  const positions: number[] = []
  const colors: number[] = []
  const uvs: number[] = []
  const indices: number[] = []
  let length = 0
  profile.forEach(([height, depth, shade], row) => {
    if (row) length += Math.hypot(height - profile[row - 1][0], depth - profile[row - 1][1])
    for (let i = 0; i <= segments; i++) {
      const track = span * (i / segments - 0.5)
      const angle = track / ARC_RADIUS
      const radius = ARC_RADIUS - depth
      const x = curved ? radius * Math.sin(angle) : track
      const z = curved ? ARC_RADIUS - radius * Math.cos(angle) : depth
      positions.push(x, height, z)
      uvs.push(track / (isPanel ? 4 : GRAIN_LENGTH), isPanel ? height / 4 : length / 3.5)
      // 固定在书柜左上方的漫射窗光，不跟随书本或鼠标游移。
      const light = shade * (0.71 + 0.29 * Math.exp(-(((x + 2.4 + height * 0.45) / 5) ** 2)))
      colors.push(light, light, light)
      if (row && i) {
        const end = positions.length / 3 - 1
        const start = end - segments - 2
        indices.push(start, end - 1, start + 1, start + 1, end - 1, end)
      }
    }
  })
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  return geometry
}

/** 直架与弧架只替换几何体；换木色时才重建纹理和材质。 */
export function createCabinet(mood: StageMood, curved: boolean, anisotropy: number) {
  const wood = createWoodShelfTextures(mood, anisotropy)
  const wall = createBackPanelTexture(mood, anisotropy)
  const surface = new THREE.MeshStandardMaterial({
    map: wood.map,
    bumpMap: wood.bumpMap,
    bumpScale: 0.014,
    roughness: 0.77,
    vertexColors: true,
  })
  const backing = new THREE.MeshStandardMaterial({ map: wall, roughness: 0.95, vertexColors: true })
  const group = new THREE.Group()
  const shelf = new THREE.Mesh(buildSurface(plank, curved), surface)
  const canopy = new THREE.Mesh(shelf.geometry, surface)
  canopy.position.y = TOP + THICKNESS
  const back = new THREE.Mesh(buildSurface(panel, curved, true), backing)
  shelf.castShadow = true
  shelf.receiveShadow = back.receiveShadow = true
  group.add(shelf, canopy, back)

  return {
    group,
    setCurved(next: boolean) {
      if (next === curved) return
      curved = next
      shelf.geometry.dispose()
      back.geometry.dispose()
      shelf.geometry = canopy.geometry = buildSurface(plank, curved)
      back.geometry = buildSurface(panel, curved, true)
    },
    scroll(distance: number) {
      wood.map.offset.x = wood.bumpMap.offset.x = (-distance / GRAIN_LENGTH) % 1
      wall.offset.x = (-distance / 4) % 1
    },
    dispose() {
      group.removeFromParent()
      shelf.geometry.dispose()
      back.geometry.dispose()
      surface.dispose()
      backing.dispose()
      wood.dispose()
      wall.dispose()
    },
  }
}

/** 中性窗光与室内漫反射；不使用彩色轮廓灯、聚光灯或高亮环境反射。 */
export function createDaylight(scene: THREE.Scene) {
  const sky = new THREE.HemisphereLight(0xfffefa, 0xded9d1)
  const windowLight = new THREE.DirectionalLight(0xfffcf6)
  windowLight.position.set(-5, 7, 9)
  windowLight.castShadow = true
  const shadow = windowLight.shadow
  shadow.mapSize.set(2048, 1024)
  Object.assign(shadow.camera, { left: -12, right: 12, top: 6, bottom: -6, near: 0.5, far: 30 })
  shadow.camera.updateProjectionMatrix()
  shadow.bias = -0.00025
  shadow.normalBias = 0.012
  shadow.radius = 4
  shadow.intensity = 0.8
  scene.add(sky, windowLight)
  return {
    setMood(mood: StageMood) {
      const light = mood === 'alabaster'
      scene.background = new THREE.Color(light ? 0xbab2a7 : 0x312e2c)
      sky.intensity = light ? 1.93 : 1.32
      windowLight.intensity = light ? 2.17 : 1.92
    },
    dispose() {
      shadow.dispose()
    },
  }
}
