import * as THREE from 'three'
import { sampleShelfFrame } from '../shelfMetrics'
import type { ExploreSort, Quality, StoreFinish } from '../shelfState'
import type { ShelfRuntime } from '../shelfRuntime'
import type { StageMood } from '../types'
import { createBooks } from './books'
import { createEnvironment } from './environment'
import { createInteraction } from './interaction'
import type { BookSlot } from './layout'
import type { StandeeImage } from './wallStickers'

type Events = Pick<
  Parameters<typeof createInteraction>[0],
  'hover' | 'select' | 'openSpine' | 'openDisplay' | 'openWall' | 'openStandee' | 'changeExploreSort'
>

/** 只拥有本层的建筑、展品、镜头和事件，不持有渲染器的销毁权。 */
export function createStoreScene(
  runtime: ShelfRuntime,
  host: HTMLElement,
  wall: HTMLCanvasElement,
  events: Events,
  fallback: () => void,
  initialQuality: Quality,
  paused: boolean,
) {
  const layer = runtime.attach(host, { draw, resize, fallback }, initialQuality, paused)
  if (!layer) throw new Error('WebGL2 unavailable')
  const { renderer, invalidate, resolution, setViewport } = layer
  const canvas = renderer.domElement
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(56, 1, 0.04, 35)
  let books: ReturnType<typeof createBooks> | undefined
  let controls: ReturnType<typeof createInteraction> | undefined
  let environment: ReturnType<typeof createEnvironment> | undefined
  let previousQuality: Quality | undefined
  let previousMood: StageMood | undefined
  let previousFinish: StoreFinish | undefined
  const lastPose = new THREE.Matrix4()
  let lastFov = 0
  let previousSlots: BookSlot[] | undefined
  let last = 0
  let disposed = false

  function draw(time: number) {
    if (disposed || !canvas.clientWidth || !canvas.clientHeight) return
    const booksMoved = controls?.update(Math.min(0.05, (time - last) / 1000), time)
    resolution(lastFov !== 0 && (lastFov !== camera.fov || !lastPose.equals(camera.matrixWorld)))
    lastPose.copy(camera.matrixWorld)
    lastFov = camera.fov
    if (booksMoved && renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
    last = time
    books?.update(camera, time)
    renderer.render(scene, camera)
    if (import.meta.env.DEV) sampleShelfFrame('modern-bookstore', renderer.info, renderer.getPixelRatio())
    controls?.afterDraw()
  }
  function resize() {
    const { clientWidth: width, clientHeight: height } = canvas
    if (!width || !height || disposed) return
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    setViewport(width, height, previousQuality ?? initialQuality)
  }
  function reconcile(
    slots: BookSlot[],
    quality: Quality,
    mood: StageMood,
    pinIds?: ReadonlySet<string>,
    finish?: StoreFinish,
    standee?: StandeeImage,
    exploreSort: ExploreSort = 'sortpoint',
    exploreLoading = false,
  ) {
    runtime.covers.setQuality(quality)
    // 中性电影级色调映射忠实还原漫画封面色彩，同时避免高光过曝带来的塑料感。
    renderer.toneMapping = THREE.NeutralToneMapping
    renderer.toneMappingExposure = mood === 'obsidian' ? 0.94 : mood === 'afternoon' ? 1.0 : 1.04
    renderer.shadowMap.enabled = quality !== 'low'
    // 投影光源固定，镜头运动、封面和墙贴更新不改变投影轮廓；等身立牌变更时刷新阴影贴图。
    renderer.shadowMap.autoUpdate = false
    renderer.shadowMap.needsUpdate = renderer.shadowMap.enabled
    renderer.shadowMap.type = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
    if (!environment || previousQuality !== quality || previousMood !== mood || previousFinish !== finish) {
      environment?.dispose()
      environment = createEnvironment(scene, renderer, quality, mood, wall, slots, finish, standee, exploreSort)
    } else {
      if (previousSlots !== slots) {
        environment.updateCatalog(slots)
        if (renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
      }
      environment.updateExploreSort(exploreSort)
      if (environment.updateStandee(standee) && renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
    }
    if (!books || previousQuality !== quality) {
      controls?.dispose()
      books?.dispose()
      books = createBooks(scene, slots, quality, invalidate, runtime.covers, pinIds)
      controls = createInteraction({
        ...events,
        canvas,
        camera,
        scene,
        targets: books.targets,
        invalidate,
        instant: quality === 'low',
      })
    } else if (slots !== previousSlots) books.reconcile(slots, pinIds)
    books.setExploreLoading(exploreLoading)
    previousQuality = quality
    previousMood = mood
    previousFinish = finish
    previousSlots = slots
    resize()
    return controls!
  }

  return {
    reconcile,
    pause: layer.pause,
    refreshWall(standee?: StandeeImage) {
      environment?.refreshWall()
      if (environment?.updateStandee(standee) && renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
      invalidate()
    },
    dispose() {
      if (disposed) return
      disposed = true
      layer.release()
      controls?.dispose()
      books?.dispose()
      environment?.dispose()
      scene.clear()
    },
  }
}
