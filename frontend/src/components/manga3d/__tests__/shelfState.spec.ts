import { beforeEach, expect, it } from 'vitest'
import type { Router } from 'vue-router'
import type { ShelfBookData } from '../types'
import { persist, positions, preferences, rememberReader, startAt, takeReturn } from '../shelfState'

beforeEach(() => {
  localStorage.clear()
  takeReturn()
})

it('默认打开展廊，保留本机保存的主题和画质', () => {
  localStorage.setItem('mp-room-v1', JSON.stringify({ mood: 'obsidian', quality: 'high', instant: true }))
  expect(preferences()).toMatchObject({
    mode: 'gallery',
    source: 'local',
    mood: 'obsidian',
    quality: 'high',
    instant: true,
  })
  localStorage.setItem('mp-room-v1', '{bad')
  expect(preferences()).toMatchObject({ mode: 'gallery', mood: 'alabaster', quality: 'standard' })
})

it('优先迁移书店照明并让各布局共用同一时段，保留独立木饰面', () => {
  localStorage.setItem('mp-room-v1', JSON.stringify({ lighting: 'afternoon', mood: 'obsidian', finish: 'ash' }))
  const prefs = preferences()
  expect(prefs.mood).toBe('afternoon')
  expect(prefs.decorated).toBe(true)
  prefs.decorated = false
  prefs.storeLight = 'night'
  expect(prefs.mood).toBe('obsidian')
  persist(prefs)
  expect(preferences()).toMatchObject({ storeLight: 'night', mood: 'obsidian', finish: 'ash', decorated: false })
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
