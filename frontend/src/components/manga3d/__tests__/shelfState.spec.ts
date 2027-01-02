import { afterEach, beforeEach, expect, it } from 'vitest'
import type { Router } from 'vue-router'
import { classifyLeftBay, DEFAULT_BAY_CONFIG, LEFT_BAY_LABELS, parseBayRules } from '../classification'
import type { ShelfBookData } from '../types'
import { persist, positions, preferences, rememberReader, resolveQuality, startAt, takeReturn } from '../shelfState'

const originalHardwareConcurrency = Object.getOwnPropertyDescriptor(navigator, 'hardwareConcurrency')
const originalDeviceMemory = Object.getOwnPropertyDescriptor(navigator, 'deviceMemory')
const originalDpr = Object.getOwnPropertyDescriptor(window, 'devicePixelRatio')

function mockDevice(cores?: number, memory?: number, dpr = 1) {
  Object.defineProperty(navigator, 'hardwareConcurrency', { configurable: true, value: cores })
  Object.defineProperty(navigator, 'deviceMemory', { configurable: true, value: memory })
  Object.defineProperty(window, 'devicePixelRatio', { configurable: true, value: dpr })
}

beforeEach(() => {
  localStorage.clear()
  takeReturn()
})

afterEach(() => {
  if (originalHardwareConcurrency) Object.defineProperty(navigator, 'hardwareConcurrency', originalHardwareConcurrency)
  if (originalDeviceMemory) Object.defineProperty(navigator, 'deviceMemory', originalDeviceMemory)
  else delete (navigator as Navigator & { deviceMemory?: number }).deviceMemory
  if (originalDpr) Object.defineProperty(window, 'devicePixelRatio', originalDpr)
})

it('默认打开展廊，保留画质与即时切换偏好，损坏配置回退到标准画质', () => {
  localStorage.setItem('mp-room-v1', JSON.stringify({ mood: 'obsidian', quality: 'high', instant: true }))
  expect(preferences()).toMatchObject({
    mode: 'gallery',
    source: 'local',
    mood: 'obsidian',
    quality: 'high',
    instant: true,
  })
  localStorage.setItem('mp-room-v1', '{bad')
  expect(preferences()).toMatchObject({ mode: 'gallery', mood: 'obsidian', quality: 'standard', instant: false })
})

it('读取旧照明与木饰面偏好后统一使用夜间钢架，保存时更新旧偏好', () => {
  localStorage.setItem('mp-room-v1', JSON.stringify({ lighting: 'afternoon', mood: 'alabaster', finish: 'ash' }))
  const prefs = preferences()
  expect(prefs).toMatchObject({ storeLight: 'night', mood: 'obsidian', finish: 'steel' })
  expect(persist(prefs)).toBe(true)
  expect(JSON.parse(localStorage.getItem('mp-room-v1')!)).toMatchObject({
    lighting: 'night',
    mood: 'obsidian',
    finish: 'steel',
  })
})

it.each([
  ['room', 'gallery'],
  ['bookstore', 'modern-bookstore'],
  ['featured', 'modern-bookstore'],
  ['modern-bookstore', 'modern-bookstore'],
])('恢复模式 %s 到 %s', (saved, current) => {
  localStorage.setItem('mp-3d-layout-mode', saved)
  expect(preferences().mode).toBe(current)
})

it('精选只缓存可展示书目，不写入摘要、进度和带参数的图片地址', () => {
  const book = {
    id: 'series-1',
    seriesId: 1,
    source: 'local',
    title: '星海',
    summary: '私有摘要',
    progress: 0.5,
    coverUrl: '/api/v1/cover/1?token=secret',
  } as ShelfBookData
  const prefs = preferences()
  prefs.pins = [{ ...book, coverUrl: '/api/v1/cover/1' }, book]
  persist(prefs)
  const saved = JSON.parse(localStorage.getItem('mp-room-v1') || '{}')
  expect(saved.pins.map((item: ShelfBookData) => item.coverUrl)).toEqual(['/api/v1/cover/1', null])
  expect(saved.pins[0].summary).toBe('')
  expect(saved.pins[0]).not.toHaveProperty('progress')
})

it('浏览位置按来源隔离，返回普通书架后仍保留原页和焦点', () => {
  positions.set('local', { ...startAt('local'), page: 3, focusId: 'series-51' })
  expect(startAt('115')).toMatchObject({ page: 1, sort: 'updated', focusId: '' })
  expect(positions.get('local')).toMatchObject({ page: 3, focusId: 'series-51' })
})

it('仅从本次阅读返回原始路由时恢复书架', () => {
  const callbacks: ((
    to: { path: string; fullPath: string },
    from: { path: string; fullPath: string },
    failure?: Error,
  ) => void)[] = []
  const router = {
    currentRoute: { value: { fullPath: '/manga' } },
    afterEach: (callback: (typeof callbacks)[number]) => {
      callbacks.push(callback)
      return () => {}
    },
  } as unknown as Router
  rememberReader(router, 'local', 'modern-bookstore')
  callbacks[0]({ path: '/manga/reader', fullPath: '/manga/reader?id=1' }, { path: '/manga', fullPath: '/manga' })
  expect(takeReturn()).toBeUndefined()
  callbacks[0]({ path: '/manga', fullPath: '/manga' }, { path: '/manga/reader', fullPath: '/manga/reader?id=1' })
  expect(takeReturn()).toMatchObject({ path: '/manga', source: 'local', mode: 'modern-bookstore' })
  expect(takeReturn()).toBeUndefined()
})

it('resolveQuality 保留显式档位并按硬件信息解析 auto', () => {
  expect(resolveQuality('low')).toBe('low')
  expect(resolveQuality('standard')).toBe('standard')
  expect(resolveQuality('high')).toBe('high')
  mockDevice(2, 8, 1)
  expect(resolveQuality('auto')).toBe('low')
  mockDevice(8, 2, 2)
  expect(resolveQuality('auto')).toBe('low')
  mockDevice(4, 4, 1)
  expect(resolveQuality('auto')).toBe('standard')
  mockDevice(8, 8, 2)
  expect(resolveQuality('auto')).toBe('high')
})

it('持久化并校验 motion、sensitivity、autoHide、featuredMode 与 bayConfig', () => {
  localStorage.setItem(
    'mp-room-v1',
    JSON.stringify({
      quality: 'auto',
      motion: 'reduced',
      sensitivity: 5,
      autoHide: false,
      featuredMode: 'pins',
      bayConfig: {
        labels: ['自定义', '', '心理', '奇幻'],
        rules: ['', 'ecchi', 'mystery', 'fantasy'],
        defaultBay: 3,
      },
    }),
  )
  const prefs = preferences()
  expect(prefs).toMatchObject({
    quality: 'auto',
    motion: 'reduced',
    sensitivity: 2,
    autoHide: false,
    featuredMode: 'pins',
    bayConfig: {
      labels: ['自定义', LEFT_BAY_LABELS[1], '心理', '奇幻'],
      rules: ['', 'ecchi', 'mystery', 'fantasy'],
      defaultBay: 3,
    },
  })
  prefs.sensitivity = 0.1
  persist(prefs)
  expect(preferences().sensitivity).toBe(0.5)

  localStorage.setItem(
    'mp-room-v1',
    JSON.stringify({
      motion: 'invalid',
      featuredMode: 'invalid',
      bayConfig: { labels: ['only-one'], rules: ['bad'], defaultBay: 9 },
    }),
  )
  expect(preferences()).toMatchObject({
    motion: 'full',
    sensitivity: 1,
    autoHide: true,
    featuredMode: 'continue',
    bayConfig: DEFAULT_BAY_CONFIG,
  })
})

it('classifyLeftBay 按标签高权重分类，尊重 bayIndex，零分严格回落到 defaultBay', () => {
  const book = (overrides: Partial<ShelfBookData>): ShelfBookData =>
    ({
      id: 'series-1',
      seriesId: 1,
      title: '无特征标题',
      volumeLabel: '1 卷',
      volumeNumber: '01',
      author: '作者',
      publisher: '出版社',
      summary: '',
      accent: '#000',
      secondaryAccent: '#fff',
      bgPrimary: '#111',
      bgSecondary: '#222',
      artKind: 'eclipse',
      ...overrides,
    }) as ShelfBookData

  expect(parseBayRules(['恋爱，日常', '', 'Mystery;Thriller', 'fantasy'])).toEqual([
    ['恋爱', '日常'],
    [],
    ['mystery', 'thriller'],
    ['fantasy'],
  ])
  // 后端 bayIndex 合法时优先
  expect(classifyLeftBay(book({ bayIndex: 2, tags: ['恋爱'] }), undefined, 0)).toBe(2)
  // 非法 bayIndex 忽略
  expect(classifyLeftBay(book({ bayIndex: 9, tags: ['奇幻'] }), undefined, 0)).toBe(3)
  // 标签权重 3 高于标题权重 1（即使标题命中 2 次心理/悬疑）
  expect(classifyLeftBay(book({ title: '心理悬疑事件', tags: ['恋爱'] }), undefined, 0)).toBe(0)
  // 无匹配时严格回落至 clamped defaultBay
  expect(classifyLeftBay(book({}), undefined, 2)).toBe(2)
  expect(classifyLeftBay(book({}), undefined, 9)).toBe(3)
  expect(classifyLeftBay(book({}), undefined, -1)).toBe(0)
  // 空规则数组不命中任何关键词，严格回落至 defaultBay
  expect(classifyLeftBay(book({ tags: ['奇幻'] }), ['', '', '', ''], 1)).toBe(1)
})
