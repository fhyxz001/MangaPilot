import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { EXPLORE_SORT_OPTIONS, resolveQuality, type ExploreSort, type Quality } from '../shelfState'
import { islandWaterfall, store, wallShelf } from './layout'
import type { HoverHighlight, StoreMaterials } from './materials'

/** 在家具局部坐标系中按材质合批，尺寸不同时仍共享单位立方体。 */
export function boxBatch(parent: THREE.Group, cube: THREE.BoxGeometry, shadows: boolean) {
  const batches = new Map<THREE.Material, THREE.Matrix4[]>()
  return {
    box(material: THREE.Material, w: number, h: number, d: number, x: number, y: number, z: number) {
      const matrices = batches.get(material) ?? []
      const matrix = new THREE.Matrix4().makeScale(w, h, d).setPosition(x, y, z)
      matrices.push(matrix)
      batches.set(material, matrices)
    },
    build() {
      for (const [material, matrices] of batches) {
        const mesh = new THREE.InstancedMesh(cube, material, matrices.length)
        matrices.forEach((matrix, index) => mesh.setMatrixAt(index, matrix))
        mesh.receiveShadow = shadows
        mesh.castShadow = shadows && !(material instanceof THREE.MeshBasicMaterial)
        parent.add(mesh)
      }
    },
  }
}

/**
 * 左右不对称双排五层钢架：
 * - 左侧（side = -1）：带亮黄顶箱、蓝色端板、前沿黄条、分区顶标牌与突出式通道插牌（已刮削馆藏）。
 * - 右侧（side = +1）：极简裸钢无标签货架（专门存放未刮削漫画）。
 */
function addWallShelves(
  root: THREE.Group,
  m: StoreMaterials,
  cube: THREE.BoxGeometry,
  shadows: boolean,
  hitMat: THREE.MeshBasicMaterial,
  extraGeos: THREE.BufferGeometry[],
) {
  const { start, bays, span, rows, pitch, base, depth, canopyBottom, canopyHeight } = wallShelf
  const length = bays * span
  const center = start + length / 2
  const rackTop = base + rows * pitch

  const stripGeo = new THREE.PlaneGeometry(span - 0.06, 0.044)
  const canopyGeo = new THREE.PlaneGeometry(length - 0.06, canopyHeight - 0.06)
  const bayHeaderGeo = new THREE.PlaneGeometry(span - 0.14, 0.092)
  const bayHeaderHitGeo = new THREE.PlaneGeometry(span - 0.08, 0.18)
  const aisleTabGeo = new THREE.PlaneGeometry(0.24, 0.14)
  const aisleTabHitGeo = new THREE.BoxGeometry(0.3, 0.22, 0.04)
  const rodGeo = new THREE.CylinderGeometry(0.011, 0.011, Math.max(0.1, store.height - (canopyBottom + canopyHeight)), 10)
  const flangeGeo = new THREE.CylinderGeometry(0.036, 0.036, 0.014, 14)
  const endcapGeo = new RoundedBoxGeometry(depth + 0.07, rackTop + 0.1, 0.036, shadows ? 2 : 1, 0.008)
  extraGeos.push(bayHeaderHitGeo, aisleTabHitGeo)

  for (const side of [-1, 1]) {
    const labeled = side < 0
    const shelves = new THREE.Group()
    shelves.name = labeled ? 'left-shelf' : 'right-shelf'
    shelves.userData.region = labeled ? 'leftShelf' : 'rightShelf'
    shelves.userData.shelfSide = labeled ? 'left' : 'right'
    root.add(shelves)
    const { box, build } = boxBatch(shelves, cube, shadows)

    const wallX = side * (store.width / 2)
    const x = side * (store.width / 2 - depth / 2)
    const frontX = side * (store.width / 2 - depth)
    const inwardYaw = (-side * Math.PI) / 2

    // 左侧采用高对比浅白背板，右侧采用偏灰工业裸钢背板
    box(labeled ? m.lining : m.liningPlain, 0.022, rackTop - base, length, wallX - side * 0.015, (rackTop + base) / 2, center)
    box(m.steelDark, depth - 0.045, base - 0.04, length, x + side * 0.018, (base - 0.04) / 2, center)
    box(labeled ? m.panel : m.steel, 0.016, base - 0.055, length - 0.04, frontX + side * 0.028, base / 2 + 0.004, center)
    box(m.metal, 0.01, 0.026, length, frontX + side * 0.022, 0.014, center)
    // 首层层板下的踢脚灯带，与地面溢光对应
    box(m.strip, 0.01, 0.008, length - 0.1, frontX + side * 0.01, base - 0.054, center)

    for (let i = 0; i <= bays; i++) {
      const z = start + i * span
      box(m.steelDark, 0.042, store.height, 0.05, frontX + side * 0.02, store.height / 2, z)
      box(m.steel, 0.01, store.height, 0.056, frontX - side * 0.002, store.height / 2, z)
      box(m.steelDark, depth, rackTop + 0.04, 0.028, wallX - side * (depth / 2), (rackTop + 0.04) / 2, z)
      for (let s = 0; s < 22; s++) {
        box(m.steelDark, 0.008, 0.036, 0.012, wallX - side * 0.03, base + 0.06 + s * 0.125, z + (i === bays ? -0.022 : 0.022))
      }
      if (labeled) {
        box(m.steel, depth + 0.085, 0.042, 0.038, wallX - side * ((depth + 0.085) / 2), canopyBottom - 0.018, z)
        const rod = new THREE.Mesh(rodGeo, m.metal)
        rod.position.set(wallX - side * (depth + 0.03), canopyBottom + canopyHeight + (store.height - (canopyBottom + canopyHeight)) / 2, z)
        shelves.add(rod)
        const flange = new THREE.Mesh(flangeGeo, m.steelDark)
        flange.position.set(rod.position.x, store.height - 0.008, z)
        shelves.add(flange)
      }
    }

    if (labeled) {
      // --- 左侧专属：亮黄背光顶箱灯箱 + 蓝色倒角端板 + 4 格分区顶标牌 + 通道垂直索引插牌 ---
      const canopyCenterX = wallX - side * (depth + 0.042)
      const canopyY = canopyBottom + canopyHeight / 2
      box(m.canopyFrame, 0.062, canopyHeight, length + 0.04, canopyCenterX + side * 0.032, canopyY, center)
      box(m.metal, 0.082, 0.026, length + 0.068, canopyCenterX + side * 0.03, canopyBottom + canopyHeight + 0.012, center)
      box(m.metal, 0.082, 0.026, length + 0.068, canopyCenterX + side * 0.03, canopyBottom - 0.012, center)
      for (const endZ of [start - 0.026, start + length + 0.026]) {
        box(m.metal, 0.082, canopyHeight + 0.05, 0.022, canopyCenterX + side * 0.03, canopyY, endZ)
      }
      box(m.steelDark, depth + 0.095, 0.028, length + 0.06, wallX - side * ((depth + 0.095) / 2), canopyBottom + canopyHeight + 0.024, center)
      box(m.steelDark, depth + 0.095, 0.026, length + 0.06, wallX - side * ((depth + 0.095) / 2), canopyBottom - 0.024, center)
      box(m.strip, depth - 0.1, 0.014, length - 0.1, x - side * 0.02, rackTop - 0.008, center)

      const signMesh = new THREE.Mesh(canopyGeo, m.canopyLeft)
      signMesh.position.set(canopyCenterX - side * 0.002, canopyY, center)
      signMesh.rotation.y = inwardYaw
      signMesh.userData.canopyLeft = true
      shelves.add(signMesh)

      for (const endZ of [start - 0.018, start + length + 0.018]) {
        const cap = new THREE.Mesh(endcapGeo, m.endcapBlue)
        cap.position.set(wallX - side * ((depth + 0.07) / 2), (rackTop + 0.1) / 2, endZ)
        cap.castShadow = cap.receiveShadow = shadows
        shelves.add(cap)
        box(m.metal, 0.014, rackTop + 0.11, 0.044, wallX - side * (depth + 0.074), (rackTop + 0.1) / 2, endZ)
        box(m.metal, depth + 0.08, 0.016, 0.044, wallX - side * ((depth + 0.07) / 2), rackTop + 0.106, endZ)
      }

      // 每格顶部横置分区标牌 + 立柱垂直伸出通道索引插牌（Aisle Tab）+ 放大隐形拾取热区
      for (let bay = 0; bay < bays; bay++) {
        const bz = start + (bay + 0.5) * span
        box(m.steelDark, 0.02, 0.104, span - 0.11, frontX + 0.014, rackTop - 0.056, bz)
        box(m.metal, 0.014, 0.008, span - 0.1, frontX + 0.022, rackTop - 0.004, bz)
        box(m.metal, 0.014, 0.008, span - 0.1, frontX + 0.022, rackTop - 0.108, bz)
        const header = new THREE.Mesh(bayHeaderGeo, m.bayHeaders[bay])
        header.position.set(frontX + 0.025, rackTop - 0.056, bz)
        header.rotation.y = inwardYaw
        header.userData.bayIndex = bay
        shelves.add(header)

        const headerHit = new THREE.Mesh(bayHeaderHitGeo, hitMat)
        headerHit.position.set(frontX + 0.032, rackTop - 0.056, bz)
        headerHit.rotation.y = inwardYaw
        headerHit.userData.bayIndex = bay
        shelves.add(headerHit)

        // 立柱伸出的双面通道分类插牌（位于视线高度 y=2.08m）
        const postZ = start + bay * span + 0.04
        box(m.metal, 0.042, 0.018, 0.022, frontX + 0.02, 2.08, postZ)
        box(m.steelDark, 0.25, 0.15, 0.01, frontX + 0.14, 2.08, postZ)
        const tab = new THREE.Mesh(aisleTabGeo, m.aisleTabs[bay])
        tab.position.set(frontX + 0.14, 2.08, postZ + 0.007)
        tab.userData.bayIndex = bay
        shelves.add(tab)
        const tabBack = new THREE.Mesh(aisleTabGeo, m.aisleTabs[bay])
        tabBack.position.set(frontX + 0.14, 2.08, postZ - 0.007)
        tabBack.rotation.y = Math.PI
        tabBack.userData.bayIndex = bay
        shelves.add(tabBack)

        const tabHit = new THREE.Mesh(aisleTabHitGeo, hitMat)
        tabHit.position.set(frontX + 0.15, 2.08, postZ)
        tabHit.userData.bayIndex = bay
        shelves.add(tabHit)
      }
    } else {
      // --- 右侧专属（未刮削漫画）：无顶箱灯箱、无蓝端板、无任何标签，仅保留极简裸钢框架与基础顶梁 ---
      box(m.steelDark, depth + 0.02, 0.04, length + 0.04, x, rackTop + 0.02, center)
      box(m.metal, 0.014, 0.016, length + 0.04, frontX - 0.002, rackTop + 0.02, center)
      box(m.strip, 0.014, 0.008, length - 0.12, frontX + 0.06, rackTop - 0.008, center)
    }

    for (let row = 0; row <= rows; row++) {
      const y = base + row * pitch
      box(m.steel, depth + 0.012, 0.022, length + 0.016, x, y - 0.011, center)
      if (row > 0 && row < rows) {
        for (let i = 0; i <= bays; i++) {
          const z = start + i * span
          box(m.steel, depth - 0.08, 0.068, 0.014, wallX - side * ((depth - 0.04) / 2), y - 0.052, z + (i === bays ? -0.02 : 0.02))
        }
      }
      if (row > 0) {
        box(m.strip, 0.014, 0.008, length - 0.08, frontX + side * 0.045, y - 0.025, center)
      }
      if (row < rows) {
        if (labeled) {
          // 左侧：C 型双唇银色卡槽 + 亮黄专题标条
          box(m.steelDark, 0.018, 0.052, length, frontX - side * 0.006, y - 0.022, center)
          box(m.metal, 0.012, 0.007, length, frontX - side * 0.015, y + 0.002, center)
          box(m.metal, 0.012, 0.007, length, frontX - side * 0.015, y - 0.046, center)
          const stripMat = m.edgeStrips[row % m.edgeStrips.length]
          for (let bay = 0; bay < bays; bay++) {
            const edgeSign = new THREE.Mesh(stripGeo, stripMat)
            edgeSign.position.set(frontX - side * 0.016, y - 0.022, start + (bay + 0.5) * span)
            edgeSign.rotation.y = inwardYaw
            edgeSign.receiveShadow = shadows
            shelves.add(edgeSign)
          }
        } else {
          // 右侧：裸钢前沿压边，不做任何标条或标签
          box(m.steelDark, 0.016, 0.036, length, frontX - side * 0.004, y - 0.018, center)
          box(m.metal, 0.008, 0.008, length, frontX - side * 0.012, y - 0.002, center)
        }
      }
    }
    build()
  }
}

// 哑光灰钢花盆（带卷边唇口与深色种植土）+ 多片有机弧度植物叶片
function addPlanter(root: THREE.Group, m: StoreMaterials, shadows: boolean) {
  const px = -3.12
  const pz = store.backZ + 0.52
  const potGeo = new THREE.LatheGeometry(
    [
      new THREE.Vector2(0, 0),
      new THREE.Vector2(0.15, 0),
      new THREE.Vector2(0.205, 0.34),
      new THREE.Vector2(0.222, 0.365),
      new THREE.Vector2(0.222, 0.388),
      new THREE.Vector2(0.194, 0.388),
      new THREE.Vector2(0.184, 0.335),
      new THREE.Vector2(0, 0.335),
    ],
    24,
  )
  const pot = new THREE.Mesh(potGeo, m.steel)
  pot.position.set(px, 0, pz)
  pot.castShadow = pot.receiveShadow = shadows
  root.add(pot)

  const soil = new THREE.Mesh(new THREE.CylinderGeometry(0.184, 0.184, 0.016, 20), m.soil)
  soil.position.set(px, 0.34, pz)
  soil.receiveShadow = shadows
  root.add(soil)

  const leafGeo = new THREE.PlaneGeometry(0.09, 0.42, 2, 6)
  const pos = leafGeo.attributes.position
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i)
    const y = pos.getY(i) + 0.21
    const t = y / 0.42
    const taper = Math.sin(t * Math.PI) * 1.15
    pos.setXYZ(i, x * taper, y, t * t * 0.14 - Math.abs(x) * 0.22)
  }
  leafGeo.computeVertexNormals()
  const leafMat = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    roughness: 0.62,
    metalness: 0.0,
    side: THREE.DoubleSide,
  })
  const foliage = new THREE.InstancedMesh(leafGeo, leafMat, 16)
  foliage.position.set(px, 0.335, pz)
  foliage.castShadow = shadows
  const transform = new THREE.Object3D()
  const shades = [0x2a5640, 0x45734d, 0x356246, 0x5d8552]
  for (let i = 0; i < foliage.count; i++) {
    const layer = i % 4
    transform.rotation.set(0.24 + layer * 0.2, i * 2.39, (i % 2 ? 1 : -1) * 0.08, 'YXZ')
    transform.scale.set(0.85 + layer * 0.1, 0.96 - layer * 0.09, 1)
    transform.updateMatrix()
    foliage.setMatrixAt(i, transform.matrix)
    foliage.setColorAt(i, new THREE.Color(shades[i % shades.length]))
  }
  root.add(foliage)
  return () => leafMat.dispose()
}

/** 01 阶梯式倾斜平铺钢架台（含底部实体排序按键台）+ 02 继续阅读/个人精选立式钢架端台。 */
export function addShelves(
  root: THREE.Group,
  m: StoreMaterials,
  quality: Quality,
  cube: THREE.BoxGeometry,
  setMaterialHover?: (target: HoverHighlight | null) => boolean,
) {
  const shadows = resolveQuality(quality) !== 'low'
  const hitMat = new THREE.MeshBasicMaterial({ visible: false })
  const extraGeos: THREE.BufferGeometry[] = []
  addWallShelves(root, m, cube, shadows, hitMat, extraGeos)
  const disposeLeaves = addPlanter(root, m, shadows)
  const { island, featured } = store
  const tag = new THREE.PlaneGeometry(0.92, 0.155)
  const featuredTagHitGeo = new THREE.PlaneGeometry(1.06, 0.25)
  const islandTagGeo = new THREE.PlaneGeometry(0.86, 0.118)
  extraGeos.push(featuredTagHitGeo)
  const bevel = shadows ? 2 : 1
  const sortButtons: Array<{ mesh: THREE.Mesh; value: ExploreSort }> = []

  // --- 01 漫画推荐：三层前倾阶梯钢架 + 下方物理实体排序按键控制台 ---
  {
    const { width: w, depth: d, x, z } = island
    const group = new THREE.Group()
    group.userData.region = 'island'
    group.position.set(x, 0, z)
    root.add(group)
    const { box, build } = boxBatch(group, cube, shadows)
    box(m.steelDark, w - 0.14, 0.072, d - 0.16, 0, 0.044, 0)
    for (const fx of [-w / 2 + 0.16, w / 2 - 0.16]) {
      for (const fz of [-d / 2 + 0.16, d / 2 - 0.16]) {
        box(m.metal, 0.052, 0.016, 0.052, fx, 0.008, fz)
      }
    }
    box(m.panel, w - 0.04, 0.26, d - 0.08, 0, 0.21, 0)
    box(m.steel, w, 0.92, 0.032, 0, 0.46, -d / 2 + 0.016)
    box(m.panel, w - 0.06, 0.48, 0.024, 0, 0.5, -0.31)
    box(m.panel, w - 0.06, 0.32, 0.024, 0, 0.4, 0.31)
    box(m.steelDark, w - 0.02, 0.24, 0.038, 0, 0.215, d / 2 - 0.012)
    box(m.metal, w - 0.02, 0.014, 0.048, 0, 0.338, d / 2 - 0.01)
    box(m.strip, w - 0.22, 0.009, 0.012, 0, 0.048, d / 2 - 0.01)

    const sign = new THREE.Mesh(islandTagGeo, m.islandTag)
    sign.position.set(0, 0.268, d / 2 + 0.01)
    sign.userData.region = 'island'
    group.add(sign)
    build()

    // 下方斜面实体切换排序控制台（拉丝铝外框 + 炭黑底槽 + 7 个圆角实体按键 + 放大隐形触控热区）
    const consoleGroup = new THREE.Group()
    consoleGroup.position.set(0, 0.132, d / 2 + 0.044)
    consoleGroup.rotation.x = -0.38
    group.add(consoleGroup)

    const consoleW = w - 0.14
    const consoleH = 0.126
    const housing = new THREE.Mesh(
      new RoundedBoxGeometry(consoleW, consoleH, 0.052, bevel, 0.008),
      m.steelDark,
    )
    housing.castShadow = housing.receiveShadow = shadows
    consoleGroup.add(housing)
    const bezelTop = new THREE.Mesh(new THREE.BoxGeometry(consoleW + 0.012, 0.012, 0.06), m.metal)
    bezelTop.position.set(0, consoleH / 2 + 0.003, 0.004)
    consoleGroup.add(bezelTop)
    const bezelBot = new THREE.Mesh(new THREE.BoxGeometry(consoleW + 0.012, 0.012, 0.06), m.metal)
    bezelBot.position.set(0, -consoleH / 2 - 0.003, 0.004)
    consoleGroup.add(bezelBot)

    const count = EXPLORE_SORT_OPTIONS.length
    const gap = 0.02
    const keyW = (consoleW - 0.08 - gap * (count - 1)) / count
    const keyH = 0.088
    const keyGeo = new RoundedBoxGeometry(keyW, keyH, 0.024, bevel, 0.005)
    const faceGeo = new THREE.PlaneGeometry(keyW - 0.008, keyH - 0.008)
    const sortKeyHitGeo = new THREE.PlaneGeometry(keyW + gap * 0.72, keyH + 0.072)
    extraGeos.push(sortKeyHitGeo)

    EXPLORE_SORT_OPTIONS.forEach((opt, i) => {
      const kx = (i - (count - 1) / 2) * (keyW + gap)
      const cap = new THREE.Group()
      cap.position.set(kx, 0, 0.024)
      const body = new THREE.Mesh(keyGeo, m.steel)
      body.castShadow = body.receiveShadow = shadows
      body.userData.exploreSort = opt.value
      const face = new THREE.Mesh(faceGeo, m.sortKeys[i])
      face.position.set(0, 0, 0.013)
      face.userData.exploreSort = opt.value
      const hitPad = new THREE.Mesh(sortKeyHitGeo, hitMat)
      hitPad.position.set(0, 0, 0.016)
      hitPad.userData.exploreSort = opt.value
      cap.add(body, face, hitPad)
      consoleGroup.add(cap)
      sortButtons.push({ mesh: body, value: opt.value })
    })

    const sideGeo = new RoundedBoxGeometry(0.034, 0.88, d, bevel, 0.007)
    for (const sx of [-1, 1]) {
      const wing = new THREE.Mesh(sideGeo, m.endcapBlue)
      wing.position.set(sx * (w / 2 - 0.017), 0.44, 0)
      wing.castShadow = wing.receiveShadow = shadows
      group.add(wing)
      const trim = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.016, d + 0.01), m.metal)
      trim.position.set(sx * (w / 2 - 0.017), 0.884, 0)
      group.add(trim)
    }

    const deckGeo = new RoundedBoxGeometry(w - 0.064, 0.026, islandWaterfall.tierDepth, bevel, 0.006)
    const lipGeo = new RoundedBoxGeometry(w - 0.064, 0.034, 0.018, bevel, 0.004)
    for (const tier of islandWaterfall.tiers) {
      const deck = new THREE.Mesh(deckGeo, m.panel)
      deck.position.set(0, tier.y - 0.012, tier.zOffset)
      deck.rotation.x = islandWaterfall.tiltX
      deck.castShadow = deck.receiveShadow = shadows
      group.add(deck)
      const lip = new THREE.Mesh(lipGeo, m.metal)
      const lipZ = tier.zOffset + (islandWaterfall.tierDepth / 2) * Math.cos(islandWaterfall.tiltX)
      const lipY = tier.y - (islandWaterfall.tierDepth / 2) * Math.sin(islandWaterfall.tiltX) + 0.006
      lip.position.set(0, lipY, lipZ)
      lip.rotation.x = islandWaterfall.tiltX
      lip.castShadow = lip.receiveShadow = shadows
      group.add(lip)
    }
  }

  // --- 02 继续阅读 / 个人精选：日系紧凑立式钢架专题端台（铭牌支持点击切换模式） ---
  {
    const { width: w, depth: d, height: h, x, z } = featured
    const group = new THREE.Group()
    group.userData.region = 'featured'
    group.position.set(x, 0, z)
    root.add(group)
    const { box, build } = boxBatch(group, cube, shadows)
    box(m.steelDark, w - 0.14, 0.072, d - 0.14, 0, 0.044, 0)
    box(m.metal, w - 0.12, 0.018, 0.012, 0, 0.018, d / 2 - 0.068)
    box(m.strip, w - 0.22, 0.009, 0.012, 0, 0.074, d / 2 - 0.056)
    for (const fx of [-w / 2 + 0.16, w / 2 - 0.16]) {
      for (const fz of [-d / 2 + 0.12, d / 2 - 0.12]) {
        box(m.metal, 0.048, 0.016, 0.048, fx, 0.008, fz)
      }
    }
    box(m.panel, w - 0.064, h - 0.11, d - 0.08, 0, (h - 0.11) / 2 + 0.082, 0)
    for (const sx of [-w / 4, 0, w / 4]) {
      box(m.steelDark, 0.008, h - 0.16, 0.012, sx, h * 0.5, d / 2 - 0.036)
    }
    box(m.lining, w - 0.07, 0.56, 0.022, 0, h + 0.28, -0.09)
    box(m.canopyFrame, w, 0.078, 0.062, 0, h + 0.58, -0.07)
    box(m.metal, w + 0.012, 0.016, 0.072, 0, h + 0.624, -0.07)
    box(m.metal, w + 0.012, 0.016, 0.072, 0, h + 0.538, -0.07)
    box(m.strip, w - 0.14, 0.012, 0.02, 0, h + 0.525, -0.018)
    box(m.canopyFrame, w - 0.02, 0.044, 0.018, 0, h - 0.032, d / 2 + 0.012)
    box(m.metal, w - 0.014, 0.008, 0.024, 0, h - 0.008, d / 2 + 0.013)
    box(m.metal, w - 0.014, 0.008, 0.024, 0, h - 0.056, d / 2 + 0.013)
    box(m.steelDark, w - 0.04, 0.185, 0.03, 0, h * 0.5, d / 2 - 0.03)
    box(m.metal, w - 0.08, 0.02, 0.016, 0, h + 0.01, 0.16)
    for (let i = 1; i < 6; i++) {
      const dx = (i - 3) * (w / 6)
      box(m.metal, 0.006, 0.16, 0.08, dx, h + 0.08, -0.04)
    }

    const sign = new THREE.Mesh(tag, m.featuredTag)
    sign.position.set(0, h * 0.5, d / 2 - 0.01)
    sign.userData.featuredToggle = true
    group.add(sign)

    const signHit = new THREE.Mesh(featuredTagHitGeo, hitMat)
    signHit.position.set(0, h * 0.5, d / 2 - 0.006)
    signHit.userData.featuredToggle = true
    group.add(signHit)
    build()

    const wingGeo = new RoundedBoxGeometry(0.036, 1.48, d, bevel, 0.007)
    for (const sx of [-1, 1]) {
      const wing = new THREE.Mesh(wingGeo, m.steelDark)
      wing.position.set(sx * (w / 2 - 0.018), 0.74, 0)
      wing.castShadow = wing.receiveShadow = shadows
      group.add(wing)
      const cap = new THREE.Mesh(new THREE.BoxGeometry(0.042, 0.016, d + 0.008), m.metal)
      cap.position.set(sx * (w / 2 - 0.018), 1.486, 0)
      group.add(cap)
    }
    const deck = new THREE.Mesh(new RoundedBoxGeometry(w - 0.02, 0.032, d + 0.02, bevel, 0.006), m.featured)
    deck.position.set(0, h - 0.015, 0.01)
    deck.castShadow = deck.receiveShadow = shadows
    group.add(deck)
  }

  return {
    dispose() {
      disposeLeaves()
      hitMat.dispose()
      extraGeos.forEach(g => g.dispose())
    },
    setActiveSort(sort: ExploreSort) {
      for (const { mesh, value } of sortButtons) {
        const cap = mesh.parent
        if (cap) cap.position.z = value === sort ? 0.034 : 0.022
      }
    },
    setHoverHighlight(target: HoverHighlight | null): boolean {
      return setMaterialHover ? setMaterialHover(target) : false
    },
  }
}
