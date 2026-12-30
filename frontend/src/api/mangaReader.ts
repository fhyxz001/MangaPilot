import api from '@/api'

/** 同一系列内可跳转的本地条目。 */
export interface ReaderPart {
  id: number
  title: string
}
/** 进度以单页为单位；跨端写入由服务端版本号仲裁。 */
export interface ReaderPosition {
  page: number
  revision: number
  finished: boolean
}
/** 目录按后端自然顺序排列，页号从 1 开始。 */
export interface ReaderBook extends ReaderPart, ReaderPosition {
  series: string | null
  series_id: number | null
  total: number
  version: string
  bookmarks: number[]
  parts: ReaderPart[]
}
/** 最近阅读记录，每个系列只显示一个条目。 */
export interface ReadingEntry extends ReaderPart {
  series: string | null
  total: number
  page: number
  updated: number
  cover: string | null
}

type SaveResult = { saved: true; revision: number } | ({ saved: false } & ReaderPosition)
const root = 'manga/reader'
const quiet = { feedback: 'silent' as const, timeout: 35000 }
export const readerApi = {
  book: (id: number) => api.get<ReaderBook>(`${root}/${id}`, quiet),
  recent: () => api.get<ReadingEntry[]>(`${root}/recent`, quiet),
  page: (book: ReaderBook, page: number) => `/api/v1/${root}/${book.id}/pages/${page}?v=${book.version}`,
  save: (id: number, position: ReaderPosition) => api.post<SaveResult>(`${root}/${id}/progress`, position, quiet),
  mark: (id: number, page: number, enabled: boolean) =>
    api.post<{ bookmarks: number[] }>(`${root}/${id}/bookmark`, { page, enabled }, quiet),
}
