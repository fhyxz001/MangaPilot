import api from '@/api'

/** 手动记录系列状态，与阅读器自动保存的单卷进度独立。 */
export const readingStates = {
  none: '未标记',
  want: '想读',
  reading: '在读',
  read: '已读',
  paused: '暂停',
  dropped: '弃读',
  reread: '重读',
}
export interface Preference {
  status: keyof typeof readingStates
  favorite: boolean
  rating: number
  note: string
}
export interface ShelfEntry extends Preference {
  id: number
  title: string
  authors: string[]
  cover?: string
  reason: string
}
/** 阅读器按卷保留最后一次打开的位置。 */
export interface HistoryEntry {
  id: number
  created: number
  title: string
  cover?: string
  page: number
  total: number
  series: string
  available: boolean
  finished: boolean
  updated: number
}
const root = 'manga/social'
const quiet = { feedback: 'silent' as const }
export const social = {
  get: (id: number) => api.get<Preference>(`${root}/series/${id}`, quiet),
  save: (id: number, changes: Partial<Preference>) => api.put<Preference>(`${root}/series/${id}`, changes, quiet),
  list: (view: string, page: number, count: number) =>
    api.get<{ items: (ShelfEntry | HistoryEntry)[]; total: number; opds_enabled: boolean }>(`${root}/shelf`, {
      ...quiet,
      params: { view, page, count },
    }),
  clear: (entry?: HistoryEntry) =>
    entry
      ? api.delete(`${root}/history/${entry.id}`, { ...quiet, params: { created: entry.created } })
      : api.delete(`${root}/history`, { ...quiet, params: { confirm: true } }),
}
