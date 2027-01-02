import * as THREE from 'three'
import { EXPLORE_SORT_OPTIONS, resolveQuality, type ExploreSort, type Quality, type StoreFinish } from '../shelfState'
import {
  islandWaterfall,
  partitionStoreBooks,
  store,
  wallShelf,
  type BayOptions,
  type BookSlot,
  type DisplayRegion,
} from './layout'
import type { StageMood } from '../types'

function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function makeCanvas(width: number, height: number, draw: (ctx: CanvasRenderingContext2D) => void) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  draw(canvas.getContext('2d')!)
  return canvas
}

function textureFromCanvas(canvas: HTMLCanvasElement, color = true) {
  const map = new THREE.CanvasTexture(canvas)
  if (color) map.colorSpace = THREE.SRGBColorSpace
  return map
}

/** 店内招牌统一使用系统中文黑体，避免各平台 sans-serif 回退到字重偏细的字体。 */
const SIGN_FONT = '"PingFang SC", "Hiragino Sans", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif'

/** 缓存静态程序化 PBR 离屏画布，避免每次重开现代书店或切换场景时重复绘制数万次噪点。 */
const staticCanvasCache = new Map<string, HTMLCanvasElement>()
function cachedPaint(
  key: string,
  width: number,
  height: number,
  draw: (ctx: CanvasRenderingContext2D) => void,
  color = true,
) {
  let canvas = staticCanvasCache.get(key)
  if (!canvas) {
    canvas = makeCanvas(width, height, draw)
    staticCanvasCache.set(key, canvas)
  }
  return textureFromCanvas(canvas, color)
}

/** 粉末烤漆细颗粒凹凸/粗糙度贴图，消除纯色钢架的塑料光滑感。 */
function powderCoatMaps(anisotropy: number, seed: number, minRough: number, maxRough: number) {
  const size = 256
  const bump = cachedPaint(
    `powder-bump:${seed}`,
    size,
    size,
    ctx => {
      const rand = mulberry32(seed)
      ctx.fillStyle = '#808080'
      ctx.fillRect(0, 0, size, size)
      for (let i = 0; i < 4200; i++) {
        const v = Math.floor(104 + rand() * 48)
        ctx.fillStyle = `rgb(${v},${v},${v})`
        ctx.fillRect(Math.floor(rand() * size), Math.floor(rand() * size), 2, 2)
      }
      // 极轻微的辊压拉伸肌理
      for (let y = 0; y < size; y += 2) {
        const shade = Math.floor(rand() * 20)
        ctx.fillStyle = shade > 10 ? 'rgba(255,255,255,0.035)' : 'rgba(0,0,0,0.035)'
        ctx.fillRect(0, y, size, 1)
      }
    },
    false,
  )
  const rough = cachedPaint(
    `powder-rough:${seed}:${minRough}:${maxRough}`,
    size,
    size,
    ctx => {
      const rand = mulberry32(seed + 71)
      const base = Math.floor(((minRough + maxRough) / 2) * 255)
      ctx.fillStyle = `rgb(${base},${base},${base})`
      ctx.fillRect(0, 0, size, size)
      const span = (maxRough - minRough) * 255
      for (let i = 0; i < 3600; i++) {
        const v = Math.floor(minRough * 255 + rand() * span)
        ctx.fillStyle = `rgb(${v},${v},${v})`
        const s = 1 + (i % 3)
        ctx.fillRect(Math.floor(rand() * size), Math.floor(rand() * size), s, s)
      }
    },
    false,
  )
  for (const t of [bump, rough]) {
    t.wrapS = t.wrapT = THREE.RepeatWrapping
    t.repeat.set(2, 2)
    t.anisotropy = anisotropy
  }
  return { bump, rough }
}

/** 横向拉丝铝/镀铬金属纹理，让灯轨、卡槽与银色边框拉出真实线性高光。 */
function brushedMetalMaps(anisotropy: number) {
  const w = 256
  const h = 128
  const map = cachedPaint('brushed-map', w, h, ctx => {
    const rand = mulberry32(3109)
    ctx.fillStyle = '#aeb6c1'
    ctx.fillRect(0, 0, w, h)
    for (let y = 0; y < h; y++) {
      const bright = rand() > 0.5
      ctx.fillStyle = bright ? `rgba(255,255,255,${0.04 + rand() * 0.08})` : `rgba(25,32,42,${0.04 + rand() * 0.08})`
      ctx.fillRect(0, y, w, 1)
    }
  })
  const rough = cachedPaint(
    'brushed-rough',
    w,
    h,
    ctx => {
      const rand = mulberry32(3117)
      ctx.fillStyle = '#585858'
      ctx.fillRect(0, 0, w, h)
      for (let y = 0; y < h; y++) {
        const v = Math.floor(54 + rand() * 58)
        ctx.fillStyle = `rgb(${v},${v},${v})`
        ctx.fillRect(0, y, w, 1)
      }
    },
    false,
  )
  for (const t of [map, rough]) {
    t.wrapS = t.wrapT = THREE.RepeatWrapping
    t.anisotropy = anisotropy
  }
  return { map, rough }
}

/** 哑光建筑微水泥墙面凹凸纹理，消除大面积纯白塑料感。 */
function wallPlasterBump(anisotropy: number) {
  const size = 256
  const tex = cachedPaint(
    'wall-plaster-bump',
    size,
    size,
    ctx => {
      const rand = mulberry32(5521)
      ctx.fillStyle = '#808080'
      ctx.fillRect(0, 0, size, size)
      for (let i = 0; i < 18; i++) {
        const cx = rand() * size
        const cy = rand() * size
        const r = 24 + rand() * 56
        const g = ctx.createRadialGradient(cx, cy, 2, cx, cy, r)
        g.addColorStop(0, i % 2 ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)')
        g.addColorStop(1, 'rgba(128,128,128,0)')
        ctx.fillStyle = g
        ctx.fillRect(0, 0, size, size)
      }
      for (let i = 0; i < 3200; i++) {
        const v = Math.floor(110 + rand() * 36)
        ctx.fillStyle = `rgb(${v},${v},${v})`
        ctx.fillRect(Math.floor(rand() * size), Math.floor(rand() * size), 1, 1)
      }
    },
    false,
  )
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.repeat.set(6, 4)
  tex.anisotropy = anisotropy
  return tex
}

/** 日系实体书店哑光磨面瓷砖/水磨石地面（漫反射 + 砖面半亮/灰缝全哑粗糙度 + 砖缝凹凸）。 */
function floorMaps(anisotropy: number, dark: boolean) {
  const size = 1024
  const tiles = 16
  const step = size / tiles

  const map = cachedPaint(`floor-map:${dark ? 1 : 0}`, size, size, ctx => {
    const rand = mulberry32(9012)
    ctx.fillStyle = dark ? '#313742' : '#d8dde5'
    ctx.fillRect(0, 0, size, size)
    for (let r = 0; r < tiles; r++) {
      for (let c = 0; c < tiles; c++) {
        const tint = Math.floor((rand() - 0.5) * (dark ? 10 : 12))
        const base = dark ? 52 : 220
        ctx.fillStyle = `rgb(${base + tint},${base + tint + 2},${base + tint + 6})`
        ctx.fillRect(c * step + 1.5, r * step + 1.5, step - 3, step - 3)
        // 水磨石矿粒斑点
        for (let k = 0; k < 14; k++) {
          const sx = c * step + 4 + rand() * (step - 8)
          const sy = r * step + 4 + rand() * (step - 8)
          const s = 1 + (k % 3 === 0 ? 1.8 : 0.9)
          ctx.fillStyle =
            k % 3 === 0
              ? dark
                ? 'rgba(255,255,255,0.08)'
                : 'rgba(255,255,255,0.45)'
              : dark
                ? 'rgba(10,14,22,0.22)'
                : 'rgba(102,114,132,0.18)'
          ctx.fillRect(sx, sy, s, s)
        }
        // 极其克制的瓷砖四角暗晕
        const g = ctx.createRadialGradient(
          (c + 0.5) * step,
          (r + 0.5) * step,
          step * 0.2,
          (c + 0.5) * step,
          (r + 0.5) * step,
          step * 0.72,
        )
        g.addColorStop(0, 'rgba(255,255,255,0.05)')
        g.addColorStop(1, dark ? 'rgba(0,0,0,0.18)' : 'rgba(60,72,92,0.09)')
        ctx.fillStyle = g
        ctx.fillRect(c * step + 1.5, r * step + 1.5, step - 3, step - 3)
      }
    }
    // 灰缝
    ctx.fillStyle = dark ? '#1a1e26' : '#aeb7c4'
    for (let i = 0; i <= tiles; i++) {
      const p = Math.round(i * step)
      ctx.fillRect(p, 0, 2, size)
      ctx.fillRect(0, p, size, 2)
    }

    // 烘焙钢架、后墙、花盆与双台的柔和多层接触环境光遮蔽（AO）
    const sx = size / store.width
    const sy = size / (store.depth / 2 + 3 - store.backZ)
    const edge = wallShelf.depth * sx
    const shade = ctx.createLinearGradient(0, 0, size, 0)
    for (const p of [edge / size, 1 - edge / size]) {
      shade.addColorStop(Math.max(0, p - 0.08), 'rgba(16,22,32,0)')
      shade.addColorStop(p, dark ? 'rgba(6,8,14,0.68)' : 'rgba(22,30,44,0.42)')
      shade.addColorStop(Math.min(1, p + 0.08), 'rgba(16,22,32,0)')
    }
    ctx.fillStyle = shade
    ctx.fillRect(0, 0, size, (wallShelf.start + wallShelf.span * wallShelf.bays - store.backZ) * sy)
    const backShadow = ctx.createLinearGradient(0, 0, 0, 86)
    backShadow.addColorStop(0, dark ? 'rgba(6,8,14,0.72)' : 'rgba(24,32,48,0.34)')
    backShadow.addColorStop(1, 'rgba(24,32,48,0)')
    ctx.fillStyle = backShadow
    ctx.fillRect(0, 0, size, 86)

    const pot = ctx.createRadialGradient(512 - 3.12 * sx, 0.5 * sy, 10, 512 - 3.12 * sx, 0.5 * sy, 58)
    pot.addColorStop(0, dark ? 'rgba(6,8,14,0.68)' : 'rgba(24,32,48,0.42)')
    pot.addColorStop(1, 'rgba(24,32,48,0)')
    ctx.fillStyle = pot
    ctx.fillRect(0, 0, 220, 128)

    for (const table of [store.island, store.featured]) {
      const w = (table.width + 0.08) * sx
      const d = (table.depth + 0.08) * sy
      const x = 512 + table.x * sx - w / 2
      const y = (table.z - store.backZ) * sy - d / 2
      ctx.fillStyle = dark ? 'rgba(5,7,12,0.52)' : 'rgba(22,30,44,0.22)'
      ctx.fillRect(x - 16, y - 12, w + 32, d + 24)
      ctx.fillStyle = dark ? 'rgba(5,7,12,0.72)' : 'rgba(20,28,42,0.38)'
      ctx.fillRect(x + 8, y + 8, w - 16, d - 16)
    }
  })

  // 粗糙度贴图：砖面半亮（~0.34）反射顶部 LED 灯带，灰缝全哑（~0.90）制造真实材质层次！
  const rough = cachedPaint(
    'floor-rough',
    size,
    size,
    ctx => {
      const rand = mulberry32(9021)
      ctx.fillStyle = '#5c5c5c'
      ctx.fillRect(0, 0, size, size)
      for (let r = 0; r < tiles; r++) {
        for (let c = 0; c < tiles; c++) {
          const v = Math.floor(82 + rand() * 32)
          ctx.fillStyle = `rgb(${v},${v},${v})`
          ctx.fillRect(c * step + 2, r * step + 2, step - 4, step - 4)
        }
      }
      ctx.fillStyle = '#e6e6e6'
      for (let i = 0; i <= tiles; i++) {
        const p = Math.round(i * step)
        ctx.fillRect(p, 0, 3, size)
        ctx.fillRect(0, p, size, 3)
      }
    },
    false,
  )

  const bump = cachedPaint(
    'floor-bump',
    size,
    size,
    ctx => {
      ctx.fillStyle = '#c8c8c8'
      ctx.fillRect(0, 0, size, size)
      ctx.fillStyle = '#484848'
      for (let i = 0; i <= tiles; i++) {
        const p = Math.round(i * step)
        ctx.fillRect(p, 0, 3, size)
        ctx.fillRect(0, p, size, 3)
      }
    },
    false,
  )

  for (const t of [map, rough, bump]) t.anisotropy = anisotropy
  return { map, rough, bump }
}

/** 钢架冲孔背板贴图（颜色 + 冲孔凹坑凹凸），烘焙每层顶部 LED 照亮与层板底部强遮蔽 AO。 */
function backboardMaps(anisotropy: number) {
  const w = 256
  const h = 256
  const map = cachedPaint('backboard-map', w, h, ctx => {
    // 顶部受灯带照射最亮，底部 tucked under 上层层板压暗形成强烈立体进深！
    const grad = ctx.createLinearGradient(0, 0, 0, h)
    grad.addColorStop(0, '#c6ced9')
    grad.addColorStop(0.08, '#f9fbfd')
    grad.addColorStop(0.28, '#f2f5f9')
    grad.addColorStop(0.76, '#e2e7ef')
    grad.addColorStop(0.95, '#c6cedb')
    grad.addColorStop(1, '#adb7c6')
    ctx.fillStyle = grad
    ctx.fillRect(0, 0, w, h)
    // 两侧立柱内阴影 AO
    const sideAo = ctx.createLinearGradient(0, 0, w, 0)
    sideAo.addColorStop(0, 'rgba(28,36,48,0.22)')
    sideAo.addColorStop(0.08, 'rgba(28,36,48,0)')
    sideAo.addColorStop(0.92, 'rgba(28,36,48,0)')
    sideAo.addColorStop(1, 'rgba(28,36,48,0.22)')
    ctx.fillStyle = sideAo
    ctx.fillRect(0, 0, w, h)
    // 冲孔孔位暗点
    ctx.fillStyle = 'rgba(72,84,104,0.26)'
    for (let y = 16; y < h; y += 22) {
      for (let x = 16; x < w; x += 22) {
        ctx.fillRect(x, y, 3, 3)
      }
    }
  })
  const bump = cachedPaint(
    'backboard-bump',
    w,
    h,
    ctx => {
      ctx.fillStyle = '#c8c8c8'
      ctx.fillRect(0, 0, w, h)
      ctx.fillStyle = '#404040'
      for (let y = 16; y < h; y += 22) {
        for (let x = 16; x < w; x += 22) {
          ctx.fillRect(x, y, 3, 3)
        }
      }
      // 竖向钢板搭接缝
      ctx.fillStyle = '#707070'
      ctx.fillRect(0, 0, 2, h)
    },
    false,
  )
  for (const t of [map, bump]) {
    t.wrapS = t.wrapT = THREE.RepeatWrapping
    t.repeat.set(wallShelf.bays, wallShelf.rows)
    t.anisotropy = anisotropy
  }
  return { map, bump }
}

/**
 * 亮黄背光亚克力顶箱招牌，配合 MeshStandardMaterial emissiveMap 呈现灯箱漫射光晕。
 * 灯箱牌面约 12:1，画布为 8:1；先换算到与牌面同比例的坐标再绘制，文字和圆徽不被横向拉宽。
 */
function headerCanopy(side: -1 | 1) {
  return cachedPaint(`canopy:${side}`, 1536, 192, ctx => {
    const left = side < 0
    const brand = left ? '#12469a' : '#c8332c'
    const accent = left ? '#c8332c' : '#12469a'
    const faceWidth = wallShelf.bays * wallShelf.span - 0.06
    const w = Math.round((192 * faceWidth) / (wallShelf.canopyHeight - 0.06))
    ctx.save()
    ctx.scale(1536 / w, 1)

    // 内部灯管位于中线，亚克力面板自中间向上下边缘收暗
    const panel = ctx.createLinearGradient(0, 0, 0, 192)
    panel.addColorStop(0, '#d9a20c')
    panel.addColorStop(0.2, '#f2be16')
    panel.addColorStop(0.46, '#ffd649')
    panel.addColorStop(0.78, '#f2be16')
    panel.addColorStop(1, '#cf980a')
    ctx.fillStyle = panel
    ctx.fillRect(0, 0, w, 192)

    // 底部双色腰线
    ctx.fillStyle = '#fff7dc'
    ctx.fillRect(0, 160, w, 4)
    ctx.fillStyle = brand
    ctx.fillRect(0, 164, w, 28)

    // 左端圆徽与右端色块收口
    ctx.fillRect(0, 0, 204, 192)
    ctx.fillRect(w - 28, 0, 28, 192)
    ctx.fillStyle = accent
    ctx.fillRect(204, 0, 12, 192)
    ctx.fillStyle = '#ffffff'
    ctx.beginPath()
    ctx.arc(102, 96, 68, 0, Math.PI * 2)
    ctx.fill()
    ctx.textBaseline = 'middle'
    ctx.textAlign = 'center'
    ctx.fillStyle = accent
    ctx.font = `bold 86px ${SIGN_FONT}`
    ctx.fillText(left ? '漫' : '選', 102, 101)

    // 牌面长逾 6 米，前后各印一组，全景与近景都能读到
    ctx.textAlign = 'left'
    for (const x of [276, w - 880]) {
      ctx.fillStyle = '#123d82'
      ctx.font = `bold 94px ${SIGN_FONT}`
      ctx.fillText(left ? 'コミック' : '特集コーナー', x, 84, 400)
      ctx.fillStyle = 'rgba(18,61,130,0.3)'
      ctx.fillRect(x + 430, 34, 4, 96)
      ctx.fillStyle = '#12284e'
      ctx.font = `bold 54px ${SIGN_FONT}`
      ctx.fillText(left ? 'COMICS' : 'FEATURED', x + 466, 60, 330)
      ctx.fillStyle = '#1f3964'
      ctx.font = `bold 33px ${SIGN_FONT}`
      ctx.fillText(left ? '馆藏漫画 / 漫畫' : '专题精选 / 同系卷册', x + 466, 114, 330)
    }
    ctx.restore()
  })
}

/** 层板前沿插卡槽内的纯色亮黄饰条（含上下卡槽压暗阴影，不印文字标语）。 */
function edgeStripMap() {
  return cachedPaint('edge-strip-blank', 256, 48, ctx => {
    ctx.fillStyle = '#eec220'
    ctx.fillRect(0, 0, 256, 48)
    const sheen = ctx.createLinearGradient(0, 0, 0, 48)
    sheen.addColorStop(0, 'rgba(80,58,0,0.34)')
    sheen.addColorStop(0.16, 'rgba(255,250,210,0.22)')
    sheen.addColorStop(0.84, 'rgba(0,0,0,0.02)')
    sheen.addColorStop(1, 'rgba(60,42,0,0.38)')
    ctx.fillStyle = sheen
    ctx.fillRect(0, 0, 256, 48)
  })
}

/** 两块铭牌画布与各自牌面同比例：01 约 7.3:1，02 约 6:1。 */
const NAMEPLATE_WIDTH: Record<DisplayRegion, number> = { island: 928, featured: 768 }

/** 01/02 钢架展台高对比度亚克力铭牌（独立绘制以便原地切换 02 标题）。 */
function drawNameplate(ctx: CanvasRenderingContext2D, region: DisplayRegion, title?: string) {
  const width = NAMEPLATE_WIDTH[region]
  const featured = region === 'featured'
  const rawTitle = title?.trim() || (featured ? '继续阅读' : '漫画推荐')
  const spacedTitle =
    /^[\u4e00-\u9fff]{2,5}$/.test(rawTitle) ? Array.from(rawTitle).join(' ') : rawTitle
  const subtitle = !featured
    ? 'EXPLORE · RECOMMEND'
    : rawTitle.includes('继续')
      ? 'CONTINUE READING'
      : rawTitle.includes('个人')
        ? 'CURATED PICKS'
        : rawTitle.includes('精选')
          ? 'FEATURED COLLECTION'
          : 'FEATURED SHELF'
  ctx.clearRect(0, 0, width, 128)
  ctx.fillStyle = featured ? '#eec018' : '#124698'
  ctx.fillRect(0, 0, width, 128)
  const shade = ctx.createLinearGradient(0, 0, 0, 128)
  shade.addColorStop(0, 'rgba(255,255,255,0.16)')
  shade.addColorStop(0.5, 'rgba(255,255,255,0)')
  shade.addColorStop(1, 'rgba(0,0,0,0.24)')
  ctx.fillStyle = shade
  ctx.fillRect(0, 0, width, 128)
  ctx.fillStyle = featured ? '#c8332c' : '#f2be16'
  ctx.fillRect(0, 0, 18, 128)
  ctx.fillRect(width - 18, 0, 18, 128)
  ctx.fillStyle = featured ? '#142d57' : '#f5c216'
  ctx.font = `bold 66px ${SIGN_FONT}`
  ctx.textBaseline = 'middle'
  ctx.fillText(featured ? '02' : '01', 48, 66)
  ctx.fillStyle = featured ? 'rgba(20,45,87,0.26)' : 'rgba(255,255,255,0.3)'
  ctx.fillRect(156, 26, 4, 76)
  ctx.fillStyle = featured ? '#12284e' : '#ffffff'
  ctx.font = `bold 48px ${SIGN_FONT}`
  ctx.fillText(spacedTitle, 188, 52, width - 308)
  ctx.font = `bold 24px ${SIGN_FONT}`
  ctx.fillStyle = featured ? '#9d2520' : '#ffe277'
  ctx.fillText(subtitle, 188, 96, width - 288)
}

function nameplate(region: DisplayRegion) {
  return cachedPaint(`nameplate:${region}:v2`, NAMEPLATE_WIDTH[region], 128, ctx => {
    drawNameplate(ctx, region)
  })
}

export type HoverHighlight =
  | { kind: 'bay'; index: number }
  | { kind: 'sort'; index: number }
  | { kind: 'featuredToggle' }
  | { kind: 'island' }
  | { kind: 'featured' }
  | { kind: 'wall' }
  | { kind: 'standee' }
  | { kind: 'canopyLeft' }

/** 展台钢板台面贴图：保留柔和书底环境遮蔽与细腻烤漆微颗粒。 */
function counterMap(region: DisplayRegion, resolution: number, dark: boolean) {
  const table = store[region]
  const pixels = resolution / table.width
  const height = Math.round(table.depth * pixels)
  const canvas = document.createElement('canvas')
  canvas.width = resolution
  canvas.height = height
  const ctx = canvas.getContext('2d')!
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  let previous = ''
  function update(slots: BookSlot[]) {
    const local = slots.filter(slot => slot.region === region)
    const signature = JSON.stringify(
      local.map(({ position, rotationY, width, style, height, depth }) => [
        position,
        rotationY,
        width,
        style === 'flat' ? height : depth,
      ]),
    )
    if (signature === previous) return
    previous = signature
    ctx.save()
    ctx.clearRect(0, 0, resolution, height)
    ctx.fillStyle = dark ? '#38404b' : '#ebeff4'
    ctx.fillRect(0, 0, resolution, height)
    if (region === 'island') {
      ctx.fillStyle = dark ? '#202630' : '#c9d1dc'
      for (const tier of islandWaterfall.tiers) {
        const y = height / 2 + tier.zOffset * pixels - (islandWaterfall.tierDepth * pixels) / 2
        ctx.fillRect(0, y, resolution, 2)
      }
    }
    ctx.translate(resolution / 2, height / 2)
    ctx.scale(pixels, pixels)
    ctx.shadowColor = dark ? 'rgba(6,9,14,0.8)' : 'rgba(20,28,42,0.42)'
    for (const slot of local) {
      const d = slot.style === 'flat' ? slot.height : slot.depth
      ctx.save()
      ctx.translate(slot.position[0] - table.x, slot.position[2] - table.z)
      ctx.rotate(-slot.rotationY)
      ctx.shadowBlur = pixels * 0.042
      ctx.fillStyle = 'rgba(20,28,42,0.16)'
      ctx.fillRect(-slot.width / 2, -d / 2, slot.width, d)
      ctx.restore()
    }
    ctx.restore()
    map.needsUpdate = true
  }
  return { map, update }
}

const BAY_ACCENTS = ['#13479a', '#c8332c', '#1e694d', '#b35c1e'] as const

/** 左侧书架各格顶部的分区标牌（编号 01-04 + 真实分类标签，带色标与底部分区色线）。画布须与牌面同为 16:1。 */
function drawBayHeader(canvas: HTMLCanvasElement, index: number, label: string) {
  const ctx = canvas.getContext('2d')!
  const w = canvas.width
  const h = canvas.height
  const accent = BAY_ACCENTS[index % BAY_ACCENTS.length]
  ctx.clearRect(0, 0, w, h)
  ctx.fillStyle = '#151c28'
  ctx.fillRect(0, 0, w, h)
  // 左侧分区色块 + 编号，底部同色细线贯穿整格
  ctx.fillStyle = accent
  ctx.fillRect(0, 0, 128, h)
  ctx.fillRect(0, h - 7, w, 7)
  ctx.fillStyle = '#ffffff'
  ctx.font = `bold 48px ${SIGN_FONT}`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(`0${index + 1}`, 64, h / 2)
  // 亮黄细分隔条
  ctx.fillStyle = '#f2be16'
  ctx.fillRect(128, 0, 10, h)
  // 右端分区英文小字
  ctx.textAlign = 'right'
  ctx.fillStyle = 'rgba(214,224,238,0.56)'
  ctx.font = `bold 26px ${SIGN_FONT}`
  ctx.fillText(`ZONE 0${index + 1}`, w - 36, h / 2 - 2)
  // 分类名称
  ctx.textAlign = 'left'
  ctx.fillStyle = '#f7f9fc'
  ctx.font = `bold 50px ${SIGN_FONT}`
  ctx.fillText(label, 172, h / 2 - 1, w - 400)
}

/** 左侧书架立柱上垂直伸出的通道索引插牌（Aisle Tab），正反双面均可清晰阅读分区名。 */
function drawAisleTab(canvas: HTMLCanvasElement, index: number, label: string) {
  const ctx = canvas.getContext('2d')!
  const w = canvas.width
  const h = canvas.height
  const accent = BAY_ACCENTS[index % BAY_ACCENTS.length]
  ctx.clearRect(0, 0, w, h)
  ctx.fillStyle = '#f6f8fb'
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = accent
  ctx.fillRect(0, 0, w, 30)
  ctx.fillRect(0, h - 16, w, 16)
  ctx.fillStyle = '#152030'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = `bold 20px ${SIGN_FONT}`
  ctx.fillStyle = '#ffffff'
  ctx.fillText(`ZONE 0${index + 1}`, w / 2, 16)
  ctx.fillStyle = '#152030'
  ctx.font = `bold 40px ${SIGN_FONT}`
  ctx.fillText(label, w / 2, h / 2 + 8, w - 28)
}

/** 绘制物理排序按键贴图（激活态亮黄发光，未激活态哑光炭灰金属）。 */
function drawSortKey(canvas: HTMLCanvasElement, label: string, active: boolean) {
  const ctx = canvas.getContext('2d')!
  const w = canvas.width
  const h = canvas.height
  ctx.clearRect(0, 0, w, h)
  ctx.fillStyle = active ? '#f5c216' : '#252c36'
  ctx.fillRect(0, 0, w, h)
  const shade = ctx.createLinearGradient(0, 0, 0, h)
  shade.addColorStop(0, active ? 'rgba(255,250,210,0.34)' : 'rgba(255,255,255,0.1)')
  shade.addColorStop(0.5, 'rgba(255,255,255,0)')
  shade.addColorStop(1, active ? 'rgba(130,86,0,0.28)' : 'rgba(0,0,0,0.32)')
  ctx.fillStyle = shade
  ctx.fillRect(0, 0, w, h)
  // 顶部细状态指示条
  ctx.fillStyle = active ? '#13479a' : '#535e70'
  ctx.fillRect(14, 10, w - 28, 7)
  ctx.fillStyle = active ? '#12284e' : '#e6ebf2'
  ctx.font = `bold 42px ${SIGN_FONT}`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(label, w / 2, h / 2 + 6, w - 24)
}

/** 实体店级 PBR 材质表：粉末烤漆凹凸、拉丝铝粗糙度、砖面/灰缝反射差与左侧分区标签动态贴图。 */
export function createMaterials(
  quality: Quality,
  mood: StageMood,
  slots: BookSlot[],
  _finish?: StoreFinish,
  bayOptions?: BayOptions,
  featuredTitle?: string,
) {
  const dark = mood === 'obsidian'
  const resolvedQuality = resolveQuality(quality)
  const anisotropy = { low: 1, standard: 4, high: 8 }[resolvedQuality]
  const highBump = resolvedQuality !== 'low'

  const floor = floorMaps(anisotropy, dark)
  const lining = backboardMaps(anisotropy)
  const steelCoat = powderCoatMaps(anisotropy, 1207, 0.38, 0.56)
  const panelCoat = powderCoatMaps(anisotropy, 2411, 0.44, 0.62)
  const brushed = brushedMetalMaps(anisotropy)
  const wallBump = wallPlasterBump(anisotropy)

  const resolution = { low: 384, standard: 640, high: 896 }[resolvedQuality]
  const island = counterMap('island', resolution, dark)
  const featured = counterMap('featured', resolution, dark)
  island.map.anisotropy = featured.map.anisotropy = anisotropy

  const bayHeaderCanvases = Array.from({ length: 4 }, () => {
    const c = document.createElement('canvas')
    c.width = 1280
    c.height = 80
    return c
  })
  const aisleTabCanvases = Array.from({ length: 4 }, () => {
    const c = document.createElement('canvas')
    c.width = 256
    c.height = 148
    return c
  })
  const bayHeaderMaps = bayHeaderCanvases.map(c => {
    const tex = new THREE.CanvasTexture(c)
    tex.colorSpace = THREE.SRGBColorSpace
    tex.anisotropy = anisotropy
    return tex
  })
  const aisleTabMaps = aisleTabCanvases.map(c => {
    const tex = new THREE.CanvasTexture(c)
    tex.colorSpace = THREE.SRGBColorSpace
    tex.anisotropy = anisotropy
    return tex
  })
  const sortKeyCanvases = EXPLORE_SORT_OPTIONS.map(() => {
    const c = document.createElement('canvas')
    // 键帽正面约 4.5:1
    c.width = 384
    c.height = 84
    return c
  })
  const sortKeyMaps = sortKeyCanvases.map(c => {
    const tex = new THREE.CanvasTexture(c)
    tex.colorSpace = THREE.SRGBColorSpace
    tex.anisotropy = anisotropy
    return tex
  })
  const sortKeyMats = sortKeyMaps.map(
    map =>
      new THREE.MeshStandardMaterial({
        map,
        emissiveMap: map,
        emissive: new THREE.Color(0xfff4d0),
        emissiveIntensity: 0.06,
        roughness: 0.34,
        metalness: 0.08,
        envMapIntensity: 0.72,
      }),
  )
  let previousSort: ExploreSort | '' = ''
  let hoveredKey = ''
  let hoveredTarget: HoverHighlight | null = null
  function syncSortEmissive() {
    EXPLORE_SORT_OPTIONS.forEach((opt, i) => {
      const active = opt.value === previousSort
      const hovered = hoveredTarget?.kind === 'sort' && hoveredTarget.index === i
      sortKeyMats[i].emissiveIntensity = (active ? 0.32 : 0.05) + (hovered ? 0.16 : 0)
    })
  }
  function updateSortKeys(activeSort: ExploreSort) {
    if (activeSort === previousSort) return
    previousSort = activeSort
    EXPLORE_SORT_OPTIONS.forEach((opt, i) => {
      const active = opt.value === activeSort
      drawSortKey(sortKeyCanvases[i], opt.label, active)
      sortKeyMaps[i].needsUpdate = true
    })
    syncSortEmissive()
  }
  updateSortKeys('sortpoint')
  let previousLabels = ''
  function updateLabels(labels: [string, string, string, string]) {
    const key = labels.join('|')
    if (key === previousLabels) return
    previousLabels = key
    labels.forEach((label, i) => {
      drawBayHeader(bayHeaderCanvases[i], i, label)
      drawAisleTab(aisleTabCanvases[i], i, label)
      bayHeaderMaps[i].needsUpdate = true
      aisleTabMaps[i].needsUpdate = true
    })
  }

  function updateCatalog(next: BookSlot[], nextBayOptions?: BayOptions) {
    const plan = partitionStoreBooks(next, undefined, nextBayOptions)
    island.update(plan.tableSlots)
    featured.update(plan.tableSlots)
    updateLabels(plan.leftBayLabels)
  }
  updateCatalog(slots, bayOptions)

  const islandTag = nameplate('island')
  const featuredTagCanvas = document.createElement('canvas')
  featuredTagCanvas.width = NAMEPLATE_WIDTH.featured
  featuredTagCanvas.height = 128
  const featuredTag = new THREE.CanvasTexture(featuredTagCanvas)
  featuredTag.colorSpace = THREE.SRGBColorSpace
  let previousFeaturedTitle = ''
  function updateFeaturedLabel(title: string) {
    const nextTitle = title.trim() || '继续阅读'
    if (nextTitle === previousFeaturedTitle) return
    previousFeaturedTitle = nextTitle
    drawNameplate(featuredTagCanvas.getContext('2d')!, 'featured', nextTitle)
    featuredTag.needsUpdate = true
  }
  updateFeaturedLabel(featuredTitle ?? '继续阅读')
  const canopyLeft = headerCanopy(-1)
  const edgeTextures = [edgeStripMap()]
  for (const tex of [canopyLeft, islandTag, featuredTag, ...edgeTextures]) tex.anisotropy = anisotropy

  const materials = {
    island: new THREE.MeshStandardMaterial({
      map: island.map,
      bumpMap: highBump ? panelCoat.bump : null,
      bumpScale: 0.0012,
      roughness: 0.5,
      metalness: 0.16,
      envMapIntensity: 0.65,
    }),
    featured: new THREE.MeshStandardMaterial({
      map: featured.map,
      bumpMap: highBump ? panelCoat.bump : null,
      bumpScale: 0.0012,
      roughness: 0.5,
      metalness: 0.16,
      envMapIntensity: 0.65,
    }),
    islandTag: new THREE.MeshStandardMaterial({
      map: islandTag,
      emissiveMap: islandTag,
      emissive: new THREE.Color(0xffffff),
      emissiveIntensity: dark ? 0.18 : 0.08,
      roughness: 0.28,
      metalness: 0.04,
      envMapIntensity: 0.75,
    }),
    featuredTag: new THREE.MeshStandardMaterial({
      map: featuredTag,
      emissiveMap: featuredTag,
      emissive: new THREE.Color(0xffffff),
      emissiveIntensity: dark ? 0.2 : 0.1,
      roughness: 0.28,
      metalness: 0.04,
      envMapIntensity: 0.75,
    }),
    canopyLeft: new THREE.MeshStandardMaterial({
      map: canopyLeft,
      emissiveMap: canopyLeft,
      emissive: new THREE.Color(0xfff4d0),
      emissiveIntensity: dark ? 0.62 : 0.36,
      roughness: 0.24,
      metalness: 0.04,
      envMapIntensity: 0.85,
    }),
    bayHeaders: bayHeaderMaps.map(
      map =>
        new THREE.MeshStandardMaterial({
          map,
          emissiveMap: map,
          emissive: new THREE.Color(0xffffff),
          emissiveIntensity: dark ? 0.22 : 0.1,
          roughness: 0.28,
          metalness: 0.06,
          envMapIntensity: 0.72,
        }),
    ),
    aisleTabs: aisleTabMaps.map(
      map =>
        new THREE.MeshStandardMaterial({
          map,
          emissiveMap: map,
          emissive: new THREE.Color(0xffffff),
          emissiveIntensity: 0,
          roughness: 0.34,
          metalness: 0.04,
          envMapIntensity: 0.58,
          side: THREE.DoubleSide,
        }),
    ),
    sortKeys: sortKeyMats,
    liningPlain: new THREE.MeshStandardMaterial({
      map: lining.map,
      bumpMap: highBump ? lining.bump : null,
      bumpScale: 0.3,
      color: dark ? 0xaab2bf : 0xd9dfe8,
      roughness: 0.7,
      metalness: 0.14,
      envMapIntensity: 0.38,
    }),
    canopyFrame: new THREE.MeshStandardMaterial({
      color: 0xeeb914,
      bumpMap: highBump ? steelCoat.bump : null,
      bumpScale: 0.0018,
      roughnessMap: highBump ? steelCoat.rough : null,
      roughness: 1.0,
      metalness: 0.08,
      envMapIntensity: 0.72,
    }),
    edgeStrips: edgeTextures.map(
      map =>
        new THREE.MeshStandardMaterial({
          map,
          roughness: 0.36,
          metalness: 0.04,
          envMapIntensity: 0.55,
        }),
    ),
    wall: new THREE.MeshStandardMaterial({
      color: dark ? 0x454e5d : 0xedf0f5,
      bumpMap: highBump ? wallBump : null,
      bumpScale: 0.0022,
      roughness: 0.92,
      metalness: 0.0,
      envMapIntensity: 0.22,
    }),
    floor: new THREE.MeshStandardMaterial({
      map: floor.map,
      roughnessMap: floor.rough,
      bumpMap: highBump ? floor.bump : null,
      // three 按归一化切线计算凹凸，强度低于百分之几时砖缝和冲孔几乎不可见
      bumpScale: 0.3,
      roughness: 1.0,
      metalness: 0.05,
      envMapIntensity: dark ? 0.62 : 0.78,
    }),
    steel: new THREE.MeshStandardMaterial({
      color: 0x2c323c,
      bumpMap: highBump ? steelCoat.bump : null,
      bumpScale: 0.0025,
      roughnessMap: highBump ? steelCoat.rough : null,
      roughness: 1.0,
      metalness: 0.68,
      envMapIntensity: 0.95,
    }),
    steelDark: new THREE.MeshStandardMaterial({
      color: 0x1e232a,
      bumpMap: highBump ? steelCoat.bump : null,
      bumpScale: 0.0022,
      roughnessMap: highBump ? steelCoat.rough : null,
      roughness: 1.0,
      metalness: 0.58,
      envMapIntensity: 0.85,
    }),
    metal: new THREE.MeshStandardMaterial({
      map: brushed.map,
      roughnessMap: highBump ? brushed.rough : null,
      bumpMap: highBump ? brushed.rough : null,
      bumpScale: 0.0012,
      roughness: 1.0,
      metalness: 0.84,
      envMapIntensity: 1.15,
    }),
    panel: new THREE.MeshStandardMaterial({
      color: dark ? 0xcfd6e0 : 0xf0f3f7,
      bumpMap: highBump ? panelCoat.bump : null,
      bumpScale: 0.0016,
      roughnessMap: highBump ? panelCoat.rough : null,
      roughness: 1.0,
      metalness: 0.12,
      envMapIntensity: 0.62,
    }),
    endcapBlue: new THREE.MeshStandardMaterial({
      color: 0x13479a,
      bumpMap: highBump ? steelCoat.bump : null,
      bumpScale: 0.002,
      roughnessMap: highBump ? steelCoat.rough : null,
      roughness: 1.0,
      metalness: 0.14,
      envMapIntensity: 0.72,
    }),
    soil: new THREE.MeshStandardMaterial({
      color: 0x3b2d22,
      bumpMap: highBump ? wallBump : null,
      bumpScale: 0.006,
      roughness: 0.96,
      metalness: 0.0,
    }),
    strip: new THREE.MeshBasicMaterial({ color: dark ? 0xfff4de : 0xffffff, toneMapped: false }),
    // 夜间馆藏架背板略带暖色，与右侧冷灰裸钢架拉开冷暖层次
    lining: new THREE.MeshStandardMaterial({
      map: lining.map,
      color: dark ? 0xfff2e0 : 0xffffff,
      bumpMap: highBump ? lining.bump : null,
      bumpScale: 0.3,
      roughness: 0.62,
      metalness: 0.14,
      envMapIntensity: 0.48,
    }),
  }

  const baseBayHeader = dark ? 0.22 : 0.1
  const baseFeaturedTag = dark ? 0.2 : 0.1
  const baseIslandTag = dark ? 0.18 : 0.08
  const baseCanopyLeft = dark ? 0.62 : 0.36

  function hoverKey(target: HoverHighlight | null): string {
    if (!target) return ''
    return 'index' in target ? `${target.kind}:${target.index}` : target.kind
  }

  function setHoverHighlight(target: HoverHighlight | null): boolean {
    const nextKey = hoverKey(target)
    if (nextKey === hoveredKey) return false
    hoveredKey = nextKey
    hoveredTarget = target
    materials.bayHeaders.forEach((mat, i) => {
      mat.emissiveIntensity = target?.kind === 'bay' && target.index === i ? baseBayHeader + 0.18 : baseBayHeader
    })
    materials.aisleTabs.forEach((mat, i) => {
      mat.emissiveIntensity = target?.kind === 'bay' && target.index === i ? 0.18 : 0
    })
    syncSortEmissive()
    materials.featuredTag.emissiveIntensity =
      target?.kind === 'featuredToggle' || target?.kind === 'featured' ? baseFeaturedTag + 0.18 : baseFeaturedTag
    materials.islandTag.emissiveIntensity = target?.kind === 'island' ? baseIslandTag + 0.16 : baseIslandTag
    materials.canopyLeft.emissiveIntensity = target?.kind === 'canopyLeft' ? baseCanopyLeft + 0.16 : baseCanopyLeft
    return true
  }

  return {
    materials,
    updateCatalog,
    updateSortKeys,
    updateFeaturedLabel,
    setHoverHighlight,
    dispose() {
      Object.values(materials).forEach(entry => {
        if (Array.isArray(entry)) entry.forEach(mat => mat.dispose())
        else entry.dispose()
      })
      featuredTagCanvas.width = featuredTagCanvas.height = 0
      for (const map of [
        floor.map,
        floor.rough,
        floor.bump,
        lining.map,
        lining.bump,
        steelCoat.bump,
        steelCoat.rough,
        panelCoat.bump,
        panelCoat.rough,
        brushed.map,
        brushed.rough,
        wallBump,
        island.map,
        featured.map,
        islandTag,
        featuredTag,
        canopyLeft,
        ...bayHeaderMaps,
        ...aisleTabMaps,
        ...sortKeyMaps,
        ...edgeTextures,
      ])
        map.dispose()
    },
  }
}

/** 房间与全部钢架共享的材质表。 */
export type StoreMaterials = ReturnType<typeof createMaterials>['materials']
