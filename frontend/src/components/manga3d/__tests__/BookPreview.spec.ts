import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import type { ShelfBookData } from '../types'
import BookPreview from '../BookPreview.vue'
import { resumeVolume } from '../bookPreview'

const {
  detail,
  progress,
  cloud,
  readerBook,
  exploreDetail,
  searchMetadata,
  matchSeriesMetadata,
  userState,
} = vi.hoisted(() => ({
  detail: vi.fn(),
  progress: vi.fn(),
  cloud: vi.fn(),
  readerBook: vi.fn(),
  exploreDetail: vi.fn(),
  searchMetadata: vi.fn(),
  matchSeriesMetadata: vi.fn(),
  userState: { superUser: true, userName: 'demo', permissions: undefined as Record<string, unknown> | undefined },
}))

vi.mock('@/api/manga', () => ({
  mangaApi: {
    getSeriesDetail: detail,
    searchMetadata,
    matchSeriesMetadata,
  },
  exploreApi: { detail: exploreDetail },
  formatBytes: (bytes: number) => `${bytes} B`,
  MANGA_STATUS_LABELS: { ongoing: { label: '连载中', color: 'primary' }, completed: { label: '已完结', color: 'success' } },
}))
vi.mock('@/api/mangaReader', () => ({
  readerApi: {
    progress,
    book: readerBook,
    page: (book: { id: number; version?: string }, page: number) => `/pages/${book.id}/${page}`,
  },
}))
vi.mock('@/api/mangaU115', () => ({ mangaU115Api: { getIndexSeriesDetail: cloud } }))
vi.mock('@/stores', () => ({ useUserStore: () => userState }))
vi.mock('../coverArt', () => {
  const canvas = () => document.createElement('canvas')
  return {
    generateFrontCoverCanvas: canvas,
    generateBackCoverCanvas: canvas,
    generateEndpaperCanvas: canvas,
    generateSpineCanvas: canvas,
    generateObiFrontCanvas: canvas,
    generateObiBackCanvas: canvas,
    generateObiSpineCanvas: canvas,
    drawRealImageOnFrontCover: vi.fn(),
    drawRealImageOnSpine: vi.fn(),
    isUnreadBook: (item: { progress?: number }) => !(item.progress && item.progress > 0),
    getObiPalette: () => ({ bg: '#b93a32', fg: '#faf6ee', accent: '#f3d48c', muted: '#faf6ee' }),
  }
})

const book = { id: 'series-1', seriesId: 1, source: 'local', title: '星海', volumeLabel: '全三卷' } as ShelfBookData
function preview(item = book, instant = false, extra: Record<string, unknown> = {}) {
  return mount(BookPreview, { props: { book: item, instant, mood: 'obsidian', pinned: false, ...extra } })
}

beforeEach(() => {
  vi.clearAllMocks()
  userState.superUser = true
  userState.userName = 'demo'
  userState.permissions = undefined
})

it('续读跳过损坏卷，优先最新未读，读完才重读', () => {
  const rows = [1, 2, 3].map(id => ({ id, title: String(id), note: '', finished: id === 1, disabled: id === 2 }))
  expect(resumeVolume(rows, 1).volume.id).toBe(3)
  expect(resumeVolume(rows, 3).label).toBe('继续阅读')
  rows[2].finished = true
  expect(resumeVolume(rows, 3).label).toBe('重新阅读')
  expect(resumeVolume([]).volume).toBeUndefined()
})

it('本地目录展示真实进度，按缺卷号检索并跳转下一可读卷', async ({ onTestFinished }) => {
  // jsdom 不提供滚动布局，记录展开卷册时实际定位的按钮。
  const scroll = vi.fn()
  const original = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView')
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scroll })
  onTestFinished(() => {
    if (original) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', original)
    else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
  })
  detail.mockResolvedValueOnce({
    items: [1, 3].map(id => ({ id, volume_no: id, availability: 'available' })),
    gaps: { volumes: ['2'] },
  })
  progress.mockResolvedValueOnce({ 1: { latest: { id: 1 }, volumes: [{ id: 1, page: 8, total: 8, finished: true }] } })
  const w = preview()
  onTestFinished(() => w.unmount())
  await flushPromises()
  expect(w.get('.read').text()).toBe('阅读下一卷')
  const overview = w.get('.collection-overview')
  expect(overview.attributes('aria-expanded')).toBe('false')
  await overview.trigger('click')
  expect(overview.attributes('aria-expanded')).toBe('true')
  expect(scroll.mock.contexts[0]).toBe(w.get('.volumes [aria-current="true"]').element)
  expect(w.get('.gaps button').text()).toContain('第2卷')
  await w.get('.gaps button').trigger('click')
  expect(w.emitted('navigate')?.[0][0]).toEqual({ path: '/resource', query: { keyword: '星海 第2卷' } })
  await w.get('.read').trigger('click')
  expect(w.emitted('navigate')?.[1][0]).toEqual({ path: '/manga/reader', query: { id: '3' } })
})

it('从本地切到同人志后丢弃旧响应，直接阅读不跳回旧书', async () => {
  let finish!: (value: unknown) => void
  detail.mockReturnValueOnce(
    new Promise(resolve => {
      finish = resolve
    }),
  )
  progress.mockResolvedValueOnce({})
  const w = preview(book, true)
  await w.setProps({ book: { ...book, id: 'doujin-8', source: 'doujin', doujinId: 8 } })
  finish({ items: [{ id: 1, availability: 'available' }] })
  await flushPromises()
  expect(w.emitted('navigate')).toEqual([[{ path: '/manga/reader', query: { source: 'doujin', id: '8' } }]])
  w.unmount()
})

it('115 只使用索引目录及本会话上次打开的有效卷册，保留长 CID', async () => {
  const cid = '10000000000000000011'
  cloud.mockResolvedValueOnce({
    items: [
      { id: 1, cid },
      { id: 2, cid },
    ],
  })
  sessionStorage.setItem('mp-3d-last:demo:u115-1', `${cid}:2`)
  const w = preview({ ...book, id: 'u115-1', source: '115' }, true)
  await flushPromises()
  expect(w.emitted('navigate')).toEqual([[{ path: '/manga/reader', query: { source: '115', id: '2', cid } }]])
  sessionStorage.removeItem('mp-3d-last:demo:u115-1')
  w.unmount()
})

it('顶部渲染集合位置与计数，单本时禁用翻页按钮', async ({ onTestFinished }) => {
  detail.mockResolvedValueOnce({ items: [{ id: 1, volume_no: 1, availability: 'available' }], gaps: { volumes: [] } })
  progress.mockResolvedValueOnce({})
  const w = preview(book, false, { collectionLabel: '漫画推荐', position: 6, count: 24 })
  onTestFinished(() => w.unmount())
  await flushPromises()
  expect(w.get('header .nav-btn').text()).toContain('放回书架')
  expect(w.get('.header-pos').text()).toBe('漫画推荐 · 06 / 24')
  expect(w.get('button[aria-label="上一本"]').attributes('disabled')).toBeUndefined()
  expect(w.get('button[aria-label="下一本"]').attributes('disabled')).toBeUndefined()

  await w.setProps({ position: 1, count: 1 })
  expect(w.get('.header-pos').text()).toBe('漫画推荐 · 01 / 01')
  expect(w.get('button[aria-label="上一本"]').attributes('disabled')).toBeDefined()
  expect(w.get('button[aria-label="下一本"]').attributes('disabled')).toBeDefined()
})

it('back() 按 match -> more -> trial -> volumes -> false 顺序逐层收起', async ({ onTestFinished }) => {
  detail.mockResolvedValueOnce({
    items: [1, 2].map(id => ({ id, volume_no: id, availability: 'available' })),
    gaps: { volumes: [] },
  })
  progress.mockResolvedValueOnce({})
  readerBook.mockResolvedValueOnce({ id: 1, total: 5, version: 'v1' })
  searchMetadata.mockResolvedValueOnce({ candidates: [], errors: {} })

  const w = preview(book)
  onTestFinished(() => w.unmount())
  await flushPromises()
  const vm = w.vm as unknown as { back: () => boolean; turnTrial: (dir: -1 | 1) => boolean }

  expect(vm.back()).toBe(false)
  expect(vm.turnTrial(1)).toBe(false)

  // 打开卷册
  await w.get('.collection-overview').trigger('click')
  expect(w.find('.volume-drawer').exists()).toBe(true)

  // 打开试读并翻页
  await w.findAll('.actions-secondary .ghost-btn').find(b => b.text() === '试读')!.trigger('click')
  await flushPromises()
  expect(w.find('.trial-panel').exists()).toBe(true)
  expect(w.get('.trial-pager .num').text()).toBe('1 / 5')
  expect(vm.turnTrial(1)).toBe(true)
  await flushPromises()
  expect(w.get('.trial-pager .num').text()).toBe('2 / 5')
  expect(vm.turnTrial(-1)).toBe(true)
  await flushPromises()
  expect(w.get('.trial-pager .num').text()).toBe('1 / 5')

  // 先收起试读，保留卷册展开
  expect(vm.back()).toBe(true)
  await flushPromises()
  expect(w.find('.trial-panel').exists()).toBe(false)
  expect(w.find('.volume-drawer').exists()).toBe(true)

  // 打开更多菜单并打开匹配面板
  await w.get('.more-btn').trigger('click')
  expect(w.find('.more-menu').exists()).toBe(true)
  await w.findAll('.more-menu button').find(b => b.text() === '重新刮削')!.trigger('click')
  await flushPromises()
  expect(w.find('.match-panel').exists()).toBe(true)

  // 收起顺序：match -> 回到内容后再打开 more -> more -> volumes -> false
  await w.get('header .nav-btn').trigger('click')
  expect(w.emitted('close')).toBeUndefined()
  expect(w.find('.match-panel').exists()).toBe(false)

  await w.get('.more-btn').trigger('click')
  expect(w.find('.more-menu').exists()).toBe(true)
  expect(vm.back()).toBe(true)
  await flushPromises()
  expect(w.find('.more-menu').exists()).toBe(false)
  expect(w.find('.volume-drawer').exists()).toBe(true)

  expect(vm.back()).toBe(true)
  await flushPromises()
  expect(w.find('.volume-drawer').exists()).toBe(false)

  expect(vm.back()).toBe(false)
  await w.get('header .nav-btn').trigger('click')
  expect(w.emitted('close')).toHaveLength(1)
})

it('探索条目命中 localMatch 时展示已入库标识并读取真实本地阅读状态', async ({ onTestFinished }) => {
  const localMatch = {
    id: 'series-42',
    seriesId: 42,
    source: 'local' as const,
    title: '星海',
    volumeLabel: '3 卷',
    author: '作者甲',
  } as ShelfBookData
  const exploreBook = {
    ...book,
    id: 'explore-c99',
    seriesId: 0,
    exploreComicId: 'c99',
    matchedBy: '标题匹配',
    localMatch,
  } as ShelfBookData
  exploreDetail.mockResolvedValueOnce({ comic_id: 'c99', title: '星海', authors: ['作者甲'], description: '简介' })
  detail.mockResolvedValueOnce({
    items: [1, 2].map(id => ({ id, volume_no: id, availability: 'available' })),
    gaps: { volumes: ['3'] },
  })
  progress.mockResolvedValueOnce({
    42: { latest: { id: 2 }, volumes: [{ id: 2, page: 12, total: 30, finished: false }] },
  })

  const w = preview(exploreBook)
  onTestFinished(() => w.unmount())
  await flushPromises()

  expect(w.get('.state-badge.owned').text()).toBe('已入库')
  expect(w.get('.match-by').text()).toContain('标题匹配')
  expect(w.get('.read').text()).toBe('继续阅读 · 第 2 卷')
  expect(w.findAll('.actions-secondary .ghost-btn').some(b => b.text() === '探索详情')).toBe(true)
  expect(w.findAll('.actions-secondary .ghost-btn').some(b => b.text() === '搜索缺卷')).toBe(true)

  await w.get('.read').trigger('click')
  expect(w.emitted('navigate')?.[0][0]).toEqual({ path: '/manga/reader', query: { id: '2' } })
})

it('selectedVolume 支持指定可读卷直读与缺卷检索提示', async ({ onTestFinished }) => {
  detail.mockResolvedValueOnce({
    items: [1, 2, 3].map(id => ({ id, volume_no: id, availability: 'available' })),
    gaps: { volumes: [] },
  })
  progress.mockResolvedValueOnce({
    1: { latest: { id: 1 }, volumes: [{ id: 2, page: 4, total: 20, finished: false }] },
  })
  const wReadable = preview({
    ...book,
    selectedVolume: { id: 2, label: '第 2 卷' },
  } as ShelfBookData)
  onTestFinished(() => wReadable.unmount())
  await flushPromises()
  expect(wReadable.get('.read').text()).toBe('继续阅读 · 第 2 卷')
  await wReadable.get('.read').trigger('click')
  expect(wReadable.emitted('navigate')?.[0][0]).toEqual({ path: '/manga/reader', query: { id: '2' } })

  detail.mockResolvedValueOnce({
    items: [{ id: 1, volume_no: 1, availability: 'available' }],
    gaps: { volumes: ['4'] },
  })
  progress.mockResolvedValueOnce({})
  const wGap = preview({
    ...book,
    selectedVolume: { label: '第 4 卷', gap: true },
  } as ShelfBookData)
  onTestFinished(() => wGap.unmount())
  await flushPromises()
  expect(wGap.get('.callout-note').text()).toContain('第 4 卷 尚未入库')
  expect(wGap.get('.read').text()).toBe('搜索 第 4 卷')
  await wGap.get('.read').trigger('click')
  expect(wGap.emitted('navigate')?.[0][0]).toEqual({ path: '/resource', query: { keyword: '星海 第 4 卷' } })
})

it('本地未刮削书目支持内联搜索匹配、原地刷新并发出 metadata-changed 与定位事件', async ({ onTestFinished }) => {
  const unscraped = { ...book, scraped: false, bayIndex: 2 } as ShelfBookData
  detail.mockResolvedValueOnce({
    series: { id: 1, title: '星海', item_count: 2, authors: ['未知作者'], tags: [] },
    items: [{ id: 10, volume_no: 1, availability: 'available' }],
    gaps: { volumes: [] },
  })
  progress.mockResolvedValueOnce({})
  searchMetadata.mockResolvedValueOnce({
    candidates: [
      { source: 'bangumi', id: '12345', title: '星海', title_zh: '星海旅人', year: 2024, authors: ['林间'], confidence: 0.96 },
    ],
    errors: {},
  })
  matchSeriesMetadata.mockResolvedValueOnce({ ok: true })
  detail.mockResolvedValueOnce({
    series: {
      id: 1,
      title: '星海旅人',
      title_zh: '星海旅人',
      item_count: 2,
      authors: ['林间'],
      tags: ['科幻'],
      metadata_source: 'bangumi',
      metadata_updated_at: 1700000000,
    },
    items: [{ id: 10, volume_no: 1, availability: 'available' }],
    gaps: { volumes: [] },
  })
  progress.mockResolvedValueOnce({})

  const w = preview(unscraped, false, { matchedBayLabel: '科幻区' })
  onTestFinished(() => w.unmount())
  await flushPromises()

  expect(w.get('.subtle-prompt').text()).toContain('尚未匹配漫画元数据')
  expect(w.get('.read').text()).toBe('匹配漫画信息')
  expect(w.findAll('.actions-secondary .ghost-btn').some(b => b.text() === '直接阅读')).toBe(true)

  await w.get('.read').trigger('click')
  await flushPromises()
  expect(searchMetadata).toHaveBeenCalledWith('星海', 8, expect.any(AbortSignal))
  expect(w.get('.match-row').text()).toContain('星海旅人')

  await w.get('.match-row').trigger('click')
  await flushPromises()

  expect(matchSeriesMetadata).toHaveBeenCalledWith(1, { source: 'bangumi', id: '12345' }, true, true)
  expect(w.find('.match-panel').exists()).toBe(false)
  expect(w.get('h2').text()).toBe('星海旅人')
  expect(w.get('.match-notice').text()).toContain('已完成匹配')
  expect(w.get('.match-notice').text()).toContain('科幻区')
  expect(w.emitted('metadata-changed')?.[0][0]).toMatchObject({
    id: 'series-1',
    seriesId: 1,
    title: '星海旅人',
    scraped: true,
  })
  await w.get('.match-notice button').trigger('click')
  expect(w.emitted('locate-category')?.[0]).toEqual([2])
})

it('3D 书模热区区分点击与拖动，点击封面翻开、书脊切视角、书签直读', async ({ onTestFinished }) => {
  detail.mockResolvedValueOnce({
    items: [{ id: 1, volume_no: 1, availability: 'available' }],
    gaps: { volumes: [] },
  })
  progress.mockResolvedValueOnce({
    1: { latest: { id: 1 }, volumes: [{ id: 1, page: 3, total: 10, finished: false }] },
  })
  const w = preview({ ...book, progress: 0.3 } as ShelfBookData)
  onTestFinished(() => w.unmount())
  await flushPromises()

  const stage = w.get('.stage')
  const front = w.get('[data-zone="front"]')
  const endpaper = w.get('[data-zone="endpaper"]')
  const model = w.get('.model')
  readerBook.mockResolvedValueOnce({ id: 1, total: 3, version: 'v1' })

  const ptr = (type: string, pointerId: number, clientX: number, clientY: number) =>
    Object.assign(new MouseEvent(type, { bubbles: true, button: 0, clientX, clientY }), {
      isPrimary: true,
      pointerId,
      pointerType: 'mouse',
    })

  // 小于 5px 视为点击封面 -> 翻开封面
  front.element.dispatchEvent(ptr('pointerdown', 1, 100, 100))
  stage.element.dispatchEvent(ptr('pointermove', 1, 102, 101))
  stage.element.dispatchEvent(ptr('pointerup', 1, 102, 101))
  await flushPromises()
  expect(model.classes()).toContain('is-open')

  // 大于等于 5px 视为拖动 -> 不触发翻面切换
  front.element.dispatchEvent(ptr('pointerdown', 2, 100, 100))
  stage.element.dispatchEvent(ptr('pointermove', 2, 120, 100))
  stage.element.dispatchEvent(ptr('pointerup', 2, 120, 100))
  await flushPromises()
  expect(model.classes()).toContain('is-open')

  // 翻开状态下点击扉页进入试读
  endpaper.element.dispatchEvent(ptr('pointerdown', 5, 110, 110))
  stage.element.dispatchEvent(ptr('pointerup', 5, 110, 110))
  await flushPromises()
  expect(w.find('.trial-panel').exists()).toBe(true)
  expect((w.vm as unknown as { back: () => boolean }).back()).toBe(true)
  await flushPromises()

  // 点击书脊 / 封底切换视角
  w.get('[data-zone="spine"]').element.dispatchEvent(ptr('pointerdown', 3, 50, 50))
  w.get('.stage').element.dispatchEvent(ptr('pointerup', 3, 50, 50))
  await flushPromises()
  expect(w.get('.model').classes()).not.toContain('is-open')
  expect(w.findAll('.controls .ctrl-btn').find(b => b.text() === '书脊')?.attributes('aria-pressed')).toBe('true')

  w.get('[data-zone="back"]').element.dispatchEvent(ptr('pointerdown', 6, 60, 60))
  w.get('.stage').element.dispatchEvent(ptr('pointerup', 6, 60, 60))
  await flushPromises()
  expect(w.findAll('.controls .ctrl-btn').find(b => b.text() === '封底')?.attributes('aria-pressed')).toBe('true')

  w.get('[data-zone="ribbon"]').element.dispatchEvent(ptr('pointerdown', 4, 80, 20))
  w.get('.stage').element.dispatchEvent(ptr('pointerup', 4, 80, 20))
  await flushPromises()
  expect(w.emitted('navigate')?.[0][0]).toEqual({ path: '/manga/reader', query: { id: '1' } })
})

it('initialAction=match 在加载完成后自动打开元数据匹配面板', async ({ onTestFinished }) => {
  detail.mockResolvedValueOnce({
    series: { id: 1, title: '星海', item_count: 1, authors: [] },
    items: [{ id: 1, volume_no: 1, availability: 'available' }],
    gaps: { volumes: [] },
  })
  progress.mockResolvedValueOnce({})
  searchMetadata.mockResolvedValueOnce({ candidates: [], errors: {} })

  const w = preview({ ...book, scraped: false } as ShelfBookData, false, { initialAction: 'match' })
  onTestFinished(() => w.unmount())
  await flushPromises()
  expect(w.find('.match-panel').exists()).toBe(true)
  expect(searchMetadata).toHaveBeenCalledWith('星海', 8, expect.any(AbortSignal))
})
