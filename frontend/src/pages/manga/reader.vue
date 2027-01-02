<script setup lang="ts">
import { cropImage } from '@/components/manga/readerCrop'
import { defaults, prefKey, readPreferences } from '@/components/manga/readerPreferences'
import { useReaderTools } from '@/composables/useReaderTools'
import { useReadingLog } from '@/composables/useReadingLog'
import {
  clearProgress,
  downloadBook,
  findOffline,
  offlineKey,
  offlineSupported,
  openPages,
  queuedProgress,
  queueProgress,
  releasePages,
  removeOffline,
  setActiveOfflineKey,
  updateOfflinePosition,
  type OfflineBook,
} from '@/utils/offlineBooks'
import { useRoute, useRouter } from 'vue-router'
import { readerApi, type ReaderBook, type ReaderPosition, type ReaderSource } from '@/api/mangaReader'

const route = useRoute()
const router = useRouter()
const root = ref<HTMLElement>()
const viewport = ref<HTMLElement>()
const book = ref<ReaderBook>()
const page = ref(1)
const loading = ref(false)
const error = ref('')
const tip = ref('')
const settings = ref(false)
const endPanel = ref<HTMLDialogElement>()
const finishing = ref(false)
const active = ref(false)
const saving = ref(false)
const dirty = ref(false)
const conflict = ref<ReaderPosition>()
const saveFailed = ref(false)
const confirmLeaveUnsaved = ref(false)
const marking = ref(false)
const failed = ref(new Set<number>())
const attempts = ref<Record<number, number>>({})
const landscape = ref(new Set<number>())
const loaded = ref(new Set<number>())
const preferences = reactive({ ...defaults })
const { mode, fit, rtl, zoom, tone, cover, crop, brightness, warmth } = toRefs(preferences)
const custom = ref(false)
const {
  tools,
  showTools,
  hideTools,
  toggleTools,
  stayTools,
  stopTools,
  markScroll,
  scrolled,
  toolsListeners,
} = useReaderTools({
  bars: '.mp-reader .chrome',
  held: () =>
    loading.value ||
    !!error.value ||
    settings.value ||
    finishing.value ||
    confirmLeaveUnsaved.value ||
    !!conflict.value ||
    saveFailed.value ||
    !!endPanel.value?.open,
  // 图片放大后底部有横向滚动条，唤出底栏会挡住它。
  bottomEdge: () => !viewport.value || viewport.value.offsetHeight <= viewport.value.clientHeight,
  onFirstHide: () => notify('点击画面中央显示工具栏'),
})
let bookKey = ''
let restoring = false

function loadPreferences(target: ReaderBook) {
  // 115 和在线漫画没有本地系列 ID，以目录或漫画编号作为同组边界。
  const scope =
    cloudSource.value?.source === 'doujin'
      ? `doujin:${target.id}`
      : cloudSource.value
        ? `${cloudSource.value.source}:${cloudSource.value.cid}`
        : target.series_id
          ? `series:${target.series_id}`
          : `item:${target.id}`
  bookKey = `${prefKey}:${scope}`
  const override = readPreferences(bookKey)
  custom.value = !!override
  restoring = true
  Object.assign(preferences, override ?? readPreferences(prefKey) ?? defaults)
  restoring = false
}

function savePreferences() {
  if (restoring || !bookKey) return
  try {
    localStorage.setItem(
      custom.value ? bookKey : prefKey,
      JSON.stringify({ ...preferences, zoom: custom.value ? zoom.value : undefined }),
    )
  } catch {
    notify('无法保存偏好，设置仅在本次阅读生效')
  }
}
// 同步监听避免切卷加载偏好时把上一卷的设置写入新系列。
watch(preferences, savePreferences, { flush: 'sync' })

function toggleCustom() {
  if (!book.value) return
  if (!custom.value) {
    custom.value = true
    savePreferences()
    return
  }
  try {
    localStorage.removeItem(bookKey)
    loadPreferences(book.value)
  } catch {
    notify('无法恢复全局偏好，请检查浏览器存储权限')
  }
}
const itemId = computed(() => Number(route.query.id))
// 来源随已打开的书籍固定，切换路由或卸载时仍向原库保存进度。
const cloudSource = shallowRef<ReaderSource>()
const requestedSource = computed<ReaderSource | undefined>(() => {
  const source = route.query.source
  if (source === 'doujin') return { source }
  const cid = route.query.cid
  if ((source === '115' || source === 'suwayomi') && typeof cid === 'string' && /^\d{1,24}$/.test(cid)) {
    return { source, cid }
  }
  return undefined
})
const currentIndex = computed(() => book.value?.parts.findIndex(p => p.id === book.value?.id) ?? -1)
const previous = computed(() => book.value?.parts[currentIndex.value - 1])
const next = computed(() => book.value?.parts[currentIndex.value + 1])
const total = computed(() => book.value?.total ?? 1)
const marked = computed(() => book.value?.bookmarks.includes(page.value))
const spread = computed(
  () =>
    mode.value === 'double' &&
    page.value < total.value &&
    !(cover.value && page.value === 1) &&
    !landscape.value.has(page.value) &&
    !landscape.value.has(page.value + 1),
)
const pages = computed(() =>
  mode.value === 'scroll'
    ? Array.from({ length: total.value }, (_, i) => i + 1)
    : spread.value
      ? [page.value, page.value + 1]
      : [page.value],
)
const atEnd = computed(() => page.value + Number(spread.value) >= total.value)
// 连续滚动始终自上而下，从右向左只影响翻页布局的底栏。
const reversed = computed(() => rtl.value && mode.value !== 'scroll')
const forwardTitle = computed(() => (atEnd.value ? (finishing.value ? '正在同步进度' : '读完本卷') : '下一页'))
const forwardText = computed(() => (atEnd.value ? (finishing.value ? '同步中' : '读完') : ''))
const log = useReadingLog()
/** 已下载到本设备的副本；版本与服务端一致时直接使用本机图片。 */
const saved = shallowRef<OfflineBook>()
const localPages = shallowRef(new Map<number, string>())
/** 本卷由离线副本打开，尚未连接到服务端。 */
const offline = ref(false)
/** 当前位置已写入本机等待补传，允许切卷和离开。 */
const heldLocally = ref(false)
const download = shallowRef<{ done: number; stop: AbortController }>()
const downloadError = ref('')
/** 裁边后的页面地址；分析过的页码不再重复处理。 */
const cropped = ref(new Map<number, string>())
const analysed = new Set<number>()
const unsaved = computed(() => dirty.value && !heldLocally.value)
const storageKey = computed(() => (book.value ? offlineKey(book.value.id, cloudSource.value) : ''))

function pageSrc(n: number) {
  const target = book.value
  if (!target) return ''
  return (
    cropped.value.get(n) ??
    localPages.value.get(n) ??
    readerApi.page(target, n, cloudSource.value) + '&r=' + (attempts.value[n] || 0)
  )
}
function clearCropped() {
  releasePages(cropped.value)
  analysed.clear()
}
/** 先显示原图再替换为裁边结果；预加载的页面通常在翻到之前已处理完。 */
async function trim(img: HTMLImageElement, n: number) {
  const target = book.value
  if (!crop.value || mode.value === 'scroll' || analysed.has(n)) return
  analysed.add(n)
  const url = await cropImage(img)
  if (!url) return
  if (target === book.value && crop.value) cropped.value.set(n, url)
  else URL.revokeObjectURL(url)
}
watch([crop, mode], () => {
  if (!crop.value || mode.value === 'scroll') {
    clearCropped()
    return
  }
  for (const img of viewport.value?.querySelectorAll('img') ?? []) {
    const n = Number(img.closest<HTMLElement>('[data-page]')?.dataset.page)
    if (n && img.complete) void trim(img, n)
  }
  preload()
})
function closeLocal() {
  releasePages(localPages.value)
  localPages.value = new Map()
  saved.value = undefined
  setActiveOfflineKey('')
}

/** 下载期间可继续阅读，切卷或离开会取消。 */
async function startDownload() {
  const target = book.value
  if (!target || download.value || saved.value) return
  const stop = new AbortController()
  download.value = { done: 0, stop }
  downloadError.value = ''
  const source = cloudSource.value
  try {
    const entry = await downloadBook(
      target,
      source,
      n => readerApi.page(target, n, source),
      done => {
        if (download.value?.stop === stop) download.value = { done, stop }
      },
      stop.signal,
    )
    if (target === book.value) {
      saved.value = entry
      notify('本卷已下载到此设备')
    }
  } catch (e) {
    if (!stop.signal.aborted && target === book.value)
      downloadError.value = e instanceof Error ? e.message : '下载失败，请重试'
  } finally {
    if (download.value?.stop === stop) download.value = undefined
  }
}
async function deleteDownload() {
  if (!saved.value || offline.value) return
  await removeOffline(saved.value.key).catch(() => notify('删除失败，请重试'))
  closeLocal()
  setActiveOfflineKey(storageKey.value)
}
let generation = 0
let pending: Promise<void> | undefined
let timer: ReturnType<typeof setTimeout> | undefined
let noticeTimer: ReturnType<typeof setTimeout> | undefined
let frame = 0
function notify(message: string) {
  tip.value = message
  clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => {
    tip.value = ''
  }, 2800)
}

// 同卷写入串行化；快速翻页只保留最近位置，版本冲突由读者决定。
function persist(): Promise<void> {
  if (pending) return pending
  const target = book.value
  if (!target || !dirty.value || conflict.value) return Promise.resolve()
  saving.value = true
  saveFailed.value = false
  pending = (async () => {
    try {
      while (dirty.value && target === book.value) {
        dirty.value = false
        const res = await readerApi.save(
          target.id,
          {
            revision: target.revision,
            page: page.value,
            finished: target.finished,
          },
          cloudSource.value,
        )
        if (target !== book.value) return
        if (!res.saved) {
          conflict.value = res
          dirty.value = true
          return
        }
        target.revision = res.revision
        offline.value = false
        const position = { page: page.value, revision: res.revision, finished: target.finished }
        if (heldLocally.value) {
          heldLocally.value = false
          void clearProgress(storageKey.value).catch(() => undefined)
        }
        if (saved.value) void updateOfflinePosition(saved.value.key, position).catch(() => undefined)
      }
    } catch {
      dirty.value = true
      saveFailed.value = !(await holdLocally(target))
    } finally {
      pending = undefined
      saving.value = false
    }
  })()
  return pending
}
/** 已下载的卷在断网时把位置留在本机，恢复连接后补传。 */
async function holdLocally(target: ReaderBook) {
  if (!saved.value || target !== book.value) return false
  try {
    await queueProgress({
      key: saved.value.key,
      id: target.id,
      cloud: cloudSource.value,
      page: page.value,
      finished: target.finished,
      revision: target.revision,
      at: Date.now(),
    })
    heldLocally.value = true
    return true
  } catch {
    return false
  }
}
function scheduleSave() {
  dirty.value = true
  clearTimeout(timer)
  timer = setTimeout(() => void persist(), 150)
}
function resolveConflict(useRemote: boolean) {
  const remote = conflict.value
  if (!remote || !book.value) return
  book.value.revision = remote.revision
  conflict.value = undefined
  if (useRemote) {
    dirty.value = false
    page.value = Math.min(remote.page, total.value)
    book.value.finished = remote.finished
    void align()
  } else void persist()
}
/** 服务端不可达时改用离线副本，并接上尚未补传的位置；文件已更新的旧副本只在断网时使用。 */
async function fetchBook(id: number) {
  const key = offlineKey(id, cloudSource.value)
  try {
    const data = await readerApi.book(id, cloudSource.value)
    const local = await findOffline(key)
    const held = await queuedProgress(key).catch(() => undefined)
    return {
      data,
      local: local?.book.version === data.version ? local : undefined,
      // 服务端进度已变化时不直接覆盖，留给后台补传按读得更远的一端处理。
      held: held?.revision === data.revision ? held : undefined,
      disconnected: false,
    }
  } catch (cause) {
    // 服务端明确拒绝（例如卷册已移除）时不能用副本掩盖；网关错误与断网同样处理。
    const status = (cause as { status?: number }).status ?? 0
    const local = status >= 400 && status < 500 ? undefined : await findOffline(key)
    if (!local) throw cause
    const held = await queuedProgress(key).catch(() => undefined)
    return { data: { ...local.book, revision: held?.revision ?? local.book.revision }, local, held, disconnected: true }
  }
}
async function open() {
  const id = itemId.value
  const seq = ++generation
  loading.value = true
  error.value = ''
  settings.value = false
  endPanel.value?.close()
  showTools()
  clearTimeout(timer)
  await persist()
  if (seq !== generation) return
  log.end()
  download.value?.stop.abort()
  downloadError.value = ''
  clearCropped()
  closeLocal()
  book.value = undefined
  dirty.value = saveFailed.value = heldLocally.value = offline.value = false
  conflict.value = undefined
  failed.value.clear()
  landscape.value.clear()
  loaded.value.clear()
  attempts.value = {}
  try {
    if (!Number.isSafeInteger(id) || id <= 0) throw new Error('请从漫画详情页选择有效的卷或话')
    cloudSource.value = requestedSource.value
    const { data, local, held, disconnected } = await fetchBook(id)
    if (seq !== generation) return
    const images = local ? await openPages(local.key).catch(() => undefined) : undefined
    if (seq !== generation) {
      if (images) releasePages(images)
      return
    }
    if (disconnected && !images?.size) throw new Error('离线页面读取失败，请联网后重新下载')
    loadPreferences(data)
    book.value = data
    saved.value = images ? local : undefined
    localPages.value = images ?? new Map()
    offline.value = disconnected
    setActiveOfflineKey(offlineKey(id, cloudSource.value))
    log.begin({
      source: cloudSource.value?.source ?? 'local',
      item: id,
      series: data.series || '',
      title: data.title,
    })
    if (route.query.restart === '1') {
      page.value = 1
      data.finished = false
      scheduleSave()
      // 消费一次性重读标记，刷新页面时从新进度继续。
      await router.replace({ path: route.path, query: { ...route.query, restart: undefined } })
    } else {
      page.value = Math.min(held?.page ?? data.page, data.total)
      if (held) {
        data.finished = held.finished
        heldLocally.value = true
      }
      if (held || !data.revision) scheduleSave()
    }
    // 起始页码与上一卷相同时不会触发监听，首屏需要主动记录。
    log.see(...(mode.value === 'scroll' ? [page.value] : pages.value))
  } catch (e) {
    if (seq === generation) error.value = e instanceof Error ? e.message : '读取漫画失败'
  } finally {
    if (seq === generation) {
      loading.value = false
      await align()
    }
  }
}
async function sync() {
  const target = book.value
  if (!active.value || document.hidden || !target || saving.value || conflict.value) return
  if (dirty.value) return persist()
  try {
    const remote = await readerApi.book(target.id, cloudSource.value)
    if (target !== book.value || dirty.value || saving.value || remote.revision < target.revision) return
    target.bookmarks = remote.bookmarks
    offline.value = false
    if (remote.revision > target.revision) {
      endPanel.value?.close()
      book.value = remote
      page.value = remote.page
      await align()
      notify('已同步其他设备的进度')
    }
  } catch {
    notify('同步失败，保留本机位置')
  }
}
async function toggleMark() {
  const target = book.value
  if (!target || marking.value) return
  marking.value = true
  try {
    const res = await readerApi.mark(target.id, page.value, !marked.value, cloudSource.value)
    target.bookmarks = res.bookmarks
  } catch {
    notify('书签保存失败，请重试')
  } finally {
    marking.value = false
  }
}
async function finishVolume() {
  const target = book.value
  if (!target || finishing.value || conflict.value || !atEnd.value) return
  finishing.value = true
  try {
    if (!target.finished) {
      target.finished = true
      dirty.value = true
      log.finish()
    }
    await persist()
    // 只有读完状态写入成功才展示下一卷，避免盖住冲突和重试提示。
    if (target !== book.value || !target.finished || unsaved.value || conflict.value || !active.value || loading.value)
      return
    settings.value = false
    showTools()
    endPanel.value?.showModal()
  } finally {
    finishing.value = false
  }
}

function showContents() {
  endPanel.value?.close()
  settings.value = true
  nextTick(() => root.value?.querySelector<HTMLSelectElement>('aside select')?.focus())
}

async function changePart(id?: number) {
  if (!book.value || loading.value || !id || finishing.value) return
  endPanel.value?.close()
  await persist()
  if (unsaved.value || conflict.value) return
  const query: Record<string, string> = { id: String(id) }
  if (cloudSource.value?.source) query.source = cloudSource.value.source
  if (cloudSource.value?.cid) query.cid = cloudSource.value.cid
  await router.replace({ path: '/manga/reader', query })
}
async function leave(toShelf = false, force = false) {
  endPanel.value?.close()
  await persist()
  if (conflict.value) return
  if (saveFailed.value && !force) {
    confirmLeaveUnsaved.value = true
    return
  }
  confirmLeaveUnsaved.value = false
  if (!toShelf && router.options.history.state.back) router.back()
  else if (cloudSource.value?.source === 'doujin') await router.replace('/manga/doujin')
  else if (cloudSource.value?.source === '115') {
    await router.replace({
      path: '/manga/115',
      query: cloudSource.value.cid ? { cid: cloudSource.value.cid } : undefined,
    })
  } else if (cloudSource.value?.source === 'suwayomi') {
    await router.replace({ path: '/manga/suwayomi/detail', query: { id: cloudSource.value.cid } })
  } else if (!toShelf && book.value?.series_id)
    await router.replace({ path: '/manga/detail', query: { id: book.value.series_id } })
  else await router.replace('/manga')
}
function jump(n: number) {
  if (!book.value || !Number.isFinite(n)) return
  endPanel.value?.close()
  page.value = Math.max(1, Math.min(total.value, Math.round(n)))
  book.value.finished = false
  settings.value = false
  scheduleSave()
  void align()
}
function turn(direction: number) {
  if (!book.value || finishing.value || endPanel.value?.open) return
  if (direction > 0 && atEnd.value) {
    void finishVolume()
    return
  }
  if (direction < 0 && page.value === 1) {
    if (previous.value) void changePart(previous.value.id)
    return
  }
  const alone = (n: number) => n < 1 || landscape.value.has(n) || (cover.value && n === 1)
  const backPair = mode.value === 'double' && !alone(page.value - 1) && !alone(page.value - 2)
  jump(page.value + (direction > 0 ? (spread.value ? 2 : 1) : backPair ? -2 : -1))
}
/** 个别卷夹有插页时左右页会错位，移动一页即可重新对齐。 */
function shiftSpread() {
  jump(page.value < total.value ? page.value + 1 : page.value - 1)
}
// 手势和键盘翻页后立刻让出画面；卷末和切卷时页码不变，工具栏保持原状。
function browse(move: () => void) {
  const from = page.value
  move()
  if (page.value !== from) hideTools()
}
async function align() {
  await nextTick()
  const view = viewport.value
  if (!view) return
  const node = view.querySelector<HTMLElement>(`[data-page="${page.value}"]`)
  view.scrollTop = mode.value === 'scroll' && node ? node.offsetTop : 0
  markScroll(view.scrollTop)
  view.scrollLeft = Math.max(0, (view.scrollWidth - view.clientWidth) / 2)
  preload()
}
watch([mode, fit, zoom], align)
function preload() {
  const target = book.value
  if (!target || mode.value === 'scroll') return
  for (const n of [page.value - 1, page.value + 1, page.value + 2]) {
    if (n < 1 || n > target.total || loaded.value.has(n)) continue
    const img = new Image()
    img.onload = () => {
      if (target !== book.value || cropped.value.has(n)) return
      if (img.naturalWidth > img.naturalHeight) landscape.value.add(n)
      void trim(img, n)
    }
    img.src = pageSrc(n)
  }
}
function retryPage(n: number) {
  failed.value.delete(n)
  attempts.value[n] = (attempts.value[n] || 0) + 1
}
function onImage(event: Event, n: number) {
  const img = event.target as HTMLImageElement
  // 裁边后的宽高比不代表原页是否为跨页。
  if (!cropped.value.has(n)) {
    if (img.naturalWidth > img.naturalHeight) landscape.value.add(n)
    void trim(img, n)
  }
  if (mode.value === 'scroll' && n < page.value && viewport.value) {
    const before = img.offsetHeight
    img.classList.remove('pending')
    viewport.value.scrollTop += img.offsetHeight - before
    markScroll(viewport.value.scrollTop)
  }
  loaded.value.add(n)
}
function onScroll() {
  if (mode.value !== 'scroll' || frame) return
  frame = requestAnimationFrame(() => {
    frame = 0
    const view = viewport.value
    if (!view || !book.value || mode.value !== 'scroll') return
    scrolled(view.scrollTop)
    const atBottom = view.scrollTop + view.clientHeight >= view.scrollHeight - 2
    // 读到卷末时露出底栏，直接可以点「读完」。
    if (atBottom && !tools.value) showTools()
    const rect = view.getBoundingClientRect()
    const element = document
      .elementsFromPoint(rect.left + rect.width / 2, rect.top + rect.height * 0.42)
      .find(el => el instanceof HTMLElement && el.dataset.page) as HTMLElement | undefined
    const n = atBottom ? total.value : Number(element?.dataset.page)
    if (n && page.value !== n) {
      page.value = n
      book.value.finished = false
      scheduleSave()
    }
  })
}
let startX = 0
let startY = 0
let ignoreClick = false
function touchStart(e: TouchEvent) {
  startX = e.touches[0].clientX
  startY = e.touches[0].clientY
  ignoreClick = e.touches.length !== 1
}
function touchEnd(e: TouchEvent) {
  if (
    mode.value === 'scroll' ||
    ignoreClick ||
    zoom.value > 100 ||
    fit.value === 'original' ||
    window.visualViewport?.scale !== 1
  )
    return
  const dx = e.changedTouches[0].clientX - startX
  const dy = e.changedTouches[0].clientY - startY
  if (Math.abs(dx) > Math.max(48, Math.abs(dy) * 1.4)) {
    ignoreClick = true
    browse(() => turn((dx < 0 ? 1 : -1) * (rtl.value ? -1 : 1)))
  }
}
function clickPage(e: MouseEvent) {
  if (ignoreClick) {
    ignoreClick = false
    return
  }
  const ratio = e.clientX / window.innerWidth
  if (mode.value === 'scroll' || (ratio > 0.3 && ratio < 0.7)) toggleTools()
  else browse(() => turn((ratio < 0.3 ? -1 : 1) * (rtl.value ? -1 : 1)))
}
let lastWheel = 0
function wheel(e: WheelEvent) {
  if (
    e.ctrlKey ||
    mode.value === 'scroll' ||
    !viewport.value ||
    viewport.value.scrollHeight > viewport.value.clientHeight + 2
  )
    return
  if (Math.abs(e.deltaY) < 15 || performance.now() - lastWheel < 360) return
  lastWheel = performance.now()
  browse(() => turn(Math.sign(e.deltaY)))
}
async function fullscreen() {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await root.value?.requestFullscreen()
  } catch {
    notify('当前浏览器暂不支持全屏')
  }
}
function keydown(e: KeyboardEvent) {
  if (endPanel.value?.open) {
    if (e.key === 'Escape') {
      e.preventDefault()
      endPanel.value.close()
    }
    if (e.repeat) e.preventDefault()
    return
  }
  if (
    !active.value ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    e.target instanceof HTMLInputElement ||
    e.target instanceof HTMLSelectElement
  )
    return
  if (e.key === 'Escape') {
    settings.value = false
    showTools()
    return
  }
  if (settings.value || !book.value || (e.target instanceof HTMLButtonElement && e.key === ' ')) return
  switch (e.key) {
    case 'ArrowLeft':
      browse(() => turn(rtl.value ? 1 : -1))
      break
    case 'ArrowRight':
      browse(() => turn(rtl.value ? -1 : 1))
      break
    case 'PageUp':
      browse(() => turn(-1))
      break
    case 'PageDown':
    case ' ':
      browse(() => turn(1))
      break
    case 'Home':
      browse(() => jump(1))
      break
    case 'End':
      browse(() => jump(total.value))
      break
    case 'f':
      void fullscreen()
      break
    case 'b':
      void toggleMark()
      break
    default:
      return
  }
  e.preventDefault()
}
function visibility() {
  if (document.hidden) {
    log.pause()
    void persist()
  } else {
    log.resume()
    void sync()
  }
}
watch(pages, shown => {
  if (!book.value) return
  // 连续滚动渲染全部页面，只统计当前读到的一页。
  if (mode.value === 'scroll') log.see(page.value)
  else log.see(...shown)
})
watch(page, n => {
  if (mode.value === 'scroll' && book.value) log.see(n)
})
function start() {
  if (active.value) return
  active.value = true
  document.addEventListener('visibilitychange', visibility)
  window.addEventListener('keydown', keydown)
  window.addEventListener('online', sync)
  void open()
}
function stop() {
  active.value = false
  generation++
  clearTimeout(timer)
  clearTimeout(noticeTimer)
  tip.value = ''
  stopTools()
  cancelAnimationFrame(frame)
  frame = 0
  document.removeEventListener('visibilitychange', visibility)
  window.removeEventListener('keydown', keydown)
  window.removeEventListener('online', sync)
  log.end()
  download.value?.stop.abort()
  // 副本和裁边图在重新打开时会再次读取，离开后立即释放内存。
  void persist().finally(() => {
    if (active.value) return
    clearCropped()
    closeLocal()
  })
}
watch([itemId, () => route.query.source, () => route.query.cid], () => {
  if (active.value && route.path === '/manga/reader') void open()
})
onMounted(start)
onActivated(start)
onDeactivated(stop)
onBeforeUnmount(stop)
</script>

<template>
  <Teleport to="body">
    <section v-if="active" ref="root" class="mp-reader" :class="tone" aria-label="漫画阅读器" v-on="toolsListeners">
      <header class="chrome top" :class="{ tucked: !(tools || settings || !book) }">
        <button title="返回" @click="leave()"><VIcon icon="mdi-arrow-left" /></button>
        <div class="heading">
          <strong>{{ book?.series || '漫画阅读' }}</strong
          ><small>{{ book?.title }}</small>
        </div>
        <button v-if="book" :disabled="marking" :title="marked ? '移除书签' : '添加书签'" @click="toggleMark">
          <VIcon :icon="marked ? 'mdi-bookmark' : 'mdi-bookmark-outline'" />
        </button>
        <button title="全屏 (F)" @click="fullscreen"><VIcon icon="mdi-fullscreen" /></button>
        <button v-if="book" title="目录与设置" @click="settings = !settings"><VIcon icon="mdi-tune-variant" /></button>
      </header>
      <div v-if="loading" class="center" role="status">正在读取漫画…</div>
      <div v-else-if="error" class="center" role="alert">{{ error }}<button @click="open">重新读取</button></div>
      <template v-else-if="book">
        <div
          ref="viewport"
          class="viewport"
          :class="[mode, fit, { rtl }]"
          :style="{ '--scale': zoom / 100 }"
          @touchstart.passive="touchStart"
          @touchend.passive="touchEnd"
          @wheel.passive="wheel"
          @click="clickPage"
          @scroll.passive="onScroll"
        >
          <div class="sheets" :class="{ spread }">
            <div v-for="n in pages" :key="`${book.id}:${n}`" class="sheet" :data-page="n">
              <div v-if="failed.has(n)" class="bad">
                第 {{ n }} 页加载失败<button @click.stop="retryPage(n)">重试</button>
              </div>
              <img
                v-else
                :key="attempts[n]"
                :src="pageSrc(n)"
                :loading="mode === 'scroll' && Math.abs(n - page) > 2 ? 'lazy' : 'eager'"
                :alt="`第 ${n} 页`"
                :class="{ pending: !loaded.has(n) }"
                draggable="false"
                @load="onImage($event, n)"
                @error="failed.add(n)"
              />
            </div>
          </div>
        </div>
        <div v-if="brightness < 100" class="veil" :style="{ opacity: (100 - brightness) / 100 }" />
        <div v-if="warmth" class="veil warm" :style="{ opacity: warmth / 100 }" />
        <footer class="chrome bottom" :class="{ tucked: !(tools || confirmLeaveUnsaved) }">
          <div v-if="confirmLeaveUnsaved" class="unsaved-bar" role="alert">
            <span>阅读进度尚未同步，仍然离开？</span>
            <button type="button" @click="leave(false, true)">仍然离开</button>
            <button type="button" @click="confirmLeaveUnsaved = false">留在当前页</button>
          </div>
          <button
            :disabled="reversed && finishing"
            :title="reversed ? forwardTitle : '上一页'"
            :aria-label="reversed ? forwardTitle : '上一页'"
            @click="turn(reversed ? 1 : -1)"
          >
            <VIcon icon="mdi-chevron-left" />{{ reversed ? forwardText : '' }}
          </button>
          <!-- Firefox 的方向键只认 dir 属性，不认 CSS direction。 -->
          <input
            type="range"
            min="1"
            :max="total"
            :value="page"
            :dir="reversed ? 'rtl' : undefined"
            :style="{ '--read': `${total > 1 ? ((page - 1) / (total - 1)) * 100 : 100}%` }"
            aria-label="阅读进度"
            @input="jump(Number(($event.target as HTMLInputElement).value))"
          />
          <span>{{ page }}{{ spread ? `–${page + 1}` : '' }} / {{ total }}</span>
          <button
            :disabled="!reversed && finishing"
            :title="reversed ? '上一页' : forwardTitle"
            :aria-label="reversed ? '上一页' : forwardTitle"
            @click="turn(reversed ? -1 : 1)"
          >
            {{ reversed ? '' : forwardText }}<VIcon icon="mdi-chevron-right" />
          </button>
        </footer>
        <dialog ref="endPanel" class="volume-end" aria-labelledby="volume-end-title" @close="stayTools">
          <h2 id="volume-end-title">本卷读完！</h2>
          <p>{{ book.title }} · 共 {{ total }} 页</p>
          <button v-if="next" class="end-primary" @click="changePart(next.id)">继续阅读 · {{ next.title }}</button>
          <template v-else>
            <p>已读至当前目录最后一卷</p>
            <button class="end-primary" @click="jump(1)">重新阅读本卷</button>
          </template>
          <div class="end-actions">
            <button @click="showContents">查看目录</button>
            <button @click="leave(true)">
              {{
                cloudSource?.source === '115'
                  ? '返回云书架'
                  : cloudSource?.source === 'doujin'
                    ? '返回同人志'
                    : cloudSource?.source === 'suwayomi'
                      ? '返回漫画详情'
                      : '返回书架'
              }}
            </button>
            <button @click="endPanel?.close()">返回末页</button>
          </div>
        </dialog>
        <aside v-if="settings">
          <div class="line">
            <strong>阅读设置</strong
            ><button title="关闭设置" @click="settings = false"><VIcon icon="mdi-close" /></button>
          </div>
          <label
            >卷 / 话<select :value="book.id" @change="changePart(Number(($event.target as HTMLSelectElement).value))">
              <option v-for="part in book.parts" :key="part.id" :value="part.id">{{ part.title }}</option>
            </select></label
          >
          <div class="line">
            <button :disabled="!previous" @click="changePart(previous?.id)">上一卷</button
            ><button :disabled="!next" @click="changePart(next?.id)">下一卷</button>
          </div>
          <div class="pref-scope">
            <label
              >{{ cloudSource?.source === '115' ? '为此云目录单独保存设置' : '为这部漫画单独保存设置'
              }}<input type="checkbox" :checked="custom" @change="toggleCustom"
            /></label>
            <small>{{ custom ? '关闭后恢复全局设置。' : '正在使用全局设置，缩放仅本次有效。' }}</small>
          </div>
          <label
            >布局<select v-model="mode">
              <option value="single">单页</option>
              <option value="double">双页 · 横图独显</option>
              <option value="scroll">连续滚动 / 条漫</option>
            </select></label
          >
          <label v-if="mode !== 'scroll'"
            >图片<select v-model="fit">
              <option value="screen">适应屏幕</option>
              <option value="width">适应宽度</option>
              <option value="original">原始尺寸</option>
            </select></label
          >
          <label
            >背景<select v-model="tone">
              <option value="night">墨黑</option>
              <option value="gray">灰色</option>
              <option value="paper">纸白</option>
            </select></label
          >
          <label>缩放 {{ zoom }}%<input v-model.number="zoom" type="range" min="50" max="250" step="10" /></label>
          <label v-if="mode !== 'scroll'">从右向左阅读<input v-model="rtl" type="checkbox" /></label>
          <template v-if="mode === 'double'">
            <label>封面单独成页<input v-model="cover" type="checkbox" /></label>
            <div class="line"><span>左右页错位</span><button @click="shiftSpread">错开一页</button></div>
          </template>
          <label v-if="mode !== 'scroll'">自动裁去白边<input v-model="crop" type="checkbox" /></label>
          <label>亮度 {{ brightness }}%<input v-model.number="brightness" type="range" min="20" max="100" step="5" /></label>
          <label>护眼暖色 {{ warmth }}%<input v-model.number="warmth" type="range" min="0" max="60" step="5" /></label>
          <label
            >跳至页码<input
              type="number"
              :value="page"
              min="1"
              :max="total"
              @change="jump(Number(($event.target as HTMLInputElement).value))"
          /></label>
          <div v-if="offlineSupported()" class="offline-box">
            <div class="line">
              <span>{{ saved ? '已下载到此设备' : download ? `正在下载 ${download.done} / ${total}` : '离线阅读' }}</span>
              <button v-if="download" @click="download.stop.abort()">取消</button>
              <button v-else-if="!saved" @click="startDownload">下载本卷</button>
              <button v-else-if="!offline" @click="deleteDownload">删除下载</button>
            </div>
            <small v-if="downloadError" role="alert">{{ downloadError }}</small>
            <small v-else>下载后断网也能阅读，进度在恢复连接后同步。</small>
          </div>
          <strong>本卷书签 · {{ book.bookmarks.length }}</strong>
          <div>
            <button v-for="n in book.bookmarks" :key="n" @click="jump(n)">第 {{ n }} 页</button>
          </div>
          <small>点击中央显示或隐藏工具栏 · 左右滑动翻页 · B 书签 · F 全屏</small>
          <small>{{
            heldLocally
              ? '离线进度已保存在此设备'
              : saving || dirty
                ? '正在同步进度…'
                : book.finished
                  ? '已读完'
                  : '阅读进度已同步'
          }}</small>
        </aside>
      </template>
      <div v-if="conflict" class="notice" role="alert">
        另一设备已读至第 {{ conflict.page }} 页<button @click="resolveConflict(true)">使用该进度</button
        ><button @click="resolveConflict(false)">保留本页</button>
      </div>
      <div v-else-if="saveFailed" class="notice" role="alert">进度尚未同步<button @click="persist">重试</button></div>
      <div v-else-if="tip" class="notice" role="status">{{ tip }}</div>
    </section>
  </Teleport>
</template>

<style scoped>
.mp-reader {
  position: fixed;
  inset: 0;
  z-index: 3000;
  background: #000000;
  color: #f5f5f5;
  font-size: var(--mp-text-body);
  --accent: #ffffff;
  font-variant-numeric: tabular-nums;
}
.gray {
  background: #404040;
}
.paper {
  background: #ffffff;
}
.viewport {
  position: absolute;
  inset: 0;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
}
.sheets {
  display: flex;
  margin: auto;
  width: calc(100% * var(--scale));
  min-height: 100%;
  align-items: center;
}
.rtl .sheets {
  flex-direction: row-reverse;
}
.sheet {
  flex: 1;
  min-width: 0;
  display: flex;
  justify-content: center;
}
.sheet img {
  display: block;
  width: 100%;
  user-select: none;
}
.screen:not(.scroll) img {
  height: calc(100dvh * var(--scale));
  object-fit: contain;
}
.screen .spread .sheet:first-child img,
.rtl.screen .spread .sheet:last-child img {
  object-position: right;
}
.screen .spread .sheet:last-child img,
.rtl.screen .spread .sheet:first-child img {
  object-position: left;
}
.original:not(.scroll) .sheets {
  width: max-content;
}
.original:not(.scroll) img {
  width: auto;
  max-width: none;
  zoom: var(--scale);
}
.scroll {
  overflow-anchor: none;
}
.scroll .sheets {
  display: block;
  width: calc(min(100%, 1000px) * var(--scale));
}
.scroll .pending {
  aspect-ratio: 2/3;
}
.chrome,
aside,
.notice,
.bad,
.center {
  background: #111;
  color: #f5f5f5;
}
.chrome {
  position: absolute;
  inset-inline: 0;
  z-index: 2;
  padding: 6px max(12px, env(safe-area-inset-left));
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  background-image: radial-gradient(circle, #ffffff1a 1px, transparent 1.1px);
  background-size: 7px 7px;
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}
/* 只做透明处理而不移出布局，键盘焦点进入时仍能重新唤出。 */
.tucked {
  opacity: 0;
  pointer-events: none;
}
.top.tucked {
  transform: translateY(-12px);
}
.bottom.tucked {
  transform: translateY(12px);
}
.unsaved-bar {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
  inline-size: 100%;
  padding: 6px 10px;
  border: 1px solid #f5f5f5;
  background: #222;
  font-size: var(--mp-text-body);
}
.top {
  top: 0;
  padding-top: calc(6px + env(safe-area-inset-top));
  border-bottom: 1.5px solid #f5f5f5;
}
.bottom {
  bottom: 0;
  padding-bottom: calc(6px + env(safe-area-inset-bottom));
  border-top: 1.5px solid #f5f5f5;
}
.bottom input[type='range'] {
  appearance: none;
  height: 42px;
  background:
    repeating-linear-gradient(-45deg, #fff 0 4px, #888 4px 6px) left center / var(--read) 6px no-repeat,
    linear-gradient(#555, #555) center / 100% 6px no-repeat;
  cursor: pointer;
  border-radius: 0;
}
.bottom input[type='range'][dir='rtl'] {
  background-position:
    right center,
    center;
}
.bottom input::-webkit-slider-thumb {
  appearance: none;
  width: 16px;
  height: 22px;
  background: white;
  border: 2px solid #111;
  outline: 1px solid white;
}
.bottom input::-moz-range-thumb {
  width: 12px;
  height: 18px;
  background: white;
  border: 2px solid #111;
  outline: 1px solid white;
  border-radius: 0;
}
.bottom span {
  font-weight: 800;
  white-space: nowrap;
}
.bottom input,
.heading {
  flex: 1;
  min-width: 0;
}
.heading > * {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* 遮罩只覆盖画面，工具栏和设置面板保持原亮度。 */
.veil {
  position: absolute;
  inset: 0;
  z-index: 1;
  background: #000;
  pointer-events: none;
}
.veil.warm {
  background: #ff9838;
  mix-blend-mode: multiply;
}
.offline-box {
  display: grid;
  gap: 6px;
  padding: 10px;
  border: 1px solid #777;
}
.pref-scope {
  padding: 0 10px 10px;
  border: 1px solid #777;
}
.pref-scope label {
  min-height: 44px;
  cursor: pointer;
}
.pref-scope input {
  width: 20px;
  height: 20px;
}
.volume-end {
  width: min(25rem, calc(100% - 36px));
  max-height: calc(100dvh - 48px);
  overflow: auto;
  margin: auto;
  padding: 0 16px 16px;
  background: #fff;
  color: #111;
  border: 3px solid #111;
  box-shadow: 4px 4px #fff;
  text-align: center;
  overflow-wrap: anywhere;
}
.volume-end::backdrop {
  background: #000a;
}
.volume-end h2 {
  margin: 0 -16px 16px;
  padding: 12px;
  border-bottom: 2px solid;
  background: radial-gradient(#1112 1px, transparent 1.2px) 0 0 / 5px 5px;
  color: #111;
  font-weight: 900;
}
.volume-end p {
  margin-bottom: 12px;
}
.end-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.volume-end button {
  flex: 1 0 auto;
  min-height: 44px;
  border: 1px solid #111;
  font-weight: 700;
}
.volume-end .end-primary {
  width: 100%;
  margin-bottom: 10px;
  background: #111;
  color: #fff;
}
.volume-end button:is(:hover, :focus-visible) {
  outline: 2px solid #111;
  outline-offset: 1px;
}
small {
  color: #ccc;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: inherit;
  border-radius: 2px;
  min-width: 42px;
  min-height: 42px;
  padding: 6px;
}
button:enabled:hover,
button:focus-visible {
  background: #fff;
  color: #111;
}
button:disabled {
  opacity: 0.4;
}
input {
  accent-color: var(--accent);
}
aside {
  display: grid;
  gap: 16px;
  position: absolute;
  inset: 0 0 0 auto;
  width: min(360px, 100%);
  z-index: 3;
  align-content: start;
  overflow: auto;
  padding: calc(20px + env(safe-area-inset-top)) 20px 32px;
  border-inline-start: 2px solid #fff;
  box-shadow: -4px 0 #111;
}
aside .line:first-child {
  border-bottom: 2px solid #fff;
  font-size: var(--mp-text-heading);
}
aside button:not([title]) {
  border: 1px solid currentColor;
  margin: 2px;
}
.line,
label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
select,
input[type='number'] {
  max-width: 70%;
  color: white;
  background: #222;
  border: 1px solid #bbb;
  padding: 9px;
  border-radius: 2px;
}
.notice,
.center {
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  bottom: 15%;
  z-index: 5;
  padding: 10px 18px;
  border: 2px solid #111111;
  border-radius: 24px;
  background: #ffffff;
  color: #111111;
  font-weight: 700;
  box-shadow: 3px 3px 0 #111111;
  text-align: center;
  width: max-content;
  max-width: 94%;
}
.center {
  bottom: 48%;
}
.bad {
  padding: 24px;
  margin: 40px auto;
  border: 2px solid #f5f5f5;
}
.notice::after {
  content: '';
  position: absolute;
  top: 100%;
  left: 32%;
  width: 12px;
  height: 12px;
  transform: translateY(-50%) rotate(45deg);
  background: white;
  box-shadow: 3px 3px #111;
}
.notice button,
.center button {
  color: #111111;
  text-decoration: underline;
  font-weight: 800;
}
:is(.notice, .center) button:is(:hover, :focus-visible) {
  color: white;
  background: #111;
}
@media (prefers-reduced-motion: reduce) {
  .chrome {
    transition: none;
  }
}
@media (forced-colors: active) {
  .bottom input[type='range'] {
    appearance: auto;
  }
}
@media (max-width: 480px) {
  .chrome {
    gap: 2px;
    padding-inline: 4px;
  }
}
</style>
