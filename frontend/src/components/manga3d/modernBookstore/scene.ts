import * as THREE from 'three'
import { sampleShelfFrame } from '../shelfMetrics'
import { resolveQuality, type ExploreSort, type Quality, type StoreFinish } from '../shelfState'
import type { ShelfRuntime } from '../shelfRuntime'
import type { ShelfBookData, StageMood } from '../types'
import { createBooks } from './books'
import { createEnvironment } from './environment'
import { createInteraction, type StoreView } from './interaction'
import { LEFT_BAY_LABELS, type BayOptions, type BookSlot, type DisplayRegion } from './layout'
import type { StandeeImage } from './wallStickers'

type Events = {
  hover: (book: ShelfBookData | null) => void
  select: (book: ShelfBookData, view: StoreView) => void
  openSpine?: (book?: ShelfBookData) => void
  openDisplay?: (region: DisplayRegion) => void
  openWall?: () => void
  openStandee?: () => void
  changeExploreSort?: (sort: ExploreSort) => void
  onCategory?: (index: number) => void
  onToggleFeatured?: () => void
  onHint?: (text: string) => void
  onQuick?: (book: ShelfBookData, coords: { x: number; y: number }) => void
  onRegionChange?: (region: StoreView['region']) => void
  onWalkingChange?: (walking: boolean) => void
}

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
  let previousBaySig = ''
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
    bayOptions?: BayOptions,
    featuredTitle?: string,
    still = false,
    sensitivity = 1,
    previewing = false,
    walking = false,
  ) {
    const resolved = resolveQuality(quality)
    const baySig = JSON.stringify([bayOptions?.labels ?? [], bayOptions?.rules ?? [], bayOptions?.defaultBay ?? 0])
    runtime.covers.setQuality(resolved)
    // 中性电影级色调映射忠实还原漫画封面色彩，同时避免高光过曝带来的塑料感。
    renderer.toneMapping = THREE.NeutralToneMapping
    renderer.toneMappingExposure = mood === 'obsidian' ? 0.94 : mood === 'afternoon' ? 1.0 : 1.04
    renderer.shadowMap.enabled = resolved !== 'low'
    // 投影光源固定，镜头运动、封面和墙贴更新不改变投影轮廓；等身立牌或书目变更时刷新阴影贴图。
    renderer.shadowMap.autoUpdate = false
    renderer.shadowMap.needsUpdate = renderer.shadowMap.enabled
    renderer.shadowMap.type = resolved === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap

    if (!environment || previousQuality !== quality || previousMood !== mood || previousFinish !== finish) {
      environment?.dispose()
      environment = createEnvironment(
        scene,
        renderer,
        resolved,
        mood,
        wall,
        slots,
        finish,
        standee,
        exploreSort,
        bayOptions,
        featuredTitle,
      )
    } else {
      if (previousSlots !== slots || previousBaySig !== baySig) {
        environment.updateCatalog(slots, bayOptions)
        if (renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
      }
      environment.updateExploreSort(exploreSort)
      environment.updateFeaturedTitle(featuredTitle ?? '继续阅读')
      if (environment.updateStandee(standee) && renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
    }

    const standeeBounds = environment.getStandeeBounds()
    const bayLabels = bayOptions?.labels ?? LEFT_BAY_LABELS

    if (!books || previousQuality !== quality) {
      controls?.dispose()
      books?.dispose()
      books = createBooks(scene, slots, resolved, invalidate, runtime.covers, pinIds, bayOptions, still)
      controls = createInteraction({
        canvas,
        camera,
        scene,
        targets: books.targets,
        invalidate,
        still,
        sensitivity,
        previewing,
        walking,
        standeeBounds,
        bayLabels,
        hover: events.hover,
        select: events.select,
        openSpine: events.openSpine,
        openDisplay: events.openDisplay,
        openWall: events.openWall,
        openStandee: events.openStandee,
        changeExploreSort: events.changeExploreSort,
        onCategory: events.onCategory,
        onToggleFeatured: events.onToggleFeatured,
        hint: events.onHint,
        quick: events.onQuick,
        setHoverHighlight: target => environment?.setHoverHighlight(target) ?? false,
        regionChange: events.onRegionChange,
        onWalkingChange: events.onWalkingChange,
      })
    } else {
      if (slots !== previousSlots || baySig !== previousBaySig) {
        books.reconcile(slots, pinIds, bayOptions)
        if (renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
      }
      books.setStill(still)
      controls?.setStill(still)
      controls?.setSensitivity(sensitivity)
      controls?.setPreviewing(previewing)
      controls?.setWalking(walking)
      controls?.setStandeeBounds(standeeBounds)
      controls?.setBayLabels(bayLabels)
    }
    books.setExploreLoading(exploreLoading)
    previousQuality = quality
    previousMood = mood
    previousFinish = finish
    previousSlots = slots
    previousBaySig = baySig
    resize()
    return controls!
  }

  return {
    reconcile,
    pause: layer.pause,
    setWalking(active: boolean) {
      controls?.setWalking(active)
    },
    setPreviewing(active: boolean) {
      controls?.setPreviewing(active)
    },
    setStill(still: boolean) {
      books?.setStill(still)
      controls?.setStill(still)
    },
    setSensitivity(sens: number) {
      controls?.setSensitivity(sens)
    },
    updateFeaturedTitle(title: string) {
      environment?.updateFeaturedTitle(title)
      invalidate()
    },
    refreshWall(standee?: StandeeImage) {
      environment?.refreshWall()
      if (environment?.updateStandee(standee) && renderer.shadowMap.enabled) renderer.shadowMap.needsUpdate = true
      controls?.setStandeeBounds(environment?.getStandeeBounds() ?? null)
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
