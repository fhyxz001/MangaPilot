import * as THREE from 'three'
import type { Quality } from '../shelfState'
import type { StageMood } from '../types'
import { createBooks } from './books'
import { createEnvironment } from './environment'
import { createInteraction } from './interaction'
import type { BookSlot } from './layout'

type Events = Pick<Parameters<typeof createInteraction>[0], 'hover' | 'select' | 'openSpine' | 'openWall'>

/** 一个挂载周期只创建一个上下文；换画质或目录时重建其内部资源。 */
export function createStoreScene(
  canvas: HTMLCanvasElement,
  wall: HTMLCanvasElement,
  events: Events,
  fallback: () => void,
) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false })
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  let books: ReturnType<typeof createBooks> | undefined
  let controls: ReturnType<typeof createInteraction> | undefined
  let environment: ReturnType<typeof createEnvironment> | undefined
  let observer: ResizeObserver | undefined
  let raf = 0
  let last = 0
  let disposed = false

  function invalidate() {
    if (!disposed && !raf) raf = requestAnimationFrame(draw)
  }
  function draw(time: number) {
    raf = 0
    if (disposed || !canvas.clientWidth || !canvas.clientHeight) return
    try {
      const booksMoved = controls?.update(Math.min(0.05, (time - last) / 1000))
      if (booksMoved && renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
      last = time
      books?.update(camera)
      renderer.render(scene, camera)
    } catch {
      fallback()
    }
  }
  function resize() {
    const { clientWidth: width, clientHeight: height } = canvas
    if (!width || !height || disposed) return
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    renderer.setSize(width, height, false)
    invalidate()
  }
  function clear() {
    controls?.dispose()
    controls = undefined
    books?.dispose()
    books = undefined
    environment?.dispose()
    environment = undefined
    scene.clear()
  }
  function rebuild(slots: BookSlot[], quality: Quality, mood: StageMood) {
    clear()
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, { low: 1, standard: 1.5, high: 2 }[quality]))
    renderer.shadowMap.enabled = quality !== 'low'
    // 投影光源固定，镜头运动、封面和墙贴更新不改变投影轮廓。
    renderer.shadowMap.autoUpdate = false
    renderer.shadowMap.needsUpdate = renderer.shadowMap.enabled
    renderer.shadowMap.type = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
    environment = createEnvironment(scene, quality, mood, wall, slots)
    books = createBooks(scene, slots, quality, invalidate)
    controls = createInteraction({ ...events, canvas, camera, scene, targets: books.targets, invalidate })
    resize()
    return controls
  }
  function lost(event: Event) {
    event.preventDefault()
    fallback()
  }
  canvas.addEventListener('webglcontextlost', lost)
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(resize)
    observer.observe(canvas)
  } else window.addEventListener('resize', resize)

  return {
    rebuild,
    refreshWall() {
      environment?.refreshWall()
      invalidate()
    },
    dispose() {
      if (disposed) return
      disposed = true
      cancelAnimationFrame(raf)
      observer?.disconnect()
      window.removeEventListener('resize', resize)
      canvas.removeEventListener('webglcontextlost', lost)
      clear()
      renderer.dispose()
      renderer.forceContextLoss()
    },
  }
}
