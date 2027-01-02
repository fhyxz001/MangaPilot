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
  series_id?: number | null
  total: number
  page: number
  updated: number
  cover: string | null
  finished?: boolean
  finished_count?: number
  readable_count?: number
  progress?: number
  next_item_id?: number | null
  next_title?: string | null
}

/** 当前用户在可读卷上的真实进度，更新时间为 Unix 秒。 */
export interface VolumeProgress {
  id: number
  page: number
  total: number
  finished: boolean
  updated: number
}
/** 按最近阅读时间倒序；没有任何有效记录的系列不返回。 */
export interface SeriesProgress {
  latest: VolumeProgress
  volumes: VolumeProgress[]
  finished_count: number
  readable_count: number
}

/** 普通本地书库省略来源；同人志和 115 使用各自独立的接口。 */
export interface ReaderSource {
  source?: '115' | 'doujin'
  cid?: string
}

type SaveResult = { saved: true; revision: number } | ({ saved: false } & ReaderPosition)
const localRoot = 'manga/reader'
const cloudRoot = 'manga/115/reader'
const quiet = { feedback: 'silent' as const, timeout: 35000 }

function resolveRoot(cloud?: ReaderSource) {
  if (cloud?.source === 'doujin') return 'doujin/reader'
  return cloud?.source === '115' && cloud.cid ? cloudRoot : localRoot
}

function resolveParams(cloud?: ReaderSource) {
  return cloud?.source === '115' && cloud.cid ? { cid: cloud.cid } : undefined
}

export const readerApi = {
  book: (id: number, cloud?: ReaderSource) =>
    api.get<ReaderBook>(`${resolveRoot(cloud)}/${id}`, {
      ...quiet,
      params: resolveParams(cloud),
    }),
  recent: (params?: { limit?: number; include_next?: boolean }) =>
    api.get<ReadingEntry[]>(`${localRoot}/recent`, params ? { ...quiet, params } : quiet),
  progress: (seriesIds: number[]): Promise<Record<number, SeriesProgress>> => {
    const ids = [...new Set(seriesIds)]
    if (!ids.length) return Promise.resolve({})
    return api.get<Record<number, SeriesProgress>>(`${localRoot}/progress`, {
      ...quiet,
      params: { ids: ids.join(',') },
    })
  },
  page: (book: ReaderBook, page: number, cloud?: ReaderSource) => {
    const query = new URLSearchParams({ v: book.version })
    if (cloud?.source === '115' && cloud.cid) query.set('cid', cloud.cid)
    return `/api/v1/${resolveRoot(cloud)}/${book.id}/pages/${page}?${query.toString()}`
  },
  save: (id: number, position: ReaderPosition, cloud?: ReaderSource) =>
    api.post<SaveResult>(`${resolveRoot(cloud)}/${id}/progress`, position, {
      ...quiet,
      params: resolveParams(cloud),
    }),
  mark: (id: number, page: number, enabled: boolean, cloud?: ReaderSource) =>
    api.post<{ bookmarks: number[] }>(
      `${resolveRoot(cloud)}/${id}/bookmark`,
      { page, enabled },
      {
        ...quiet,
        params: resolveParams(cloud),
      },
    ),
}
