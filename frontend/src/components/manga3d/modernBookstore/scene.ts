import * as THREE from 'three'
import type { Quality } from '../shelfState'
import type { StageMood } from '../types'
import { createBooks } from './books'
import { createEnvironment } from './environment'
import { createInteraction } from './interaction'
import type { BookSlot } from './layout'

type Events = Pick<Parameters<typeof createInteraction>[0], 'hover' | 'select' | 'change'>

/** 一个挂载周期只创建一个上下文；换画质或目录时重建其内部资源。 */
export function createStoreScene(canvas: HTMLCanvasElement, events: Events, fallback: () => void) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false })
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  let books: ReturnType<typeof createBooks> | undefined
  let controls: ReturnType<typeof createInteraction> | undefined
  let clearEnvironment: (() => void) | undefined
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
      controls?.update(Math.min(0.05, (time - last) / 1000))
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
    clearEnvironment?.()
    clearEnvironment = undefined
    scene.clear()
  }
  function rebuild(slots: BookSlot[], quality: Quality, mood: StageMood) {
    clear()
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, { low: 1, standard: 1.5, high: 2 }[quality]))
    renderer.shadowMap.enabled = quality !== 'low'
    renderer.shadowMap.type = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
    clearEnvironment = createEnvironment(scene, quality, mood)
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
