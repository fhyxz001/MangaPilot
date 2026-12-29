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

/** Smooth 1D periodic value noise for seamless horizontal wood/plaster tiling */
function periodicNoise1D(x: number, period: number, seed: number): number {
  const xi = Math.floor(x)
  const xf = x - xi
  const u = xf * xf * (3 - 2 * xf)
  const h = (n: number) => {
    const k = ((n % period) + period) % period
    const s = Math.sin(k * 127.1 + seed * 311.7) * 43758.5453123
    return s - Math.floor(s)
  }
  return h(xi) * (1 - u) + h(xi + 1) * u
}

export interface WoodTextureSet {
  map: THREE.CanvasTexture
  bumpMap: THREE.CanvasTexture
  roughnessMap: THREE.CanvasTexture
  dispose: () => void
}

/** 生成可无缝横向平铺的实木书架纹理（橡木暖白 / 胡桃木暗夜） */
export function createWoodShelfTextures(mood: 'obsidian' | 'alabaster', maxAniso = 4): WoodTextureSet {
  const w = 1024
  const h = 512
  const [diffCanvas, dCtx] = makeCanvas(w, h)
  const [bumpCanvas, bCtx] = makeCanvas(w, h)
  const [roughCanvas, rCtx] = makeCanvas(w, h)

  const isLight = mood === 'alabaster'
  const dImg = dCtx.createImageData(w, h)
  const bImg = bCtx.createImageData(w, h)
  const rImg = rCtx.createImageData(w, h)

  // Base wood tones: natural Japanese white oak vs rich oiled American walnut
  const cLight = isLight ? [214, 189, 152] : [92, 62, 42]
  const cMid = isLight ? [190, 160, 120] : [64, 42, 28]
  const cDark = isLight ? [146, 114, 78] : [36, 22, 15]

  const plankCount = 3
  const plankH = h / plankCount

  for (let y = 0; y < h; y += 1) {
    const plankIdx = Math.floor(y / plankH)
    const plankLocal = (y % plankH) / plankH
    const plankSeam = Math.min(plankLocal, 1 - plankLocal)
    const seamDark = plankSeam < 0.018 ? plankSeam / 0.018 : 1.0
    const plankTint = ((plankIdx * 17) % 5) * 0.018 - 0.036

    for (let x = 0; x < w; x += 1) {
      const u = x / w
      const v = y / h
      const warp =
        periodicNoise1D(u * 6 + plankIdx * 3.1, 6, 11 + plankIdx * 7) * 0.12 +
        periodicNoise1D(u * 14 + v * 2.2, 14, 31 + plankIdx * 5) * 0.045
      const ringCoord = (v * 26 + warp * 9.5 + plankIdx * 4.3)
      const grain = Math.sin(ringCoord * Math.PI * 2) * 0.5 + 0.5
      const fine =
        periodicNoise1D(u * 48 + y * 0.08, 48, 73 + plankIdx) * 0.5 +
        periodicNoise1D(u * 120 + y * 0.15, 120, 97) * 0.5

      // Subtle elongated open-pore streaks
      const poreNoise = periodicNoise1D(u * 22 + plankIdx * 5.7, 22, 151 + y * 0.7)
      const pore = poreNoise > 0.8 ? (poreNoise - 0.8) / 0.2 : 0

      let t = grain * 0.52 + fine * 0.34 + 0.08 + plankTint
      t = Math.max(0, Math.min(1, t - pore * 0.28))

      let r: number
      let g: number
      let b: number
      if (t < 0.5) {
        const k = t * 2
        r = cDark[0] + (cMid[0] - cDark[0]) * k
        g = cDark[1] + (cMid[1] - cDark[1]) * k
        b = cDark[2] + (cMid[2] - cDark[2]) * k
      } else {
        const k = (t - 0.5) * 2
        r = cMid[0] + (cLight[0] - cMid[0]) * k
        g = cMid[1] + (cLight[1] - cMid[1]) * k
        b = cMid[2] + (cLight[2] - cMid[2]) * k
      }

      const seamMul = 0.62 + seamDark * 0.38
      const idx = (y * w + x) * 4
      dImg.data[idx] = Math.round(r * seamMul)
      dImg.data[idx + 1] = Math.round(g * seamMul)
      dImg.data[idx + 2] = Math.round(b * seamMul)
      dImg.data[idx + 3] = 255

      const bump = Math.round(Math.max(0, Math.min(255, (0.52 + grain * 0.2 + fine * 0.16 - pore * 0.38) * seamMul * 255)))
      bImg.data[idx] = bump
      bImg.data[idx + 1] = bump
      bImg.data[idx + 2] = bump
      bImg.data[idx + 3] = 255

      // Oiled walnut is slightly glossier than matte white oak
      const baseRough = isLight ? 0.64 : 0.42
      const roughVal = Math.max(0.22, Math.min(0.92, baseRough + (1 - grain) * 0.14 + pore * 0.2))
      const roughByte = Math.round(roughVal * 255)
      rImg.data[idx] = roughByte
      rImg.data[idx + 1] = roughByte
      rImg.data[idx + 2] = roughByte
      rImg.data[idx + 3] = 255
    }
  }

  dCtx.putImageData(dImg, 0, 0)
  bCtx.putImageData(bImg, 0, 0)
  rCtx.putImageData(rImg, 0, 0)

  const configure = (canvas: HTMLCanvasElement, isColor: boolean) => {
    const tex = new THREE.CanvasTexture(canvas)
    tex.wrapS = THREE.RepeatWrapping
    tex.wrapT = THREE.RepeatWrapping
    tex.repeat.set(6, 1)
    tex.anisotropy = maxAniso
    if (isColor) tex.colorSpace = THREE.SRGBColorSpace
    return tex
  }

  const map = configure(diffCanvas, true)
  const bumpMap = configure(bumpCanvas, false)
  const roughnessMap = configure(roughCanvas, false)

  return {
    map,
    bumpMap,
    roughnessMap,
    dispose: () => {
      map.dispose()
      bumpMap.dispose()
      roughnessMap.dispose()
    },
  }
}

/** 生成无缝横向平铺的建筑格栅背墙纹理 */
export function createBackWallTextures(mood: 'obsidian' | 'alabaster', maxAniso = 4): WoodTextureSet {
  const w = 1024
  const h = 512
  const [diffCanvas, dCtx] = makeCanvas(w, h)
  const [bumpCanvas, bCtx] = makeCanvas(w, h)
  const [roughCanvas, rCtx] = makeCanvas(w, h)

  const isLight = mood === 'alabaster'
  const slats = 16
  const slatW = w / slats

  const dImg = dCtx.createImageData(w, h)
  const bImg = bCtx.createImageData(w, h)
  const rImg = rCtx.createImageData(w, h)

  // Soft, low-contrast warm-linen architectural slats vs refined smoked-espresso slat wall
  const baseHi = isLight ? [232, 226, 217] : [48, 42, 39]
  const baseLo = isLight ? [218, 211, 200] : [28, 24, 23]

  for (let y = 0; y < h; y += 1) {
    const v = y / h
    // Gentle architectural top-to-bottom light falloff
    const vertTone = isLight ? 1.03 - v * 0.08 : 1.12 - v * 0.24
    for (let x = 0; x < w; x += 1) {
      const u = x / w
      const slatPos = (x % slatW) / slatW
      // Refined narrow groove between broad, calm vertical panels
      const gap = 0.085
      let prof = 0
      let shade = 1
      if (slatPos > gap && slatPos < 1 - gap) {
        const inner = (slatPos - gap) / (1 - gap * 2)
        prof = 0.8 + Math.sin(inner * Math.PI) * 0.2
        shade = 0.96 + Math.sin(inner * Math.PI) * 0.05 - (inner < 0.05 ? 0.025 : 0)
      } else {
        prof = 0.28
        shade = isLight ? 0.9 : 0.68
      }

      const grain = periodicNoise1D(u * 64 + y * 0.03, 64, 211) * 0.035 - 0.017
      const micro = periodicNoise1D(u * 180 + y * 0.4, 180, 307) * 0.022 - 0.011
      const k = Math.max(0, Math.min(1, prof * 0.88 + grain + micro))
      const r = (baseLo[0] + (baseHi[0] - baseLo[0]) * k) * shade * vertTone
      const g = (baseLo[1] + (baseHi[1] - baseLo[1]) * k) * shade * vertTone
      const b = (baseLo[2] + (baseHi[2] - baseLo[2]) * k) * shade * vertTone

      const idx = (y * w + x) * 4
      dImg.data[idx] = Math.round(Math.max(0, Math.min(255, r)))
      dImg.data[idx + 1] = Math.round(Math.max(0, Math.min(255, g)))
      dImg.data[idx + 2] = Math.round(Math.max(0, Math.min(255, b)))
      dImg.data[idx + 3] = 255

      const bump = Math.round(Math.max(0, Math.min(255, prof * 255)))
      bImg.data[idx] = bump
      bImg.data[idx + 1] = bump
      bImg.data[idx + 2] = bump
      bImg.data[idx + 3] = 255

      const roughByte = Math.round((isLight ? 0.88 - prof * 0.08 : 0.82 - prof * 0.14) * 255)
      rImg.data[idx] = roughByte
      rImg.data[idx + 1] = roughByte
      rImg.data[idx + 2] = roughByte
      rImg.data[idx + 3] = 255
    }
  }

  dCtx.putImageData(dImg, 0, 0)
  bCtx.putImageData(bImg, 0, 0)
  rCtx.putImageData(rImg, 0, 0)

  const configure = (canvas: HTMLCanvasElement, isColor: boolean) => {
    const tex = new THREE.CanvasTexture(canvas)
    tex.wrapS = THREE.RepeatWrapping
    tex.wrapT = THREE.ClampToEdgeWrapping
    tex.repeat.set(6, 1)
    tex.anisotropy = maxAniso
    if (isColor) tex.colorSpace = THREE.SRGBColorSpace
    return tex
  }

  const map = configure(diffCanvas, true)
  const bumpMap = configure(bumpCanvas, false)
  const roughnessMap = configure(roughCanvas, false)

  return {
    map,
    bumpMap,
    roughnessMap,
    dispose: () => {
      map.dispose()
      bumpMap.dispose()
      roughnessMap.dispose()
    },
  }
}

/** 书封特种铜版纸/哑光压纹微粒凹凸与局部 UV 光泽贴图（上哑光 + 腰封光面） */
export function createCoverSurfaceTextures(): {
  bumpMap: THREE.CanvasTexture
  roughnessMap: THREE.CanvasTexture
  dispose: () => void
} {
  const w = 256
  const h = 384
  const [bumpCanvas, bCtx] = makeCanvas(w, h)
  const [roughCanvas, rCtx] = makeCanvas(w, h)

  const bImg = bCtx.createImageData(w, h)
  const rImg = rCtx.createImageData(w, h)
  const rand = mulberry32(4099)

  // Obi band sits around bottom 138/860..26/860 => in texture V top-down: ~0.84..0.97
  for (let y = 0; y < h; y += 1) {
    const v = y / h
    const inObi = v >= 0.838 && v <= 0.97
    const obiEdge = Math.abs(v - 0.838) < 0.008 || Math.abs(v - 0.97) < 0.008
    for (let x = 0; x < w; x += 1) {
      const u = x / w
      // Subtle linen/paper fiber grain
      const fiber =
        (rand() - 0.5) * 0.18 +
        Math.sin(y * 1.4) * 0.025 +
        Math.sin(x * 1.1) * 0.02
      // Hardcover spine hinge groove along left edge (~5% of cover width)
      const grooveCenter = 0.048
      const distGroove = Math.abs(u - grooveCenter)
      const groove = distGroove < 0.016 ? -(1 - distGroove / 0.016) * 0.55 : 0
      const stepObi = obiEdge ? 0.25 : inObi ? 0.14 : 0

      const bumpByte = Math.round(
        Math.max(0, Math.min(255, (0.56 + fiber + groove + stepObi) * 255)),
      )
      // Jacket paper is satin-matte (~0.48), obi belly band slightly smoother coated stock (~0.28)
      const roughBase = inObi ? 0.3 : 0.46
      const roughVal = Math.max(0.18, Math.min(0.86, roughBase + (rand() - 0.5) * 0.08 + (groove < 0 ? 0.22 : 0)))
      const roughByte = Math.round(roughVal * 255)

      const idx = (y * w + x) * 4
      bImg.data[idx] = bumpByte
      bImg.data[idx + 1] = bumpByte
      bImg.data[idx + 2] = bumpByte
      bImg.data[idx + 3] = 255

      rImg.data[idx] = roughByte
      rImg.data[idx + 1] = roughByte
      rImg.data[idx + 2] = roughByte
      rImg.data[idx + 3] = 255
    }
  }

  bCtx.putImageData(bImg, 0, 0)
  rCtx.putImageData(rImg, 0, 0)

  const bumpMap = new THREE.CanvasTexture(bumpCanvas)
  const roughnessMap = new THREE.CanvasTexture(roughCanvas)
  return {
    bumpMap,
    roughnessMap,
    dispose: () => {
      bumpMap.dispose()
      roughnessMap.dispose()
    },
  }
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

/** 书本与木质层板接触的软环境光遮蔽贴图 */
export function createContactAoTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 128)
  const g = ctx.createRadialGradient(128, 64, 10, 128, 64, 118)
  g.addColorStop(0, 'rgba(12,8,4,0.82)')
  g.addColorStop(0.45, 'rgba(12,8,4,0.42)')
  g.addColorStop(0.8, 'rgba(12,8,4,0.12)')
  g.addColorStop(1, 'rgba(12,8,4,0)')
  ctx.fillStyle = g
  ctx.save()
  ctx.scale(1, 0.52)
  ctx.fillRect(0, 0, 256, 256)
  ctx.restore()
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

/** 书架左右边缘柔和渐隐遮罩（营造无边无限延伸感） */
export function createEdgeFadeShader(mood: 'obsidian' | 'alabaster'): THREE.ShaderMaterial {
  const col = mood === 'alabaster' ? new THREE.Color('#eae4d9') : new THREE.Color('#0c0b0e')
  return new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: col },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColor;
      varying vec2 vUv;
      void main() {
        // Delicate atmospheric vignette fading the outer edges into infinity while keeping books crisp
        float leftFade = smoothstep(0.14, 0.0, vUv.x);
        float rightFade = smoothstep(0.86, 1.0, vUv.x);
        float alpha = pow(max(leftFade, rightFade), 1.8) * 0.62;
        gl_FragColor = vec4(uColor, alpha);
      }
    `,
    transparent: true,
    depthWrite: false,
  })
}
