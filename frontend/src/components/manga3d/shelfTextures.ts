import * as THREE from 'three'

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

/** 冲孔背板一张贴图覆盖的世界尺寸；背板 UV 与滚动换算共用。 */
export const PEGBOARD_SPAN = 4
let pegboardCanvases: { map: HTMLCanvasElement; bump: HTMLCanvasElement } | undefined

/**
 * 日系钢架冲孔背板：每张含一根开槽立柱与 19 列冲孔，四边可无缝平铺。
 * 底色接近白色，明暗交给材质颜色和顶点遮蔽，昼夜共用同一对画布。
 */
export function createPegboardTextures(anisotropy: number) {
  if (!pegboardCanvases) {
    const size = 1024
    const count = 20
    const step = size / count
    const [map, ctx] = makeCanvas(size, size)
    // 凹凸只需表现孔位和立柱轮廓，半尺寸即可
    const [bump, relief] = makeCanvas(size / 2, size / 2)
    relief.scale(0.5, 0.5)
    const disc = (target: CanvasRenderingContext2D, color: string, x: number, y: number, r: number) => {
      target.fillStyle = color
      target.beginPath()
      target.arc(x, y, r, 0, Math.PI * 2)
      target.fill()
    }
    ctx.fillStyle = '#f3f5f8'
    ctx.fillRect(0, 0, size, size)
    relief.fillStyle = '#b4b4b4'
    relief.fillRect(0, 0, size, size)

    // 冲孔：右下侧留一圈受光翻边，孔内深色；对比压低，不与封面争抢注意力
    for (let row = 0; row < count; row++) {
      for (let column = 1; column < count; column++) {
        const x = (column + 0.5) * step
        const y = (row + 0.5) * step
        disc(ctx, 'rgba(255,255,255,0.7)', x + 1.3, y + 1.3, 6.4)
        disc(ctx, 'rgba(70,82,100,0.46)', x, y, 5.8)
        disc(relief, '#5c5c5c', x, y, 6)
      }
    }

    // 立柱投在背板上的阴影：主光来自左侧，右边更宽
    const shadow = ctx.createLinearGradient(step, 0, step * 1.7, 0)
    shadow.addColorStop(0, 'rgba(24,31,43,0.4)')
    shadow.addColorStop(1, 'rgba(24,31,43,0)')
    ctx.fillStyle = shadow
    ctx.fillRect(step, 0, step * 0.7, size)
    const edge = ctx.createLinearGradient(size - 10, 0, size, 0)
    edge.addColorStop(0, 'rgba(24,31,43,0)')
    edge.addColorStop(1, 'rgba(24,31,43,0.26)')
    ctx.fillStyle = edge
    ctx.fillRect(size - 10, 0, 10, size)

    // 开槽钢立柱：两侧折边受光，槽孔成对等距
    const rail = ctx.createLinearGradient(0, 0, step, 0)
    rail.addColorStop(0, '#8b95a3')
    rail.addColorStop(0.1, '#667080')
    rail.addColorStop(0.86, '#59626f')
    rail.addColorStop(1, '#3f4752')
    ctx.fillStyle = rail
    ctx.fillRect(0, 0, step, size)
    relief.fillStyle = '#e4e4e4'
    relief.fillRect(0, 0, step, size)
    for (let row = 0; row < count; row++) {
      const y = (row + 0.5) * step - 11
      for (const x of [step * 0.27, step * 0.6]) {
        ctx.fillStyle = '#a2acb9'
        ctx.fillRect(x + 1, y + 1, 7, 22)
        ctx.fillStyle = '#242a33'
        ctx.fillRect(x, y, 7, 22)
        relief.fillStyle = '#4a4a4a'
        relief.fillRect(x, y, 7, 22)
      }
    }
    pegboardCanvases = { map, bump }
  }
  const map = tile(pegboardCanvases.map, anisotropy)
  const bumpMap = tile(pegboardCanvases.bump, anisotropy, false)
  return {
    map,
    bumpMap,
    dispose() {
      map.dispose()
      bumpMap.dispose()
    },
  }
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

/** 冷灰接触环境光遮蔽条：书底柔和贴合钢制层板，避免死黑边界。 */
export function createContactAoTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 128)
  const data = ctx.createImageData(256, 128)
  for (let y = 0; y < 128; y++) {
    for (let x = 0; x < 256; x++) {
      const dx = Math.max(0, Math.abs(x - 127.5) - 96) / 14
      const dy = Math.max(0, Math.abs(y - 63.5) - 18) / 20
      const i = (y * 256 + x) * 4
      data.data[i] = 12
      data.data[i + 1] = 16
      data.data[i + 2] = 23
      const distance = dx * dx + dy * dy
      data.data[i + 3] = 154 * Math.exp(-distance * 4) + 101 * Math.exp(-distance)
    }
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}
