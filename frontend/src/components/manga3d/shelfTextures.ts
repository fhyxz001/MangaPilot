import * as THREE from 'three'
import type { StageMood } from './types'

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

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  return [canvas, canvas.getContext('2d')!]
}

function clampByte(v: number) {
  return v < 0 ? 0 : v > 255 ? 255 : v
}

/** 按纹理的物理长度平铺，颜色贴图和线性高度/粗糙度贴图分别设置色彩空间。 */
function tile(canvas: HTMLCanvasElement, anisotropy: number, color = true) {
  const texture = new THREE.CanvasTexture(canvas)
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping
  texture.anisotropy = anisotropy
  if (color) texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

// 缓存程序化离屏画布，避免切换主题时重复做百万级像素计算；每个 WebGL 实例仍独立持有 GPU 纹理。
export type WoodFinish = 'oak' | 'ash' | 'walnut'
const woodCanvasCache = new Map<
  WoodFinish,
  { diffuse: HTMLCanvasElement; height: HTMLCanvasElement; rough: HTMLCanvasElement }
>()

/** 同一块拼接木皮连续包覆层板与倒角前沿，同步输出漫反射、高度与木蜡油粗糙度贴图。 */
export function createWoodShelfTextures(_mood: StageMood, anisotropy: number, finish: WoodFinish = 'oak') {
  let cached = woodCanvasCache.get(finish)
  if (!cached) {
    const w = 1024
    const h = 512
    const [diffuseCanvas, ctx] = makeCanvas(w, h)
    const [reliefCanvas, reliefCtx] = makeCanvas(w, h)
    const [roughCanvas, roughCtx] = makeCanvas(w, h)
    const diffuse = ctx.createImageData(w, h)
    const height = reliefCtx.createImageData(w, h)
    const rough = roughCtx.createImageData(w, h)
    // 换光不换板，橡木有髓射线、胡桃木偏深、白蜡木浅且纹路较直。
    const oak = finish === 'oak'
    const ash = finish === 'ash'
    const rand = mulberry32(oak ? 7184 : ash ? 3811 : 9241)
    const base = oak ? [198, 178, 152] : ash ? [223, 211, 188] : [127, 94, 74]
    const fibers = Array.from({ length: h * 2 }, () => rand() - 0.5)
    // 横向三道柔和宽板拼接带，给整板增加真实实木家具工艺层次。
    const bands = [0, 170, 344]
    const bandShift = [0, 3.2, -2.6]
    const bandPhase = [0, 1.9, 4.1]
    const tau = Math.PI * 2

    for (let y = 0; y < h; y++) {
      let band = 0
      if (y >= bands[2]) band = 2
      else if (y >= bands[1]) band = 1
      const seamDist = Math.min(Math.abs(y - bands[1]), Math.abs(y - bands[2]))
      const seamShade = seamDist <= 1 ? (seamDist === 0 ? -15 : -6) : 0
      const phaseOffset = bandPhase[band]
      const toneShift = bandShift[band]

      for (let x = 0; x < w; x++) {
        const u = (x / w) * tau
        const drift =
          Math.sin(u + phaseOffset) * 4.2 + Math.sin(u * 2 + 1.8 + phaseOffset) * 2.1 + Math.sin(u * 6) * 0.42
        const v = y + drift * (ash ? 0.42 : 1) * Math.sin(y * 0.032 + phaseOffset) + Math.sin(3 * u + y * 0.015) * 2
        const grain = Math.sin(v * 0.34 + Math.sin(v * 0.085) * 2.0 + Math.sin(u + v * 0.048))
        const line = fibers[Math.floor(v * 2 + fibers.length) % fibers.length]
        const pores = Math.max(0, line - 0.2) * (0.5 + 0.5 * Math.cos(34 * u + y))
        const ray = oak ? Math.max(0, Math.sin(u * 22 + y * 0.08)) * (rand() > 0.92 ? 4 : 0) : 0
        const tone =
          grain * 3.8 +
          Math.sin(v * 0.072) * 5.2 +
          line * 16 -
          pores * 48 +
          ray +
          toneShift +
          seamShade +
          (rand() - 0.5) * 7

        const i = (y * w + x) * 4
        diffuse.data[i] = clampByte(base[0] + tone)
        diffuse.data[i + 1] = clampByte(base[1] + tone * 0.96)
        diffuse.data[i + 2] = clampByte(base[2] + tone * 0.9)
        diffuse.data[i + 3] = 255

        const hVal = clampByte(134 + tone * 1.9 + seamShade * 1.4)
        height.data[i] = height.data[i + 1] = height.data[i + 2] = hVal
        height.data[i + 3] = 255

        // 导管和拼缝偏哑光，打磨木肌保留细腻缎面木蜡油反光。
        const baseRough = oak ? 168 : ash ? 183 : 152
        const rVal = clampByte(baseRough + pores * 66 - grain * 10 - (seamShade < 0 ? -36 : 0) + (rand() - 0.5) * 10)
        rough.data[i] = rough.data[i + 1] = rough.data[i + 2] = rVal
        rough.data[i + 3] = 255
      }
    }
    ctx.putImageData(diffuse, 0, 0)
    reliefCtx.putImageData(height, 0, 0)
    roughCtx.putImageData(rough, 0, 0)
    cached = { diffuse: diffuseCanvas, height: reliefCanvas, rough: roughCanvas }
    woodCanvasCache.set(finish, cached)
  }

  const map = tile(cached.diffuse, anisotropy, true)
  const bumpMap = tile(cached.height, anisotropy, false)
  const roughnessMap = tile(cached.rough, anisotropy, false)
  return {
    map,
    bumpMap,
    roughnessMap,
    dispose() {
      map.dispose()
      bumpMap.dispose()
      roughnessMap.dispose()
    },
  }
}

const backCanvasCache = new Map<StageMood, HTMLCanvasElement>()

/** 低对比度艺术石灰岩/微水泥护墙板，附带建筑竖向分缝，衬托彩色漫画封面。 */
export function createBackPanelTexture(mood: StageMood, anisotropy: number) {
  let canvas = backCanvasCache.get(mood)
  if (!canvas) {
    const [next, ctx] = makeCanvas(768, 768)
    const light = mood !== 'obsidian'
    const rand = mulberry32(light ? 1001 : 2027)
    ctx.fillStyle = light ? '#dcd6cc' : '#383430'
    ctx.fillRect(0, 0, 768, 768)

    // 柔和矿物云影底色
    for (let i = 0; i < 42; i++) {
      const cx = rand() * 768
      const cy = rand() * 768
      const r = 70 + rand() * 160
      const g = ctx.createRadialGradient(cx, cy, 4, cx, cy, r)
      const alpha = light ? 0.022 : 0.032
      g.addColorStop(0, rand() > 0.5 ? `rgba(255,250,242,${alpha})` : `rgba(20,16,14,${alpha})`)
      g.addColorStop(1, 'rgba(0,0,0,0)')
      ctx.fillStyle = g
      ctx.fillRect(cx - r, cy - r, r * 2, r * 2)
    }

    // 细微矿物砂感与极淡竖向拉丝
    for (let i = 0; i < 5200; i++) {
      ctx.fillStyle =
        rand() > 0.5 ? `rgba(255,252,244,${light ? 0.03 : 0.022})` : `rgba(22,18,15,${light ? 0.025 : 0.04})`
      const x = rand() * 768
      const y = rand() * 768
      const len = rand() ** 3 * 160 + 2
      ctx.fillRect(x, y, 1, len)
      if (y + len > 768) ctx.fillRect(x, y - 768, 1, len)
    }

    // 建筑感护墙板极克制竖向榫槽分缝（每周期 2 道，滚动自然连续）
    for (const sx of [0, 384]) {
      ctx.fillStyle = light ? 'rgba(65,54,42,0.11)' : 'rgba(10,8,6,0.34)'
      ctx.fillRect(sx, 0, 2, 768)
      ctx.fillStyle = light ? 'rgba(255,253,248,0.22)' : 'rgba(255,245,232,0.045)'
      ctx.fillRect(sx + 2, 0, 1, 768)
    }

    canvas = next
    backCanvasCache.set(mood, canvas)
  }
  return tile(canvas, anisotropy, true)
}

/** 哑光拉丝黄铜/暗古铜纹理，用于书挡与层板极细收口线。 */
export function createBrassTexture(mood: StageMood, anisotropy: number) {
  const [canvas, ctx] = makeCanvas(128, 128)
  const rand = mulberry32(6103)
  ctx.fillStyle = mood !== 'obsidian' ? '#b89b72' : '#856b4d'
  ctx.fillRect(0, 0, 128, 128)
  for (let y = 0; y < 128; y++) {
    const bright = rand() > 0.5
    const alpha = 0.03 + rand() * 0.06
    ctx.fillStyle = bright ? `rgba(255,244,220,${alpha})` : `rgba(38,26,14,${alpha})`
    ctx.fillRect(0, y, 128, 1)
  }
  const tex = tile(canvas, anisotropy, true)
  return tex
}

/** 日本漫画护封（カバー）凹凸贴图：细微纸肌 + 距书脊约 4% 处的柔韧开封压痕线（スジ入れ）。 */
export function createCoverBumpTexture() {
  const [canvas, ctx] = makeCanvas(256, 384)
  const data = ctx.createImageData(256, 384)
  const rand = mulberry32(4099)
  for (let i = 0; i < data.data.length; i += 4) {
    const px = i / 4
    const x = px % 256
    const y = Math.floor(px / 256)
    // 平装护封不是硬壳深槽，而是一条柔和纤细的折痕压线。
    const crease = Math.exp(-(((x - 10) / 1.45) ** 2))
    const lip = Math.exp(-(((x - 7) / 1.5) ** 2)) * 0.22 + Math.exp(-(((x - 13) / 1.5) ** 2)) * 0.2
    const edgeSoft = Math.min(1, Math.min(x, 255 - x, y, 383 - y) / 3)
    const fiber = (rand() - 0.5) * 18
    const height = clampByte(138 + fiber - crease * 54 + lip * 18 - (1 - edgeSoft) * 14)
    data.data[i] = data.data[i + 1] = data.data[i + 2] = height
    data.data[i + 3] = 255
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}

/** 半哑光 PP 加工护封粗糙度贴图：比硬壳布纹更有细腻清透的覆膜光泽，折痕处略哑光。 */
export function createCoverRoughnessTexture() {
  const [canvas, ctx] = makeCanvas(256, 384)
  const data = ctx.createImageData(256, 384)
  const rand = mulberry32(5501)
  for (let i = 0; i < data.data.length; i += 4) {
    const x = (i / 4) % 256
    const crease = Math.exp(-(((x - 10) / 1.9) ** 2))
    const val = clampByte(116 + (rand() - 0.5) * 16 + crease * 68)
    data.data[i] = data.data[i + 1] = data.data[i + 2] = val
    data.data[i + 3] = 255
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}

/** 日本漫画平装纸芯切口贴图：顶/底含折口（そで）内折缝隙与背胶线，前口含极淡章节出血灰带。 */
export function createPageBlockTextures(isTop: boolean): {
  map: THREE.CanvasTexture
  bumpMap: THREE.CanvasTexture
  dispose: () => void
} {
  const w = isTop ? 256 : 128
  const h = isTop ? 128 : 512
  const [dCanvas, dCtx] = makeCanvas(w, h)
  const [bCanvas, bCtx] = makeCanvas(w, h)
  const rand = mulberry32(isTop ? 9921 : 4483)

  if (isTop) {
    // 再生纸天/地切口：微黄米灰色调，层理比精装白纸更细密柔和。
    for (let y = 0; y < h; y += 1) {
      const shade = 229 + Math.floor(rand() * 20)
      const isDarkLine = rand() > 0.7
      const d = isDarkLine ? 18 : 0
      dCtx.fillStyle = `rgb(${shade - d},${shade - 2 - d},${shade - 6 - d})`
      dCtx.fillRect(0, y, w, 1)

      const bv = isDarkLine ? 96 : 152 + Math.floor(rand() * 76)
      bCtx.fillStyle = `rgb(${bv},${bv},${bv})`
      bCtx.fillRect(0, y, w, 1)
    }
    // 模拟真实漫画顶部能看到的护封折口（そで）双层内折边缝隙（靠近封面前/后两侧内折 ~42%）
    for (const [edgeY, dir] of [
      [0, 1],
      [h - 1, -1],
    ] as const) {
      dCtx.fillStyle = 'rgba(248,244,236,0.92)'
      dCtx.fillRect(0, dir > 0 ? edgeY : edgeY - 5, w * 0.44, 6)
      dCtx.fillStyle = 'rgba(62,48,34,0.46)'
      dCtx.fillRect(0, dir > 0 ? edgeY + 6 : edgeY - 7, w * 0.44, 2)
      dCtx.fillStyle = 'rgba(54,42,30,0.3)'
      dCtx.fillRect(w * 0.44, dir > 0 ? edgeY : edgeY - 3, w * 0.56, 3)
    }
    // 靠近书脊左侧的极细热熔胶脊线（のりしろ）与轻微内阴影
    dCtx.fillStyle = 'rgba(242,236,222,0.88)'
    dCtx.fillRect(0, 0, 5, h)
    const ao = dCtx.createLinearGradient(5, 0, w * 0.2, 0)
    ao.addColorStop(0, 'rgba(62,48,34,0.34)')
    ao.addColorStop(1, 'rgba(62,48,34,0)')
    dCtx.fillStyle = ao
    dCtx.fillRect(5, 0, w * 0.2, h)
  } else {
    // 真实日漫小口切面：微黄再生纸 + 极克制的跨页网点/黑墨出血章节灰带。
    for (let x = 0; x < w; x += 1) {
      const shade = 227 + Math.floor(rand() * 20)
      const isDarkLine = rand() > 0.68
      const d = isDarkLine ? 18 : 0
      const chapterTint =
        (x > 16 && x < 26) || (x > 46 && x < 62) || (x > 84 && x < 92) || (x > 106 && x < 114) ? 10 : 0
      const value = shade - d - chapterTint
      dCtx.fillStyle = `rgb(${value},${value - 2},${value - 6})`
      dCtx.fillRect(x, 0, 1, h)

      const bv = isDarkLine ? 88 : 150 + Math.floor(rand() * 80)
      bCtx.fillStyle = `rgb(${bv},${bv},${bv})`
      bCtx.fillRect(x, 0, 1, h)
    }
    // 偶见的轻淡章节墨边短纹
    for (let i = 0; i < 18; i++) {
      const x = Math.floor(rand() * w)
      const y = Math.floor(rand() * (h - 60))
      const len = 18 + Math.floor(rand() * 90)
      dCtx.fillStyle = 'rgba(42,38,34,0.09)'
      dCtx.fillRect(x, y, 2, len)
    }
    const topAo = dCtx.createLinearGradient(0, 0, 0, 22)
    topAo.addColorStop(0, 'rgba(56,44,32,0.22)')
    topAo.addColorStop(1, 'rgba(56,44,32,0)')
    dCtx.fillStyle = topAo
    dCtx.fillRect(0, 0, w, 22)

    const botAo = dCtx.createLinearGradient(0, h - 22, 0, h)
    botAo.addColorStop(0, 'rgba(56,44,32,0)')
    botAo.addColorStop(1, 'rgba(56,44,32,0.28)')
    dCtx.fillStyle = botAo
    dCtx.fillRect(0, h - 22, w, 22)
  }

  const map = new THREE.CanvasTexture(dCanvas)
  map.colorSpace = THREE.SRGBColorSpace
  const bumpMap = new THREE.CanvasTexture(bCanvas)
  return {
    map,
    bumpMap,
    dispose: () => {
      map.dispose()
      bumpMap.dispose()
    },
  }
}

/** 精装书脊堵头布（花布）斜纹织物贴图 */
export function createHeadbandTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(64, 16)
  for (let x = 0; x < 64; x += 8) {
    ctx.fillStyle = (x / 8) % 2 === 0 ? '#dbd2c3' : '#8b3a3a'
    ctx.fillRect(x, 0, 8, 16)
  }
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

/** 局部 UV 亮光粗糙度贴图：雾面覆膜底色（~0.76），标题框、纹章与饰带区域压至镜面亮光（~0.14）。 */
export function createSpotUvRoughnessTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 384)
  ctx.fillStyle = '#c2c2c2'
  ctx.fillRect(0, 0, 256, 384)
  // 标题区与几何边框采用亮面 UV 涂层
  ctx.fillStyle = '#242424'
  ctx.fillRect(26, 26, 204, 68)
  ctx.strokeStyle = '#242424'
  ctx.lineWidth = 4
  ctx.strokeRect(14, 14, 228, 356)
  // 中央装饰圆环与底部标带
  ctx.beginPath()
  ctx.arc(128, 206, 56, 0, Math.PI * 2)
  ctx.stroke()
  ctx.fillRect(26, 326, 120, 18)
  // 细小书脊压痕略哑光
  ctx.fillStyle = '#dcdcdc'
  ctx.fillRect(9, 0, 3, 384)
  return new THREE.CanvasTexture(canvas)
}

/** 书脊阅读折痕凹凸贴图：平装翻阅后靠近装订线产生的细微竖向压槽。 */
export function createSpineCreaseBumpTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(128, 384)
  const data = ctx.createImageData(128, 384)
  const rand = mulberry32(8191)
  for (let i = 0; i < data.data.length; i += 4) {
    const x = (i / 4) % 128
    const groove1 = Math.exp(-(((x - 24) / 2.2) ** 2))
    const groove2 = Math.exp(-(((x - 48) / 1.8) ** 2)) * 0.65
    const groove3 = Math.exp(-(((x - 104) / 2.2) ** 2)) * 0.85
    const fiber = (rand() - 0.5) * 14
    const h = clampByte(142 + fiber - (groove1 + groove2 + groove3) * 74)
    data.data[i] = data.data[i + 1] = data.data[i + 2] = h
    data.data[i + 3] = 255
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}

/** 书口印刷（三面彩边/斜纹/菱格）贴图，保留微弱纸芯横纹以免显得像塑料块。 */
export function createForeEdgeTexture(
  style: 'tinted' | 'striped' | 'patterned',
  mainHex: string,
  accentHex: string,
): { map: THREE.CanvasTexture; dispose: () => void } {
  const w = 128
  const h = 512
  const [canvas, ctx] = makeCanvas(w, h)
  ctx.fillStyle = mainHex
  ctx.fillRect(0, 0, w, h)
  if (style === 'striped') {
    ctx.fillStyle = accentHex
    for (let y = -128; y < h + 128; y += 36) {
      ctx.beginPath()
      ctx.moveTo(0, y)
      ctx.lineTo(w, y - 42)
      ctx.lineTo(w, y - 26)
      ctx.lineTo(0, y + 16)
      ctx.closePath()
      ctx.fill()
    }
  } else if (style === 'patterned') {
    ctx.fillStyle = accentHex
    for (let y = 16; y < h; y += 44) {
      for (const x of [32, 96]) {
        ctx.beginPath()
        ctx.moveTo(x, y - 14)
        ctx.lineTo(x + 14, y)
        ctx.lineTo(x, y + 14)
        ctx.lineTo(x - 14, y)
        ctx.closePath()
        ctx.fill()
      }
      ctx.fillRect(0, y + 20, w, 2)
    }
  }
  // 叠加细腻纸层竖线，保留纸张真实叠压触感
  const rand = mulberry32(4321)
  for (let x = 0; x < w; x += 2) {
    ctx.fillStyle = rand() > 0.5 ? 'rgba(255,250,240,0.12)' : 'rgba(20,14,10,0.14)'
    ctx.fillRect(x, 0, 1, h)
  }
  const map = new THREE.CanvasTexture(canvas)
  map.colorSpace = THREE.SRGBColorSpace
  return { map, dispose: () => map.dispose() }
}

/** 暖灰接触环境光遮蔽条：书底柔和贴合木板，避免死黑边界。 */
export function createContactAoTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 128)
  const data = ctx.createImageData(256, 128)
  for (let y = 0; y < 128; y++) {
    for (let x = 0; x < 256; x++) {
      const dx = Math.max(0, Math.abs(x - 127.5) - 96) / 14
      const dy = Math.max(0, Math.abs(y - 63.5) - 18) / 20
      const i = (y * 256 + x) * 4
      data.data[i] = 28
      data.data[i + 1] = 20
      data.data[i + 2] = 14
      const distance = dx * dx + dy * dy
      data.data[i + 3] = 154 * Math.exp(-distance * 4) + 101 * Math.exp(-distance)
    }
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}
