import type { StageMood } from './types'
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

/** 按纹理的物理长度平铺，颜色贴图和高度贴图分别使用 sRGB 与线性采样。 */
function tile(canvas: HTMLCanvasElement, anisotropy: number, color = true) {
  const texture = new THREE.CanvasTexture(canvas)
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping
  texture.anisotropy = anisotropy
  if (color) texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

/** 同一块木皮连续包覆层板和前沿；长短纤维共享生长走向，不按面压缩纹理。 */
export function createWoodShelfTextures(mood: StageMood, anisotropy: number) {
  const w = 1536
  const h = 640
  const [canvas, ctx] = makeCanvas(w, h)
  const [relief, reliefCtx] = makeCanvas(w, h)
  const diffuse = ctx.createImageData(w, h)
  const height = reliefCtx.createImageData(w, h)
  const rand = mulberry32(7184)
  const oak = mood === 'alabaster'
  const base = oak ? [196, 170, 139] : [106, 81, 66]
  const fibers = Array.from({ length: h * 2 }, () => rand() - 0.5)
  const tau = Math.PI * 2
  for (let x = 0; x < w; x++) {
    const u = (x / w) * tau
    const drift = Math.sin(u) * 4.5 + Math.sin(u * 2 + 1.8) * 2.4 + Math.sin(u * 6) * 0.45
    for (let y = 0; y < h; y++) {
      const v = y + drift * Math.sin(y * 0.032) + Math.sin(3 * u + y * 0.014) * 2.3
      const grain = Math.sin(v * 0.32 + Math.sin(v * 0.08) * 2.1 + Math.sin(u + v * 0.05))
      const line = fibers[Math.floor(v * 2 + fibers.length) % fibers.length]
      const pores = Math.max(0, line - 0.22) * (0.5 + 0.5 * Math.cos(35 * u + y))
      const tone = grain * 4 + Math.sin(v * 0.068) * 6 + line * 18 - pores * 58 + (rand() - 0.5) * 9
      const i = (y * w + x) * 4
      for (let c = 0; c < 3; c++) {
        diffuse.data[i + c] = base[c] + tone
        height.data[i + c] = 132 + tone * 2
      }
      diffuse.data[i + 3] = height.data[i + 3] = 255
    }
  }
  ctx.putImageData(diffuse, 0, 0)
  reliefCtx.putImageData(height, 0, 0)
  const map = tile(canvas, anisotropy)
  const bumpMap = tile(relief, anisotropy, false)
  return {
    map,
    bumpMap,
    dispose() {
      map.dispose()
      bumpMap.dispose()
    },
  }
}

/** 低对比度的竖向木皮背板，退到封面和书脊之后。 */
export function createBackPanelTexture(mood: StageMood, anisotropy: number) {
  const [canvas, ctx] = makeCanvas(768, 768)
  const rand = mulberry32(1001)
  ctx.fillStyle = mood === 'alabaster' ? '#e0d8cb' : '#514a44'
  ctx.fillRect(0, 0, 768, 768)
  for (let i = 0; i < 6800; i++) {
    ctx.fillStyle = rand() > 0.52 ? 'rgba(255,252,238,0.035)' : 'rgba(40,32,25,0.035)'
    const x = rand() * 768
    const y = rand() * 768
    const length = rand() ** 3 * 274 + 2
    ctx.fillRect(x, y, 1, length)
    if (y + length > 768) ctx.fillRect(x, y - 768, 1, length)
  }
  return tile(canvas, anisotropy)
}

/** 哑光书衣保留纸纤维和折痕，不用亮膜或金属涂层。 */
export function createCoverBumpTexture() {
  const [canvas, ctx] = makeCanvas(256, 384)
  const data = ctx.createImageData(256, 384)
  const rand = mulberry32(4099)
  for (let i = 0; i < data.data.length; i += 4) {
    const x = (i / 4) % 256
    const fold = Math.max(0, 1 - Math.abs(x - 10) / 3)
    const height = 138 + (rand() - 0.5) * 42 - fold * 84
    data.data[i] = data.data[i + 1] = data.data[i + 2] = height
    data.data[i + 3] = 255
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}

/** 书口千层纸页漫反射 + 凹凸条纹贴图 */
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
    // Pages run along X; thickness stacks along Y
    for (let y = 0; y < h; y += 1) {
      const shade = 212 + Math.floor(rand() * 32)
      const isDarkLine = rand() > 0.72
      const d = isDarkLine ? 24 : 0
      dCtx.fillStyle = `rgb(${shade - d},${shade - 7 - d},${shade - 18 - d})`
      dCtx.fillRect(0, y, w, 1)

      const bv = isDarkLine ? 85 : 155 + Math.floor(rand() * 85)
      bCtx.fillStyle = `rgb(${bv},${bv},${bv})`
      bCtx.fillRect(0, y, w, 1)
    }
    // Natural spine-side gutter ambient occlusion
    const ao = dCtx.createLinearGradient(0, 0, w * 0.25, 0)
    ao.addColorStop(0, 'rgba(65,50,35,0.42)')
    ao.addColorStop(1, 'rgba(65,50,35,0)')
    dCtx.fillStyle = ao
    dCtx.fillRect(0, 0, w * 0.25, h)
  } else {
    // Fore-edge: pages run vertically along Y; stacked along X
    for (let x = 0; x < w; x += 1) {
      const shade = 215 + Math.floor(rand() * 30)
      const isDarkLine = rand() > 0.7
      const d = isDarkLine ? 22 : 0
      dCtx.fillStyle = `rgb(${shade - d},${shade - 7 - d},${shade - 18 - d})`
      dCtx.fillRect(x, 0, 1, h)

      const bv = isDarkLine ? 80 : 150 + Math.floor(rand() * 90)
      bCtx.fillStyle = `rgb(${bv},${bv},${bv})`
      bCtx.fillRect(x, 0, 1, h)
    }
    // Subtle top/bottom cover shadow
    const topAo = dCtx.createLinearGradient(0, 0, 0, 32)
    topAo.addColorStop(0, 'rgba(60,48,36,0.34)')
    topAo.addColorStop(1, 'rgba(60,48,36,0)')
    dCtx.fillStyle = topAo
    dCtx.fillRect(0, 0, w, 32)

    const botAo = dCtx.createLinearGradient(0, h - 32, 0, h)
    botAo.addColorStop(0, 'rgba(60,48,36,0)')
    botAo.addColorStop(1, 'rgba(60,48,36,0.38)')
    dCtx.fillStyle = botAo
    dCtx.fillRect(0, h - 32, w, 32)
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
    ctx.fillStyle = (x / 8) % 2 === 0 ? '#d8cfc0' : '#8b3a3a'
    ctx.fillRect(x, 0, 8, 16)
  }
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

/** 书底是一条窄矩形，边缘向外扩散。抬书时由实例逐渐淡出。 */
export function createContactAoTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 128)
  const data = ctx.createImageData(256, 128)
  for (let y = 0; y < 128; y++) {
    for (let x = 0; x < 256; x++) {
      const dx = Math.max(0, Math.abs(x - 127.5) - 96) / 12
      const dy = Math.max(0, Math.abs(y - 63.5) - 18) / 18
      data.data[(y * 256 + x) * 4 + 3] = 255 * Math.exp(-dx * dx - dy * dy)
    }
  }
  ctx.putImageData(data, 0, 0)
  return new THREE.CanvasTexture(canvas)
}
