import type { Router } from 'vue-router'
import type { StoreView } from './modernBookstore/interaction'
import type { ShelfBookData, ShelfLayoutMode, ShelfSource, StageMood } from './types'

export type ShelfMode = ShelfLayoutMode | 'modern-bookstore'
export type Quality = 'low' | 'standard' | 'high'
/** 沿用旧书店的偏好键，所有全屏布局共享同一套光照和木饰面。 */
export type StoreLight = 'day' | 'afternoon' | 'night'
export type StoreFinish = 'oak' | 'walnut' | 'ash'
const moods: Record<StoreLight, StageMood> = { day: 'alabaster', afternoon: 'afternoon', night: 'obsidian' }
/** 浏览位置保留在内存中，不将搜索词、作者和阅读轨迹写入持久存储。 */
export interface Position {
  page: number
  query: string
  author: string
  sort: 'updated' | 'title'
  focusId: string
  modernView?: { id: string; view: StoreView }
}
export const positions = new Map<ShelfSource, Position>()
export function startAt(source: ShelfSource): Position {
  return { page: 1, query: '', author: '', sort: source === 'doujin' ? 'title' : 'updated', focusId: '' }
}

// 阅读器独占布局。只有从该次阅读返回原始历史项时才恢复书架，不干预其他跳转。
let returnTo: { path: string; position: unknown; source: ShelfSource; mode: ShelfMode } | undefined
export function rememberReader(router: Router, source: ShelfSource, mode: ShelfMode) {
  const origin = { path: router.currentRoute.value.fullPath, position: window.history.state?.position, source, mode }
  const off = router.afterEach((to, from, failure) => {
    if (!failure && to.path === '/manga/reader') return
    off()
    if (
      !failure &&
      from.path === '/manga/reader' &&
      to.fullPath === origin.path &&
      window.history.state?.position === origin.position
    )
      returnTo = origin
  })
  return off
}
export function takeReturn() {
  const value = returnTo
  returnTo = undefined
  return value
}

const modes = ['gallery', 'spine', 'arc', 'modern-bookstore'] as const
const sources = ['local', '115', 'doujin'] as const
export function preferences() {
  let mode: ShelfMode = 'gallery',
    source: ShelfSource = 'local',
    mood: StageMood = window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'obsidian' : 'alabaster',
    quality: Quality = 'standard',
    instant = false
  let pins: ShelfBookData[] = []
  let lighting: StoreLight | undefined
  let finish: StoreFinish | undefined
  let decorated = true
  try {
    const savedMode = localStorage.getItem('mp-3d-layout-mode')
    mode =
      savedMode === 'bookstore' || savedMode === 'featured'
        ? 'modern-bookstore'
        : (modes.find(m => m === savedMode) ?? mode)
    source = sources.find(s => s === localStorage.getItem('mp-3d-source')) ?? source
    const saved = JSON.parse(localStorage.getItem('mp-room-v1') || '{}')
    if (saved.mood === 'obsidian' || saved.mood === 'alabaster' || saved.mood === 'afternoon') mood = saved.mood
    if (['day', 'afternoon', 'night'].includes(saved.lighting)) lighting = saved.lighting
    if (['oak', 'walnut', 'ash'].includes(saved.finish)) finish = saved.finish
    if (['low', 'standard', 'high'].includes(saved.quality)) quality = saved.quality
    instant = saved.instant === true
    decorated = saved.decorated !== false
    if (Array.isArray(saved.pins))
      pins = saved.pins.filter(
        (book: ShelfBookData) =>
          book &&
          sources.includes(book.source!) &&
          typeof book.id === 'string' &&
          typeof book.title === 'string' &&
          Number.isSafeInteger(book.seriesId),
      )
  } catch {
    /* 隐私模式或旧缓存不阻止浏览 */
  }
  const storeLight: StoreLight =
    lighting ?? (mood === 'obsidian' ? 'night' : mood === 'afternoon' ? 'afternoon' : 'day')
  finish ??= storeLight === 'night' ? 'walnut' : 'oak'
  return {
    mode,
    source,
    quality,
    instant,
    pins,
    storeLight,
    decorated,
    finish,
    get mood() {
      return moods[this.storeLight]
    },
  }
}
export function persist(prefs: ReturnType<typeof preferences>, fixedSource = false) {
  try {
    localStorage.setItem('mp-3d-layout-mode', prefs.mode)
    if (!fixedSource) localStorage.setItem('mp-3d-source', prefs.source)
    // 只保留展示必需的书目信息，避免缓存签名链接、路径、阅读进度。
    const pins = prefs.pins.map(book => ({
      ...book,
      summary: '',
      progress: undefined,
      coverUrl: book.coverUrl?.startsWith('/api/') && !book.coverUrl.includes('?') ? book.coverUrl : null,
    }))
    localStorage.setItem(
      'mp-room-v1',
      JSON.stringify({
        mood: prefs.mood,
        quality: prefs.quality,
        instant: prefs.instant,
        pins,
        lighting: prefs.storeLight,
        decorated: prefs.decorated,
        finish: prefs.finish,
      }),
    )
    return true
  } catch {
    return false
  }
}
