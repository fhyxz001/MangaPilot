import api from '@/api'
import type { ShelfFacets } from '@/api/manga'

export interface U115Status {
  connected: boolean
}

export interface U115QrResult {
  ticket: string
  content: string
}

export interface U115PollResult {
  status: number
  tip: string
}

export interface U115Folder {
  id: string
  name: string
}

export interface U115Book {
  id: number
  name: string
  size?: number | null
}

export interface U115Listing {
  folders: U115Folder[]
  books: U115Book[]
}

export interface U115TransferStart {
  task_id?: number
  running?: boolean
}

export interface U115ArchivePayload {
  series_id?: number
  item_ids?: number[]
  target_dir?: string
}

/** 远端原始编号不能转换为 JS 数字；reason 非空表示冲突或执行失败。 */
export interface U115RenameRow {
  id: string
  type: 'dir' | 'file'
  before: string
  after: string
  reason: string
}

/** 预览返回计划摘要，执行后返回逐项结果。 */
export interface U115RenameResult {
  token: string
  rows: U115RenameRow[]
  engine?: 'local' | 'ai'
}

export interface U115RestorePayload {
  cid: string
  item_id?: number
  name?: string
  target_dir?: string
}

export interface U115MangaDir {
  cid: string
  name: string
  path: string
}

export interface U115IndexConfig {
  dirs: U115MangaDir[]
  auto_enabled: boolean
  hour: number
  minute: number
  request_delay_ms: number
  max_depth: number
}

export interface U115IndexStatus extends U115IndexConfig {
  configured_dirs: U115MangaDir[]
  series_count: number
  book_count: number
  total_size: number
  last_sync_at: number | null
  last_sync_day: string
  last_sync_status: string
  last_sync_error: string | null
  last_sync_requests: number
  failures: Array<{ path?: string; cid?: string; error?: string }>
  running: boolean
  task_id?: number
  stage?: string
  processed?: number
  total?: number
  current_title?: string
  requests?: number
  series_found?: number
  error?: string | null
}

export interface U115IndexSeries {
  id: number
  cover_url?: string | null
  root_cid: string
  root_name: string
  folder_cid: string
  title: string
  raw_name: string
  path: string
  author: string
  year: number | null
  tags: string[]
  book_count: number
  picture_count: number
  total_size: number
  first_book_id: number | null
  first_book_cid: string
  bay_index?: number
  last_read_at?: number | null
  updated_at: number
  indexed_at: number
}

export interface U115IndexItem {
  id: number
  file_id: string
  cid: string
  name: string
  title: string
  kind: 'archive' | 'pictures'
  size: number
  modify_time: number | null
}

export interface U115IndexSeriesList {
  items: U115IndexSeries[]
  total: number
  page: number
  count: number
  facets?: ShelfFacets
}

export interface U115IndexSeriesListParams {
  q?: string
  root_cid?: string
  sort?: 'updated_at' | 'title' | 'created_at' | 'last_read' | 'random' | (string & {})
  page?: number
  count?: number
  ids?: string
  filter?: string
  category?: number | string
  rules?: string
  default_bay?: number
  with_facets?: boolean
}

export interface U115IndexVolumeSummary extends Partial<U115IndexItem> {
  label?: string
  number?: number
  volume_no?: number | null
  chapter_no?: number | null
  number_label?: string | null
  gap?: boolean
  disabled?: boolean
  issue?: string
  page?: number
  total?: number
  finished?: boolean
  progress?: number
}

export interface U115RecentEntry {
  id: number
  series_id?: number
  title: string
  series?: string | null
  root_name?: string
  cover_url?: string | null
  book_count?: number
  picture_count?: number
  author?: string
  path?: string
  folder_cid?: string
  cid?: string
  book_id?: number | null
  first_book_id?: number | null
  first_book_cid?: string
  page?: number
  total?: number
  finished?: boolean
  progress?: number
  updated?: number
  last_read_at?: number | null
  next_item_id?: number | null
  next_cid?: string
  next_title?: string | null
  bay_index?: number
}

export interface U115IndexSeriesDetail {
  series: U115IndexSeries
  items: U115IndexItem[]
}

const root = 'manga/115'
const quiet = { feedback: 'silent' as const, timeout: 45000 }

export const mangaU115Api = {
  status: () => api.get<U115Status>(`${root}/status`, quiet),
  qr: () => api.post<U115QrResult>(`${root}/qr`, {}, quiet),
  poll: (ticket: string) => api.post<U115PollResult>(`${root}/poll`, { ticket }, quiet),
  disconnect: () => api.post<Record<string, never>>(`${root}/disconnect`, {}, quiet),
  rename: (cid: string, token = '', ids: string[] = [], engine: 'local' | 'ai' = 'local', instruction = '') =>
    api.post<U115RenameResult>(
      `${root}/rename`,
      { cid, token, ids, engine, ...(instruction.trim() ? { instruction: instruction.trim() } : {}) },
      { ...quiet, timeout: 300000 },
    ),
  files: (cid = '0', refresh = false) =>
    api.get<U115Listing>(`${root}/files`, {
      ...quiet,
      params: { cid, refresh },
    }),
  archive: (payload: U115ArchivePayload) =>
    api.post<U115TransferStart>(`${root}/archive`, payload, { feedback: 'all', timeout: 60000 }),
  restore: (payload: U115RestorePayload) =>
    api.post<U115TransferStart>(`${root}/restore`, payload, { feedback: 'all', timeout: 60000 }),
  getIndexConfig: () => api.get<U115IndexConfig>(`${root}/index/config`, quiet),
  saveIndexConfig: (payload: U115IndexConfig) =>
    api.put<U115IndexConfig>(`${root}/index/config`, payload, { feedback: 'all', timeout: 30000 }),
  getIndexStatus: () => api.get<U115IndexStatus>(`${root}/index/status`, quiet),
  syncIndex: (rootCids?: string[]) =>
    api.post<U115TransferStart>(
      `${root}/index/sync`,
      { root_cids: rootCids?.length ? rootCids : null },
      { feedback: 'all', timeout: 30000 },
    ),
  listIndexSeries: (params?: U115IndexSeriesListParams) =>
    api.get<U115IndexSeriesList>(`${root}/index/series`, { ...quiet, params }),
  getIndexRecent: (limit = 24) =>
    api.get<U115RecentEntry[]>(`${root}/index/recent`, { ...quiet, params: { limit } }),
  indexVolumesBatch: (ids: number[]) => {
    const unique = [...new Set(ids)]
    if (!unique.length)
      return Promise.resolve(
        {} as Record<
          string,
          { items?: U115IndexVolumeSummary[]; gaps?: { volumes?: string[]; chapters?: string[] } } | U115IndexVolumeSummary[]
        >,
      )
    return api.post<
      Record<
        string,
        { items?: U115IndexVolumeSummary[]; gaps?: { volumes?: string[]; chapters?: string[] } } | U115IndexVolumeSummary[]
      >
    >(`${root}/index/volumes-batch`, { ids: unique }, quiet)
  },
  getIndexSeriesDetail: (seriesId: number) =>
    api.get<U115IndexSeriesDetail>(`${root}/index/series/${seriesId}`, quiet),
  scrapeIndexCover: (seriesId: number, candidate?: { source: string; id: string }, useAi = false) =>
    api.post<{ status: 'saved' | 'skipped' | 'missed'; cover_url: string | null }>(
      `${root}/index/series/${seriesId}/cover`,
      candidate ? { source: candidate.source, subject_id: String(candidate.id) } : { use_ai: useAi },
      { ...quiet, timeout: 120000 },
    ),
}
