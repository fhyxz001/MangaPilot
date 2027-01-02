import api from '@/api'

/** 书架上的一本轻小说，阅读状态属于当前用户。 */
export interface NovelBook {
  id: number
  title: string
  author: string
  series: string
  volume: number | null
  /** 相对轻小说目录的路径。 */
  file_path: string
  file_size: number
  chapters: number
  characters: number
  /** 无法读取的原因，正常时为空。 */
  error: string
  /** 手动修改过，重新扫描不会覆盖。 */
  locked: boolean
  cover_url: string | null
  percent: number
  finished: boolean
  chapter: number | null
  /** Unix 秒，从未打开时为空。 */
  last_read_at: number | null
}

/** 系列卡片信息，封面和作者取自首本可用的书。 */
export interface NovelSeries {
  name: string
  favorite: boolean
  volumes: number
  finished: number
  author: string
  cover_url: string | null
  characters: number
  broken: number
  last_read_at: number | null
}

export interface NovelSeriesDetail extends NovelSeries {
  books: NovelBook[]
  tags: string[]
  description: string
  publisher: string
}

export interface NovelScanStatus {
  running: boolean
  error: string
  scanned: number
  broken: number
  skipped_count: number
  skipped: { path: string; reason: string }[]
}

/** 章节和段落序号不受字号与窗口影响，百分比按字数换算。 */
export interface NovelPosition {
  chapter: number
  block: number
  percent: number
  finished: boolean
  revision: number
}

export interface NovelBookmark {
  id: number
  chapter: number
  block: number
  excerpt: string
  at: number
}

/** 阅读器打开一本书所需的结构，正文按章另取。 */
export interface NovelReaderBook {
  id: number
  title: string
  author: string
  series: string
  language: string
  version: string
  position: NovelPosition
  bookmarks: NovelBookmark[]
  chapters: { title: string; size: number }[]
  toc: { title: string; chapter: number; anchor: string; level: number }[]
  volumes: { id: number; title: string }[]
}

/** ordinal 是命中在本章内的次序，阅读器据此定位。 */
export interface NovelSearchHit {
  chapter: number
  title: string
  ordinal: number
  before: string
  match: string
  after: string
}

export type NovelState = '' | 'unread' | 'reading' | 'finished'
export type NovelSort = 'created' | 'title' | 'recent'
export type NovelEdit = Pick<NovelBook, 'title' | 'author' | 'series' | 'volume'>

const quiet = { feedback: 'silent' as const }

export const novelApi = {
  scan: () => api.post<NovelScanStatus>('novel/scan', {}),
  scanStatus: () => api.get<NovelScanStatus>('novel/scan/status', quiet),
  series: (params: { page: number; count: number; q: string; state: NovelState; favorite: boolean; sort: NovelSort }) =>
    api.get<{ total: number; items: NovelSeries[] }>('novel/series', { ...quiet, params }),
  detail: (name: string) => api.get<NovelSeriesDetail>('novel/series/detail', { ...quiet, params: { name } }),
  rename: (name: string, target: string) => api.post<{ name: string }>('novel/series/rename', { name, target }),
  favorite: (name: string, enabled: boolean) =>
    api.post<{ favorite: boolean }>('novel/series/favorite', { name, enabled }),
  recent: (limit = 12) => api.get<NovelBook[]>('novel/recent', { ...quiet, params: { limit } }),
  edit: (id: number, change: NovelEdit) => api.put<{ series: string }>(`novel/books/${id}`, change),
  finish: (id: number, finished: boolean) =>
    api.post<{ finished: boolean }>(`novel/books/${id}/finished`, { finished }),
  open: (id: number) => api.get<NovelReaderBook>(`novel/books/${id}`, { ...quiet, timeout: 60000 }),
  chapter: (id: number, chapter: number) =>
    api.get<{ html: string }>(`novel/books/${id}/chapters/${chapter}`, { ...quiet, timeout: 60000 }),
  search: (id: number, q: string) =>
    api.get<{ items: NovelSearchHit[]; truncated: boolean }>(`novel/books/${id}/search`, {
      ...quiet,
      params: { q },
      timeout: 60000,
    }),
  save: (id: number, position: NovelPosition) =>
    api.post<{ saved: true; revision: number } | ({ saved: false } & NovelPosition)>(
      `novel/books/${id}/progress`,
      position,
      { ...quiet, skipNavigationCancellation: true },
    ),
  addBookmark: (id: number, mark: Pick<NovelBookmark, 'chapter' | 'block' | 'excerpt'>) =>
    api.post<NovelBookmark[]>(`novel/books/${id}/bookmarks`, mark, quiet),
  removeBookmark: (id: number, bookmark: number) =>
    api.delete<NovelBookmark[]>(`novel/books/${id}/bookmarks/${bookmark}`, quiet),
  fileUrl: (id: number) => `/api/v1/novel/books/${id}/file`,
}

export function formatCharacters(count: number) {
  return count >= 10000 ? `${(count / 10000).toFixed(1)} 万字` : `${count} 字`
}

export function novelDetailRoute(series: string) {
  return { path: '/novel/detail', query: { name: series } }
}

export function novelReaderRoute(id: number, restart = false) {
  return { path: '/novel/reader', query: restart ? { id, restart: '1' } : { id } }
}

/** 选择下一本要读的书：先接着读最近打开的，再找已读完之后的第一本，最后从头开始。 */
export function nextNovel(books: NovelBook[]) {
  const readable = books.filter(book => !book.error)
  const current = readable
    .filter(book => book.last_read_at && !book.finished)
    .sort((a, b) => (b.last_read_at ?? 0) - (a.last_read_at ?? 0))[0]
  if (current) return { book: current, label: '继续阅读', restart: false }
  const last = readable.map(book => book.finished).lastIndexOf(true)
  const following = readable.slice(last + 1)[0] ?? readable.find(book => !book.finished)
  if (following) return { book: following, label: last < 0 ? '开始阅读' : '阅读下一卷', restart: false }
  return readable[0] ? { book: readable[0], label: '重新阅读', restart: true } : undefined
}
