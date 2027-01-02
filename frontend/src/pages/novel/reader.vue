<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { getApiErrorMessage } from '@/api'
import {
  novelApi,
  novelDetailRoute,
  novelReaderRoute,
  type NovelBookmark,
  type NovelPosition,
  type NovelReaderBook,
  type NovelSearchHit,
} from '@/api/novel'
import NovelPanel from '@/components/novel/NovelPanel.vue'
import {
  fonts,
  themes,
  useNovelPreferences,
  type NovelPanelTab,
  type NovelPreferences,
} from '@/components/novel/novelPreferences'
import { useReaderTools } from '@/composables/useReaderTools'
import { useReadingLog } from '@/composables/useReadingLog'

/** 打开章节后要停留的位置，缺省为章首。 */
interface Target {
  block?: number
  anchor?: string
  /** 章节内的相对位置，零到一。 */
  fraction?: number
  hit?: { query: string; ordinal: number }
}

/** 带文字的最小块；进度以块序号保存，字号和窗口变化后仍能回到原处。 */
const BLOCK = 'p,h1,h2,h3,h4,h5,h6,li,dt,dd,pre,tr,figcaption,blockquote,aside,div'
const MIN_GAP = 40
const TWO_COLUMNS = 1000

const route = useRoute()
const router = useRouter()
const preferences = useNovelPreferences()
const log = useReadingLog()
const root = ref<HTMLElement>()
const viewport = ref<HTMLElement>()
const content = ref<HTMLElement>()
const endPanel = ref<HTMLDialogElement>()

const book = shallowRef<NovelReaderBook>()
const bookmarks = ref<NovelBookmark[]>([])
const loading = ref(true)
const error = ref('')
const chapter = ref(1)
const html = ref('')
const turning = ref(false)
/** 加载失败的章节和目标，重试时沿用。 */
const failed = shallowRef<{ chapter: number; target: Target; message: string }>()

const page = ref(0)
const pages = ref(1)
const pageWidth = ref(0)
const smooth = ref(false)
const block = ref(0)
const lastBlock = ref(0)
const percent = ref(0)
const finished = ref(false)

const panel = ref(false)
const tab = ref<NovelPanelTab>('toc')
const note = shallowRef<{ text: string; chapter?: number; anchor?: string }>()
const trail = ref<{ chapter: number; block: number }[]>([])
const seeking = ref<number>()
const tip = ref('')
const dirty = ref(false)
const saveFailed = ref(false)
const conflict = shallowRef<NovelPosition>()

const paged = computed(() => preferences.layout === 'page')
const theme = computed(() => themes.find(item => item.value === preferences.theme) ?? themes[0])
const style = computed(() => ({
  'background': theme.value.background,
  'color': theme.value.color,
  '--size': `${preferences.size}px`,
  '--leading': preferences.leading / 100,
  '--spacing': `${preferences.spacing / 100}em`,
  '--width': `${preferences.width}px`,
  '--indent': preferences.indent ? '2em' : '0',
  '--align': preferences.justify ? 'justify' : 'start',
  '--font': fonts.find(item => item.value === preferences.font)?.family ?? 'inherit',
}))
const chapterTitle = computed(() => book.value?.chapters[chapter.value - 1]?.title ?? '')
const nextVolume = computed(() => {
  const volumes = book.value?.volumes ?? []
  const index = volumes.findIndex(item => item.id === book.value?.id)
  return index < 0 ? undefined : volumes[index + 1]
})
const visibleMark = computed(() =>
  bookmarks.value.find(
    mark => mark.chapter === chapter.value && mark.block >= block.value && mark.block <= lastBlock.value,
  ),
)
const { tools, showTools, hideTools, toggleTools, stayTools, stopTools, markScroll, scrolled, toolsListeners } =
  useReaderTools({
    bars: '.novel-reader .chrome',
    held: () =>
      loading.value ||
      !!error.value ||
      !!failed.value ||
      panel.value ||
      !!note.value ||
      !!conflict.value ||
      saveFailed.value ||
      !!endPanel.value?.open,
    onFirstHide: () => notify('点击画面中央显示工具栏'),
  })

const chapters = new Map<number, Promise<string>>()
/** 每章之前的累计字数，用于换算全书百分比。 */
let offsets: number[] = [0]
let blocks: HTMLElement[] = []
let generation = 0
let request = 0
let revision = 0
/** 打开章节后、读者操作之前，图片加载引起的排版变化都重新对齐到目标。 */
let settling: Target | undefined
/** 当前画面在首段内的偏移：分页时为页数，滚动时为段落高度的比例，重新排版后沿用。 */
let inset = 0
let saving: Promise<void> | undefined
let saveTimer: ReturnType<typeof setTimeout> | undefined
let tipTimer: ReturnType<typeof setTimeout> | undefined
let frame = 0

function notify(message: string) {
  tip.value = message
  clearTimeout(tipTimer)
  tipTimer = setTimeout(() => {
    tip.value = ''
  }, 2800)
}

function fetchChapter(target: NovelReaderBook, number: number) {
  const cached = chapters.get(number)
  if (cached) return cached
  const loaded = novelApi.chapter(target.id, number).then(result => result.html)
  chapters.set(number, loaded)
  loaded.catch(() => chapters.delete(number))
  // 只保留临近章节，避免长篇读完后占用过多内存。
  for (const key of chapters.keys()) if (Math.abs(key - number) > 4) chapters.delete(key)
  return loaded
}

function collect() {
  blocks = [...(content.value?.querySelectorAll<HTMLElement>(BLOCK) ?? [])].filter(
    element => !element.querySelector(BLOCK) && (element.textContent?.trim() || element.querySelector('img')),
  )
  // 独占一段的插图居中；带有文字的段落里多为行内小图标，保持原有排版。
  for (const element of blocks) if (!element.textContent?.trim()) element.classList.add('illustration')
}

/** 直接写入栏数和间距再读取宽度，页数立即按新排版计算。 */
function measure() {
  const view = viewport.value
  const text = content.value
  if (!view || !text) return
  view.style.setProperty('--page-height', `${view.clientHeight}px`)
  if (!paged.value) {
    page.value = 0
    pages.value = 1
    return
  }
  const width = view.clientWidth
  const columns = width >= TWO_COLUMNS ? 2 : 1
  const gap = Math.max(MIN_GAP, width / columns - preferences.width)
  view.scrollTop = view.scrollLeft = 0
  view.style.setProperty('--columns', String(columns))
  view.style.setProperty('--gap', `${gap}px`)
  pageWidth.value = width
  // 末栏之后没有间距，补上一个再按整页换算；减去的小量用于抵消取整误差。
  pages.value = Math.max(1, Math.ceil((text.scrollWidth + gap) / width - 0.02))
  page.value = Math.min(page.value, pages.value - 1)
}
function pageOf(rect: DOMRect, origin: number) {
  return Math.max(0, Math.min(pages.value - 1, Math.floor((rect.left - origin + 1) / pageWidth.value)))
}
function reveal(spot: Element | Range) {
  const view = viewport.value
  const text = content.value
  if (!view || !text) return
  const rect = spot.getBoundingClientRect()
  if (paged.value) page.value = pageOf(rect, text.getBoundingClientRect().left)
  else view.scrollTop += rect.top - view.getBoundingClientRect().top - 24
}

/** 与服务端相同地按出现次序定位，并选中文字以便辨认。 */
function findHit(query: string, ordinal: number): Range | undefined {
  const text = content.value
  if (!text) return
  const needle = query.toLowerCase()
  const source = (text.textContent ?? '').toLowerCase()
  let at = -needle.length
  for (let i = 0; i <= ordinal; i++) {
    at = source.indexOf(needle, at + needle.length)
    if (at < 0) return
  }
  const walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT)
  const range = document.createRange()
  let passed = 0
  let started = false
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    const end = passed + node.data.length
    if (!started && at < end) {
      range.setStart(node, at - passed)
      started = true
    }
    if (started && at + needle.length <= end) {
      range.setEnd(node, at + needle.length - passed)
      const selection = window.getSelection()
      selection?.removeAllRanges()
      selection?.addRange(range)
      return range
    }
    passed = end
  }
}
function place(target: Target) {
  const view = viewport.value
  if (!view) return
  smooth.value = false
  const spot = target.hit
    ? findHit(target.hit.query, target.hit.ordinal)
    : target.anchor
      ? (content.value?.querySelector(`#${CSS.escape(target.anchor)}`) ?? undefined)
      : target.block
        ? blocks[Math.min(target.block, blocks.length - 1)]
        : undefined
  if (spot) reveal(spot)
  else if (paged.value) page.value = Math.min(pages.value - 1, Math.floor((target.fraction ?? 0) * pages.value))
  else view.scrollTop = (target.fraction ?? 0) * Math.max(0, view.scrollHeight - view.clientHeight)
  settling = target
  if (!paged.value) markScroll(view.scrollTop)
  locate()
}

/** 根据当前画面更新段落序号和全书百分比。 */
function locate() {
  const view = viewport.value
  const text = content.value
  const current = book.value
  if (!view || !text || !current) return
  let fraction: number
  if (paged.value) {
    const origin = text.getBoundingClientRect().left
    const numbers = blocks.map(element => pageOf(element.getBoundingClientRect(), origin))
    const first = numbers.findIndex(number => number >= page.value)
    const after = numbers.findIndex(number => number > page.value)
    lastBlock.value = Math.max(0, (after < 0 ? blocks.length : after) - 1)
    // 整页都在同一长段之内时，取开始于前面页的那一段。
    block.value = first < 0 || numbers[first] > page.value ? lastBlock.value : first
    inset = page.value - (numbers[block.value] ?? page.value)
    fraction = (page.value + 1) / pages.value
  } else {
    const box = view.getBoundingClientRect()
    const rects = blocks.map(element => element.getBoundingClientRect())
    const first = rects.findIndex(rect => rect.bottom > box.top + 8)
    const after = rects.findIndex(rect => rect.top >= box.bottom)
    block.value = first < 0 ? Math.max(0, blocks.length - 1) : first
    const top = rects[block.value]
    inset = top && top.height > 0 ? Math.max(0, Math.min(1, (box.top - top.top) / top.height)) : 0
    lastBlock.value = Math.max(block.value, (after < 0 ? blocks.length : after) - 1)
    const range = view.scrollHeight - view.clientHeight
    fraction = range > 1 ? Math.min(1, view.scrollTop / range) : 1
  }
  const total = offsets[offsets.length - 1] || 1
  const size = current.chapters[chapter.value - 1]?.size ?? 0
  percent.value = Math.min(100, Math.round((1000 * (offsets[chapter.value - 1] + size * fraction)) / total) / 10)
}

/** 排版变化后保持当前段落不动。 */
function relayout() {
  if (!content.value || turning.value) return
  const keep = blocks[block.value]
  smooth.value = false
  measure()
  if (settling) {
    place(settling)
    return
  }
  if (!keep) return
  reveal(keep)
  if (paged.value) page.value = Math.min(pages.value - 1, page.value + inset)
  else if (inset && viewport.value) viewport.value.scrollTop += 24 + keep.getBoundingClientRect().height * inset
}
/** 读者开始操作后不再对齐到打开时的位置，包括拖动滚动条。 */
function release() {
  settling = undefined
}
function onImage(event: Event) {
  if (event.target instanceof HTMLImageElement && (paged.value || settling)) relayout()
}

async function show(number: number, target: Target = {}): Promise<boolean> {
  const current = book.value
  if (!current) return false
  const order = ++request
  turning.value = true
  failed.value = undefined
  note.value = undefined
  try {
    const source = await fetchChapter(current, number)
    if (order !== request) return false
    chapter.value = number
    // 分页时图片延迟加载会让页数不断变化，改为随章节一起加载。
    html.value = paged.value ? source.replaceAll(' loading="lazy"', '') : source
    await nextTick()
    if (order !== request) return false
    collect()
    measure()
    place(target)
    if (number < current.chapters.length) void fetchChapter(current, number + 1).catch(() => undefined)
    return true
  } catch (cause) {
    if (order === request)
      failed.value = { chapter: number, target, message: getApiErrorMessage(cause) || '章节加载失败' }
    return false
  } finally {
    if (order === request) turning.value = false
  }
}
/** 读者主动移动后记录位置；仅打开章节不算阅读。 */
function moved() {
  locate()
  log.see()
  scheduleSave()
}
async function go(number: number, target: Target = {}) {
  panel.value = false
  if (await show(number, target)) moved()
}
function retry() {
  const last = failed.value
  if (last) void go(last.chapter, last.target)
}

function turn(direction: 1 | -1) {
  const view = viewport.value
  const current = book.value
  if (!view || !current || turning.value || failed.value || endPanel.value?.open) return
  settling = undefined
  note.value = undefined
  if (paged.value) {
    const next = page.value + direction
    if (next >= 0 && next < pages.value) {
      smooth.value = true
      page.value = next
      moved()
      return
    }
  } else {
    const range = view.scrollHeight - view.clientHeight
    if (direction > 0 ? view.scrollTop < range - 2 : view.scrollTop > 2) {
      view.scrollBy({ top: direction * view.clientHeight * 0.9, behavior: 'smooth' })
      return
    }
  }
  if (direction > 0) nextChapter()
  else if (chapter.value > 1) void go(chapter.value - 1, { fraction: 1 })
}
function nextChapter() {
  if (chapter.value < (book.value?.chapters.length ?? 0)) void go(chapter.value + 1)
  else void complete()
}
/** 翻页后收起工具栏；到达全书末尾时保持原状。 */
function browse(direction: 1 | -1) {
  turn(direction)
  hideTools()
}
function seek(value: number) {
  const total = offsets[offsets.length - 1]
  const position = (total * value) / 100
  seeking.value = undefined
  let index = offsets.findIndex(offset => offset > position)
  index = index < 0 ? offsets.length - 1 : index
  const size = offsets[index] - offsets[index - 1] || 1
  remember()
  void go(index, { fraction: Math.min(1, (position - offsets[index - 1]) / size) })
}

async function complete() {
  const target = book.value
  if (!target) return
  if (!finished.value) {
    finished.value = true
    log.finish()
  }
  percent.value = 100
  dirty.value = true
  await persist()
  // 有冲突或保存失败时先让读者处理，不用完成提示盖住。
  if (target !== book.value || conflict.value || saveFailed.value) return
  panel.value = false
  showTools()
  endPanel.value?.showModal()
}

/** 同一本书的写入串行执行，快速翻页只提交最近位置。 */
function persist(): Promise<void> {
  clearTimeout(saveTimer)
  if (saving) return saving
  const target = book.value
  if (!target || !dirty.value || conflict.value) return Promise.resolve()
  saving = (async () => {
    try {
      while (dirty.value && target === book.value) {
        dirty.value = false
        const result = await novelApi.save(target.id, {
          chapter: chapter.value,
          block: block.value,
          percent: percent.value,
          finished: finished.value,
          revision,
        })
        if (target !== book.value) return
        if (!result.saved) {
          dirty.value = true
          conflict.value = result
          return
        }
        revision = result.revision
        saveFailed.value = false
      }
    } catch {
      dirty.value = true
      saveFailed.value = true
    } finally {
      saving = undefined
    }
  })()
  return saving
}
function scheduleSave() {
  dirty.value = true
  clearTimeout(saveTimer)
  saveTimer = setTimeout(() => void persist(), 800)
}
function resolveConflict(useRemote: boolean) {
  const remote = conflict.value
  if (!remote) return
  revision = remote.revision
  conflict.value = undefined
  if (useRemote) {
    dirty.value = false
    finished.value = remote.finished
    void show(remote.chapter, { block: remote.block })
  } else void persist()
}
/** 回到页面时检查其他设备的进度；本机还有未保存的位置时先保存。 */
async function sync() {
  const target = book.value
  if (!target || document.hidden || saving || conflict.value) return
  if (dirty.value) return persist()
  try {
    const remote = await novelApi.open(target.id)
    if (target !== book.value || dirty.value || saving || remote.position.revision <= revision) return
    revision = remote.position.revision
    finished.value = remote.position.finished
    bookmarks.value = remote.bookmarks
    if (await show(remote.position.chapter, { block: remote.position.block })) notify('已同步其他设备的进度')
  } catch {
    // 下次翻页保存时会再次检查版本。
  }
}

async function open() {
  const id = Number(route.query.id)
  const order = ++generation
  await persist()
  if (order !== generation) return
  log.end()
  request++
  chapters.clear()
  blocks = []
  settling = undefined
  book.value = undefined
  html.value = error.value = ''
  failed.value = conflict.value = note.value = undefined
  dirty.value = saveFailed.value = panel.value = turning.value = false
  trail.value = []
  loading.value = true
  showTools()
  try {
    if (!Number.isSafeInteger(id) || id <= 0) throw new Error('请从轻小说书架选择要阅读的书')
    const data = await novelApi.open(id)
    if (order !== generation) return
    const restart = route.query.restart === '1'
    offsets = [0]
    for (const item of data.chapters) offsets.push(offsets[offsets.length - 1] + Math.max(1, item.size))
    bookmarks.value = data.bookmarks
    revision = data.position.revision
    finished.value = !restart && data.position.finished
    book.value = data
    loading.value = false
    log.begin({ source: 'novel', item: id, series: data.series, title: data.title })
    await nextTick()
    const shown = await (restart ? show(1) : show(data.position.chapter, { block: data.position.block }))
    if (order !== generation || !shown) return
    log.see()
    // 滚动布局的上下键由浏览器处理，需要正文获得焦点。
    viewport.value?.focus({ preventScroll: true })
    // 首次打开也要留下记录，书架才能显示继续阅读。
    if (restart || !revision || (!finished.value && data.position.percent === 0)) scheduleSave()
    if (restart) await router.replace(novelReaderRoute(id))
  } catch (cause) {
    if (order !== generation) return
    loading.value = false
    error.value = getApiErrorMessage(cause) || (cause instanceof Error ? cause.message : '') || '打开失败，请重试'
  }
}
/** 进度保存失败时先提示，由读者决定是否仍然离开。 */
async function leave(force = false) {
  await persist()
  if (!force && (conflict.value || saveFailed.value)) {
    endPanel.value?.close()
    return
  }
  if (router.options.history.state.back) router.back()
  else await router.replace(book.value ? novelDetailRoute(book.value.series) : '/novel')
}
function openVolume(id: number) {
  endPanel.value?.close()
  void router.replace(novelReaderRoute(id))
}
function restartBook() {
  endPanel.value?.close()
  finished.value = false
  void go(1)
}

async function toggleMark() {
  const target = book.value
  if (!target || turning.value) return
  try {
    const existing = visibleMark.value
    const excerpt = blocks[block.value]?.textContent?.trim().slice(0, 80) || '插图'
    const rows = existing
      ? await novelApi.removeBookmark(target.id, existing.id)
      : await novelApi.addBookmark(target.id, { chapter: chapter.value, block: block.value, excerpt })
    if (target === book.value) bookmarks.value = rows
  } catch {
    notify('书签保存失败，请重试')
  }
}
async function removeMark(mark: NovelBookmark) {
  const target = book.value
  if (!target) return
  try {
    const rows = await novelApi.removeBookmark(target.id, mark.id)
    if (target === book.value) bookmarks.value = rows
  } catch {
    notify('书签删除失败，请重试')
  }
}

/** 从目录、搜索或注释跳走之前记下原位置，可逐次返回。 */
function remember() {
  trail.value = [...trail.value.slice(-9), { chapter: chapter.value, block: block.value }]
}
function goBackTo() {
  const last = trail.value[trail.value.length - 1]
  if (!last) return
  trail.value = trail.value.slice(0, -1)
  void go(last.chapter, { block: last.block })
}
function jump(number: number, target: Target) {
  remember()
  void go(number, target)
}
function openHit(query: string, hit: NovelSearchHit) {
  jump(hit.chapter, { hit: { query, ordinal: hit.ordinal } })
}

/** 取出注释所在段落；标识落在序号上时，正文可能在下一段。 */
async function readNote(number: number, anchor: string) {
  const current = book.value
  if (!current) return ''
  const source = new DOMParser().parseFromString(await fetchChapter(current, number), 'text/html')
  const mark = source.getElementById(anchor)
  const holder = mark?.closest('li,p,dd,aside,td') ?? mark?.nextElementSibling ?? mark?.parentElement
  const text = holder?.textContent?.trim() ?? ''
  const following = text.length <= 6 ? (holder?.nextElementSibling?.textContent?.trim() ?? '') : ''
  return `${text} ${following}`.trim().slice(0, 2000)
}
async function followLink(link: HTMLAnchorElement, event: MouseEvent) {
  if (link.target === '_blank') return
  event.preventDefault()
  if (link.dataset.note) {
    note.value = { text: link.dataset.note }
    return
  }
  const number = Number(link.dataset.chapter)
  const anchor = link.dataset.anchor ?? ''
  if (!number) return
  if (link.dataset.ref !== undefined) {
    const text = await readNote(number, anchor).catch(() => '')
    if (text) {
      note.value = { text, chapter: number, anchor }
      return
    }
  }
  jump(number, { anchor })
}
function openNote() {
  const target = note.value
  if (target?.chapter) jump(target.chapter, { anchor: target.anchor })
}

let startX = 0
let startY = 0
let ignoreClick = false
function touchStart(event: TouchEvent) {
  settling = undefined
  startX = event.touches[0].clientX
  startY = event.touches[0].clientY
  ignoreClick = event.touches.length !== 1
}
function touchEnd(event: TouchEvent) {
  if (!paged.value || ignoreClick || window.getSelection()?.toString()) return
  const dx = event.changedTouches[0].clientX - startX
  const dy = event.changedTouches[0].clientY - startY
  if (Math.abs(dx) > Math.max(48, Math.abs(dy) * 1.4)) {
    ignoreClick = true
    browse(dx < 0 ? 1 : -1)
  }
}
function click(event: MouseEvent) {
  if (ignoreClick) {
    ignoreClick = false
    return
  }
  const link = event.target instanceof Element ? event.target.closest('a') : null
  if (link) {
    void followLink(link, event)
    return
  }
  if (note.value) {
    note.value = undefined
    return
  }
  // 选择文字后松开鼠标也会触发点击。
  if (window.getSelection()?.toString()) return
  const ratio = event.clientX / window.innerWidth
  if (!paged.value || (ratio > 0.3 && ratio < 0.7)) toggleTools()
  else browse(ratio <= 0.3 ? -1 : 1)
}
let lastWheel = 0
function wheel(event: WheelEvent) {
  settling = undefined
  if (!paged.value || event.ctrlKey || Math.abs(event.deltaY) < 15 || performance.now() - lastWheel < 320) return
  lastWheel = performance.now()
  browse(event.deltaY > 0 ? 1 : -1)
}
function onScroll() {
  const view = viewport.value
  if (!view || frame) return
  // 浏览器查找等操作可能滚动分页容器，位置只由页码决定。
  if (paged.value) {
    view.scrollLeft = view.scrollTop = 0
    return
  }
  frame = requestAnimationFrame(() => {
    frame = 0
    if (paged.value || settling || turning.value) return
    scrolled(view.scrollTop)
    if (view.scrollTop + view.clientHeight >= view.scrollHeight - 2 && !tools.value) showTools()
    moved()
  })
}
async function fullscreen() {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await root.value?.requestFullscreen()
  } catch {
    notify('当前浏览器暂不支持全屏')
  }
}
function openPanel(value: NovelPanelTab) {
  note.value = undefined
  tab.value = value
  panel.value = true
}
function keydown(event: KeyboardEvent) {
  if (endPanel.value?.open || event.altKey || event.ctrlKey || event.metaKey) return
  if (event.key === 'Escape') {
    if (note.value) note.value = undefined
    else if (panel.value) panel.value = false
    else showTools()
    return
  }
  const field = event.target instanceof HTMLInputElement
  if (field || panel.value || !book.value || (event.target instanceof HTMLButtonElement && event.key === ' ')) return
  switch (event.key) {
    case 'ArrowLeft':
      if (paged.value) browse(-1)
      else if (chapter.value > 1) void go(chapter.value - 1)
      break
    case 'ArrowRight':
      if (paged.value) browse(1)
      else nextChapter()
      break
    case 'PageUp':
      browse(-1)
      break
    case 'PageDown':
    case ' ':
      browse(event.shiftKey ? -1 : 1)
      break
    case 't':
      openPanel('toc')
      break
    case 'b':
      void toggleMark()
      break
    case 'f':
      void fullscreen()
      break
    default:
      // 滚动布局的上下键由浏览器处理，之后不再自动对齐。
      settling = undefined
      return
  }
  event.preventDefault()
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

const observer = typeof ResizeObserver === 'undefined' ? undefined : new ResizeObserver(() => relayout())
watch(viewport, view => {
  observer?.disconnect()
  if (view) observer?.observe(view)
})
watch(
  () => preferences.layout,
  () => {
    // 两种布局的图片加载方式不同，切换后重新生成正文并回到同一段。
    const at = block.value
    if (book.value) void show(chapter.value, { block: at })
  },
  { flush: 'post' },
)
watch(
  () => [
    preferences.size,
    preferences.leading,
    preferences.spacing,
    preferences.width,
    preferences.font,
    preferences.indent,
  ],
  relayout,
  { flush: 'post' },
)
function prefer(change: Partial<NovelPreferences>) {
  Object.assign(preferences, change)
}
watch(
  () => route.query.id,
  () => {
    if (route.path === '/novel/reader') void open()
  },
)
onMounted(() => {
  document.addEventListener('visibilitychange', visibility)
  window.addEventListener('keydown', keydown)
  void open()
})
onBeforeUnmount(() => {
  generation++
  request++
  clearTimeout(tipTimer)
  cancelAnimationFrame(frame)
  stopTools()
  observer?.disconnect()
  document.removeEventListener('visibilitychange', visibility)
  window.removeEventListener('keydown', keydown)
  log.end()
  void persist()
})
</script>

<template>
  <Teleport to="body">
    <section ref="root" class="novel-reader" :style="style" aria-label="轻小说阅读器" v-on="toolsListeners">
      <div v-if="loading" class="center" role="status">正在打开…</div>
      <div v-else-if="error" class="center" role="alert">
        {{ error }}
        <button type="button" @click="open">重试</button>
        <button type="button" @click="leave(true)">返回</button>
      </div>
      <template v-else-if="book">
        <div class="info top-info" aria-hidden="true">{{ chapterTitle }}</div>
        <div
          ref="viewport"
          class="viewport"
          :class="paged ? 'paged' : 'scrolling'"
          tabindex="-1"
          @click="click"
          @pointerdown.passive="release"
          @scroll.passive="onScroll"
          @touchstart.passive="touchStart"
          @touchend.passive="touchEnd"
          @wheel.passive="wheel"
        >
          <!-- 正文由服务端按白名单重建，不含原始标记。 -->
          <article
            ref="content"
            class="content"
            :class="{ smooth, dim: theme.value === 'night' }"
            :lang="book.language || undefined"
            :style="paged ? { transform: `translateX(${-page * pageWidth}px)` } : undefined"
            @load.capture="onImage"
            v-html="html"
          />
          <nav v-if="!paged && html && !failed" class="chapter-end" aria-label="章节切换" @click.stop>
            <button type="button" :disabled="chapter <= 1 || turning" @click="go(chapter - 1)">上一章</button>
            <button type="button" :disabled="turning" @click="nextChapter">
              {{ chapter < book.chapters.length ? '下一章' : '读完本书' }}
            </button>
          </nav>
        </div>
        <div class="info bottom-info" aria-hidden="true">
          <span>{{ paged ? `本章 ${page + 1} / ${pages} 页` : '' }}</span
          ><span>{{ percent }}%</span>
        </div>
        <div v-if="turning && !html" class="center" role="status">正在读取章节…</div>
        <div v-else-if="failed" class="center" role="alert">
          {{ failed.message }}
          <button type="button" @click="retry">重试</button>
        </div>

        <header class="chrome top" :class="{ tucked: !tools }">
          <button type="button" title="返回" @click="leave()"><VIcon icon="mdi-arrow-left" /></button>
          <div class="heading">
            <strong>{{ book.title }}</strong
            ><small>{{ chapterTitle }}</small>
          </div>
          <button type="button" :title="visibleMark ? '移除书签' : '添加书签'" @click="toggleMark">
            <VIcon :icon="visibleMark ? 'mdi-bookmark' : 'mdi-bookmark-outline'" />
          </button>
          <button type="button" title="书内搜索" @click="openPanel('search')"><VIcon icon="mdi-magnify" /></button>
          <button type="button" title="全屏 (F)" @click="fullscreen"><VIcon icon="mdi-fullscreen" /></button>
          <button type="button" title="阅读设置" @click="openPanel('settings')">
            <VIcon icon="mdi-format-size" />
          </button>
        </header>
        <footer class="chrome bottom" :class="{ tucked: !tools }">
          <button type="button" title="目录 (T)" @click="openPanel('toc')">
            <VIcon icon="mdi-format-list-bulleted" />
          </button>
          <button type="button" title="上一章" :disabled="chapter <= 1 || turning" @click="go(chapter - 1)">
            <VIcon icon="mdi-skip-previous" />
          </button>
          <input
            type="range"
            min="0"
            max="100"
            step="0.1"
            :value="seeking ?? percent"
            aria-label="全书进度"
            @input="seeking = Number(($event.target as HTMLInputElement).value)"
            @change="seek(Number(($event.target as HTMLInputElement).value))"
          />
          <span class="num">{{ seeking ?? percent }}%</span>
          <button type="button" title="下一章" :disabled="turning" @click="nextChapter">
            <VIcon icon="mdi-skip-next" />
          </button>
          <button v-if="trail.length" type="button" class="back" @click="goBackTo">返回原处</button>
        </footer>

        <NovelPanel
          v-if="panel"
          v-model:tab="tab"
          :book="book"
          :chapter="chapter"
          :bookmarks="bookmarks"
          :preferences="preferences"
          @close="panel = false"
          @jump="(number, anchor) => jump(number, { anchor })"
          @mark="mark => jump(mark.chapter, { block: mark.block })"
          @remove="removeMark"
          @hit="openHit"
          @prefer="prefer"
        />

        <section v-if="note" class="note" role="dialog" aria-label="注释">
          <p>{{ note.text }}</p>
          <button v-if="note.chapter" type="button" @click="openNote">查看原处</button>
          <button type="button" @click="note = undefined">关闭</button>
        </section>

        <dialog ref="endPanel" class="finished" aria-labelledby="novel-finished" @close="stayTools">
          <h2 id="novel-finished">本书读完！</h2>
          <p>{{ book.title }}</p>
          <button v-if="nextVolume" type="button" class="primary" @click="openVolume(nextVolume.id)">
            继续阅读 · {{ nextVolume.title }}
          </button>
          <button type="button" @click="restartBook">从头重读</button>
          <button type="button" @click="leave()">离开阅读器</button>
          <button type="button" @click="endPanel?.close()">留在末页</button>
        </dialog>
      </template>

      <div v-if="conflict" class="notice" role="alert">
        另一设备已读到 {{ conflict.percent }}%
        <button type="button" @click="resolveConflict(true)">使用该进度</button>
        <button type="button" @click="resolveConflict(false)">保留当前位置</button>
      </div>
      <div v-else-if="saveFailed" class="notice" role="alert">
        进度尚未同步
        <button type="button" @click="persist">重试</button>
        <button type="button" @click="leave(true)">仍然离开</button>
      </div>
      <div v-else-if="tip" class="notice" role="status">{{ tip }}</div>
    </section>
  </Teleport>
</template>

<style scoped>
.novel-reader {
  position: fixed;
  z-index: 3000;
  inset: 0;
  font-size: var(--mp-text-body);
}
.viewport {
  position: absolute;
  inset: calc(40px + env(safe-area-inset-top)) 0 calc(36px + env(safe-area-inset-bottom));
  outline: none;
}
.scrolling {
  overflow: hidden auto;
  overscroll-behavior: contain;
}
.paged {
  overflow: hidden;
  touch-action: pan-y pinch-zoom;
}
.content {
  font-family: var(--font);
  font-size: var(--size);
  line-height: var(--leading);
  overflow-wrap: anywhere;
  text-align: var(--align);
}
.scrolling .content {
  box-sizing: content-box;
  max-inline-size: var(--width);
  margin-inline: auto;
  padding: 8px 20px 32px;
}
/* 两侧各留半个栏距，一页恰好等于视口宽度，翻页只需平移整数倍。 */
.paged .content {
  block-size: 100%;
  margin-inline: calc(var(--gap) / 2);
  column-count: var(--columns);
  column-fill: auto;
  column-gap: var(--gap);
}
.smooth {
  transition: transform 0.16s ease-out;
}
.content :deep(p) {
  margin: 0 0 var(--spacing);
  text-indent: var(--indent);
}
.content :deep(:is(h1, h2, h3, h4, h5, h6)) {
  margin: 0.6em 0 1em;
  font-size: 1.25em;
  font-weight: 700;
  line-height: 1.45;
  text-align: start;
  break-after: avoid;
}
.content :deep(h1) {
  font-size: 1.45em;
}
.content :deep([data-align='center']) {
  text-align: center;
  text-indent: 0;
}
.content :deep([data-align='right']) {
  text-align: end;
  text-indent: 0;
}
.content :deep(img) {
  max-inline-size: 100%;
  max-block-size: calc(var(--page-height, 100dvh) - 2.5em);
  object-fit: contain;
  vertical-align: middle;
  break-inside: avoid;
}
.content :deep(.illustration) {
  text-align: center;
  text-indent: 0;
}
.content :deep(rt) {
  font-size: 0.5em;
  text-indent: 0;
}
.content :deep(a) {
  color: inherit;
  text-decoration: underline;
  text-underline-offset: 0.2em;
}
.content :deep(:is(ul, ol)) {
  margin-block: 0 var(--spacing);
  padding-inline-start: 1.6em;
}
.content :deep(blockquote) {
  margin: 0 0 var(--spacing);
  padding-inline-start: 1em;
  border-inline-start: 2px solid currentColor;
}
.content :deep(table) {
  max-inline-size: 100%;
  border-collapse: collapse;
}
.content :deep(:is(td, th)) {
  padding: 4px 8px;
  border: 1px solid currentColor;
}
.content :deep(pre) {
  white-space: pre-wrap;
}
.content :deep(hr) {
  margin-block: 1.2em;
  border: 0;
  border-block-start: 1px solid currentColor;
  opacity: 0.4;
}
.dim :deep(img) {
  filter: brightness(0.75);
}
.chapter-end {
  display: flex;
  justify-content: center;
  gap: 12px;
  padding: 12px 20px 48px;
}
.chapter-end button {
  border: 1px solid currentColor;
  padding-inline: 20px;
}
.info {
  position: absolute;
  inset-inline: 20px;
  display: flex;
  justify-content: space-between;
  overflow: hidden;
  font-size: var(--mp-text-caption);
  font-variant-numeric: tabular-nums;
  opacity: 0.6;
  pointer-events: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.top-info {
  inset-block-start: calc(12px + env(safe-area-inset-top));
}
.bottom-info {
  inset-block-end: calc(10px + env(safe-area-inset-bottom));
}
.chrome,
.note {
  background: #111;
  color: #f5f5f5;
}
.chrome {
  position: absolute;
  z-index: 2;
  inset-inline: 0;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px max(12px, env(safe-area-inset-left));
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}
/* 只做透明处理而不移出布局，键盘焦点进入时仍能重新唤出。 */
.tucked {
  opacity: 0;
  pointer-events: none;
}
.top {
  inset-block-start: 0;
  padding-block-start: calc(6px + env(safe-area-inset-top));
  border-block-end: 1.5px solid #f5f5f5;
}
.bottom {
  inset-block-end: 0;
  padding-block-end: calc(6px + env(safe-area-inset-bottom));
  border-block-start: 1.5px solid #f5f5f5;
}
.top.tucked {
  transform: translateY(-12px);
}
.bottom.tucked {
  transform: translateY(12px);
}
.heading,
.bottom input {
  flex: 1;
  min-inline-size: 0;
}
.bottom input {
  block-size: 42px;
  accent-color: #fff;
}
.heading > * {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.heading small {
  color: #ccc;
}
.num {
  min-inline-size: 4.2em;
  font-variant-numeric: tabular-nums;
  text-align: end;
}
.back {
  border: 1px solid currentColor;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-inline-size: 42px;
  min-block-size: 42px;
  padding: 6px 10px;
  border-radius: 2px;
  color: inherit;
}
button:disabled {
  opacity: 0.4;
}
.chrome button:is(:hover, :focus-visible):enabled,
.note button:is(:hover, :focus-visible) {
  background: #fff;
  color: #111;
}
.note {
  position: absolute;
  z-index: 3;
  inset: auto 0 0;
  max-block-size: 50dvh;
  margin-inline: auto;
  max-inline-size: 720px;
  overflow: auto;
  padding: 16px 18px calc(14px + env(safe-area-inset-bottom));
  border: 2px solid #f5f5f5;
}
.note p {
  margin-block-end: 10px;
  line-height: 1.7;
  overflow-wrap: anywhere;
  white-space: pre-line;
}
.note button {
  margin-inline-end: 8px;
  border: 1px solid currentColor;
}
.center,
.notice {
  position: absolute;
  z-index: 5;
  inset-block-end: 48%;
  inset-inline-start: 50%;
  inline-size: max-content;
  max-inline-size: 92%;
  padding: 10px 18px;
  border: 2px solid #111;
  background: #fff;
  box-shadow: 3px 3px 0 #111;
  color: #111;
  font-weight: 700;
  text-align: center;
  transform: translateX(-50%);
}
.notice {
  inset-block-end: 15%;
}
:is(.center, .notice) button {
  text-decoration: underline;
}
.finished {
  inline-size: min(25rem, calc(100% - 36px));
  margin: auto;
  padding: 18px;
  border: 3px solid #111;
  background: #fff;
  box-shadow: 4px 4px #fff;
  color: #111;
  overflow-wrap: anywhere;
  text-align: center;
}
.finished::backdrop {
  background: #000a;
}
.finished h2 {
  font-weight: 900;
}
.finished p {
  margin-block: 8px 14px;
}
.finished button {
  inline-size: 100%;
  margin-block-start: 8px;
  border: 1px solid #111;
  font-weight: 700;
}
.finished .primary,
.finished button:is(:hover, :focus-visible) {
  background: #111;
  color: #fff;
}
@media (prefers-reduced-motion: reduce) {
  .smooth,
  .chrome {
    transition: none;
  }
}
@media (max-width: 480px) {
  .chrome {
    gap: 2px;
    padding-inline: 4px;
  }
  .num {
    min-inline-size: 3.4em;
  }
}
</style>
