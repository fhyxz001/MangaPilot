import api, { type ApiFeedbackMode } from '@/api'

export interface MangaSettings {
  library_dirs: string[]
  u115_archive_dir: string
  u115_restore_dir: string
  auto_scan_interval_minutes: number
  verify_zip_crc: boolean
  extract_covers: boolean
  preferred_sources: string[]
  bangumi_token: string
  auto_sync_comicinfo: boolean
  /** 轻小说根目录，漫画扫描会跳过。 */
  novel_dir: string
  /** 阅读状态、评分和读完进度回写开关；Bangumi 与元数据共用同一令牌。 */
  tracker_bangumi: boolean
  tracker_anilist: boolean
  anilist_token: string
  /** 每日完整备份。 */
  backup_enabled: boolean
  backup_hour: number
  backup_keep: number
  backup_covers: boolean
  backup_u115: boolean
  backup_u115_dir: string
  auto_ingest_enabled: boolean
  ingest_downloader: string
  ingest_target_tags: string[]
  ingest_done_tag: string
  downloader_path_prefix: string
  local_path_prefix: string
  ingest_library_dir: string
  /** 保种优先、标准化、仅索引 */
  storage_policy: 'seed' | 'standard' | 'original'
  ingest_mode: 'hardlink' | 'copy' | 'move'
  ingest_convert_cbz: boolean
  ingest_write_comicinfo: boolean
  ingest_auto_scrape: boolean
  ingest_folder_template: string
  ingest_file_template: string
  ingest_min_images: number
}

export interface ScanStatus {
  running: boolean
  started_at: number | null
  finished_at: number | null
  current_path: string
  failures?: Array<{ path: string; error: string }>
  total_discovered: number
  scanned: number
  skipped: number
  added: number
  updated: number
  corrupt: number
  duplicates: number
  missing: number
  error: string | null
}

export interface IngestStatus {
  running: boolean
  started_at: number | null
  finished_at: number | null
  current_name: string
  processed: number
  completed: number
  skipped: number
  failed: number
  error: string | null
}

export interface ScrapeStatus {
  running: boolean
  started_at: number | null
  finished_at: number | null
  total: number
  processed: number
  matched: number
  missed: number
  current_title: string
  error: string | null
  details: Array<Record<string, unknown>>
}

/** 看板按在库条目统计，日期为北京时间自然日。 */
export interface MangaDashboard extends MangaStats {
  /** 按首次建档时间倒序，区别于已有系列的最近更新。 */
  new_series?: MangaDashboard['recent_series']
  formats: { format: string; count: number; size: number }[]
  daily: { date: string; count: number }[]
  ranking: { id: number; title: string; cover_url: string | null; count: number; size: number }[]
  recent_series?: {
    id: number
    title: string
    cover_url: string | null
    status: string
    item_count: number
    updated_at: number
    created_at: number
  }[]
}

export interface MangaStats {
  series_count: number
  item_count: number
  corrupt_count: number
  duplicate_count: number
  missing_count: number
  comicinfo_count: number
  total_size: number
  ingest_completed: number
  scan: ScanStatus
  ingest: IngestStatus
  scrape: ScrapeStatus
}

export interface MangaSeries {
  id: number
  title: string
  title_zh?: string | null
  title_ja?: string | null
  title_en?: string | null
  aliases: string[]
  authors: string[]
  circles: string[]
  tags: string[]
  status: string
  publisher?: string | null
  year?: number | null
  summary?: string | null
  rating?: number | null
  language?: string | null
  cover_url?: string | null
  folder_path?: string | null
  metadata_source?: string | null
  metadata_id?: string | null
  metadata_locked: boolean
  metadata_updated_at?: number | null
  scrape_error?: string | null
  next_retry_at?: number | null
  item_count: number
  corrupt_count: number
  duplicate_count: number
  archived_count?: number
  total_size: number
  reading_status?: string
  favorite?: boolean
  social_status?: string
  has_updates?: boolean
  gap_count?: number
  last_read_at?: number | null
  bay_index?: number
  created_at: number
  updated_at: number
}

export interface ShelfFacets {
  bays: [number, number, number, number]
  unscraped: number
  reading: number
  completed: number
  unread: number
  favorite: number
  has_updates: number
  has_gaps: number
}

export interface SeriesVolumeSummary {
  id?: number
  cid?: string
  title?: string
  name?: string
  label?: string
  number?: number
  volume_no?: number | null
  chapter_no?: number | null
  number_label?: string | null
  kind?: string
  gap?: boolean
  disabled?: boolean
  issue?: string
  page?: number
  total?: number
  page_count?: number
  finished?: boolean
  progress?: number
  file_name?: string
  availability?: string
  is_corrupt?: boolean
  missing?: boolean
}

export interface ExploreMatchResult {
  comic_id: string
  matched_by: string
  series: MangaSeries
}

export interface ListSeriesParams {
  [key: string]: string | number | boolean | undefined
  page?: number
  count?: number
  q?: string
  ids?: string
  filter?: string
  category?: number | string
  rules?: string
  default_bay?: number
  with_facets?: boolean
  sort?: 'updated_at' | 'title' | 'created_at' | 'last_read' | 'favorite_at' | 'random' | (string & {})
}

/** 本地删除只接受索引编号。省略 token 时仅获取预览。 */
export interface LocalDeleteSelection {
  series_ids?: number[]
  item_ids?: number[]
}

/** 服务端按本地书库和实际文件身份生成的删除清单。 */
export interface LocalDeletePreview {
  token: string
  titles: string[]
  rows: { id: number; path: string; missing: boolean }[]
  paths: string[]
  count: number
}

export interface MangaItem {
  id: number
  series_id?: number | null
  title: string
  kind: string
  volume_no?: number | null
  chapter_no?: number | null
  number_label?: string | null
  file_path: string
  file_name: string
  file_format: string
  file_size: number
  page_count: number
  cover_url?: string | null
  is_corrupt: boolean
  corrupt_reason?: string | null
  is_duplicate: boolean
  duplicate_group?: string | null
  has_comicinfo: boolean
  comicinfo?: Record<string, unknown> | null
  missing: boolean
  availability: 'available' | 'missing' | 'pending_verify' | 'unreachable' | 'corrupt' | 'archived_115'
  resolution?: string | null
  translator?: string | null
  review_reason?: string | null
  manual_binding: boolean
  last_scanned_at: number
  updated_at: number
}

/** 多源搜索候选，来源与 ID 共同标识作品。 */
export interface MetadataCandidate {
  source: string
  /** 标题及别名匹配度（0 至 1）；低于服务端阈值时需人工核对。 */
  confidence?: number
  needs_review?: boolean
  cache_status?: 'hit' | 'stale'
  id: string
  title: string
  title_zh?: string | null
  title_ja?: string | null
  title_en?: string | null
  aliases: string[]
  authors: string[]
  circles: string[]
  tags: string[]
  status: string
  publisher?: string | null
  year?: number | null
  summary?: string | null
  rating?: number | null
  rating_rank?: number | null
  rating_total?: number | null
  volumes?: number | null
  chapters?: number | null
  cover_url?: string | null
  remote_cover_url?: string | null
  language?: string | null
  url?: string | null
}

/** 多源请求独立返回，不能让较快的低分结果挤掉高分结果。 */
export function compareMetadata(a: Pick<MetadataCandidate, 'source' | 'confidence'>, b: typeof a) {
  return (b.confidence ?? 0) - (a.confidence ?? 0) || Number(b.source === 'bangumi') - Number(a.source === 'bangumi')
}

/** MangaUpdates API 的十进制系列 ID 对应网页中的七位 base36 编号。 */
export function metadataPageId(source: string, id: string) {
  if (source === 'mangaupdates' && /^\d{1,11}$/.test(id)) return Number(id).toString(36).padStart(7, '0')
  return encodeURIComponent(id)
}

export interface DuplicateGroup {
  group: string
  reason: string
  items: MangaItem[]
}

export interface IngestCandidate {
  hash: string
  downloader?: string | null
  name: string
  size: number
  tags: string[]
  tag_match: boolean
  raw_path: string
  mapped_path: string
  path_exists: boolean
  ingest_status: string
  ingest_message?: string | null
  target_paths: string[]
}

export interface IngestRecord {
  id: number
  download_hash: string
  downloader?: string | null
  torrent_name: string
  stage?: string
  source_path: string
  series_id?: number | null
  target_paths: string[]
  status: string
  message?: string | null
  created_at: number
  updated_at: number
}

export const MANGA_STATUS_LABELS: Record<string, { label: string; color: string }> = {
  ongoing: { label: '连载中', color: 'primary' },
  completed: { label: '已完结', color: 'success' },
  hiatus: { label: '休刊', color: 'warning' },
  cancelled: { label: '停刊/腰斩', color: 'error' },
  unknown: { label: '未知', color: 'grey' },
}

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let idx = 0
  let val = bytes
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024
    idx += 1
  }
  return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`
}

/** 统一任务与历史快照。进度字段因任务种类而异。 */
export interface MangaTask {
  id: number
  status: string
  reading_status?: 'reading' | 'completed' | 'dropped'
  kind: string
  created_at: number
  error?: string | null
  progress?: Record<string, unknown> | null
}

export interface SeriesChange {
  id: number
  action: string
  created_at: number
  snapshot: Partial<MangaSeries>
}

export const availabilityLabels = {
  available: '可用',
  pending_verify: '待核验',
  unreachable: '暂不可达',
  missing: '已缺失',
  corrupt: '损坏文件',
  archived_115: '已归档115',
}

export const mangaApi = {
  listTasks: (page = 1) =>
    api.get<{ items: MangaTask[]; total: number }>('manga/tasks', { params: { page }, feedback: 'silent' }),
  controlTask: (id: number, action: string) => api.post(`manga/tasks/${id}/${action}`, {}, { feedback: 'all' }),
  maintain: (kind: 'duplicate' | 'cover') => api.post(`manga/tasks/${kind}`, {}, { feedback: 'all' }),
  review: (page: number, view: string) =>
    api.get<{ items: MangaItem[]; total: number }>('manga/review', { params: { page, view } }),
  restore: (id: number) => api.post(`manga/items/${id}/restore`, {}, { feedback: 'all' }),
  organize: (params: { item_ids?: number[]; source_id?: number; target_id?: number; title?: string }) =>
    api.post<{ series_id: number; count: number }>('manga/organize', params, { feedback: 'all' }),
  history: (id: number) => api.get<SeriesChange[]>(`manga/series/${id}/history`),
  restoreHistory: (id: number, version: number) =>
    api.post(`manga/series/${id}/history/${version}/restore`, {}, { feedback: 'all' }),
  getSettings: () => api.get<MangaSettings>('manga/settings'),
  saveSettings: (payload: MangaSettings) => api.put<MangaSettings>('manga/settings', payload, { feedback: 'all' }),
  getStats: () => api.get<MangaStats>('manga/stats', { feedback: 'silent' }),
  getDashboard: () => api.get<MangaDashboard>('manga/stats', { params: { dashboard: true }, feedback: 'silent' }),

  triggerScan: (opts: { roots?: string[]; force?: boolean } = {}) =>
    api.post<ScanStatus>('manga/scan', opts, { feedback: 'all' }),
  getScanStatus: () => api.get<ScanStatus>('manga/scan/status', { feedback: 'silent' }),
  purgeMissing: () => api.delete<{ removed: number }>('manga/missing', { feedback: 'all' }),

  listSeries: (params: ListSeriesParams, feedback?: ApiFeedbackMode) =>
    api.get<{ items: MangaSeries[]; total: number; page: number; count: number; facets?: ShelfFacets }>(
      'manga/series',
      {
        params,
        feedback,
      },
    ),
  volumesBatch: (ids: number[]) => {
    const unique = [...new Set(ids)]
    if (!unique.length)
      return Promise.resolve(
        {} as Record<
          string,
          { items?: SeriesVolumeSummary[]; gaps?: { volumes?: string[]; chapters?: string[] } } | SeriesVolumeSummary[]
        >,
      )
    return api.post<
      Record<
        string,
        { items?: SeriesVolumeSummary[]; gaps?: { volumes?: string[]; chapters?: string[] } } | SeriesVolumeSummary[]
      >
    >('manga/series/volumes-batch', { ids: unique }, { feedback: 'silent' })
  },
  getSeriesDetail: (id: number) =>
    api.get<{ series: MangaSeries; items: MangaItem[]; gaps: { volumes: string[]; chapters: string[] } }>(
      `manga/series/${id}`,
    ),
  updateSeries: (id: number, payload: Partial<MangaSeries> & { sync_comicinfo?: boolean }) =>
    api.put<{ series: MangaSeries; synced?: { ok: number; failed: number } }>(`manga/series/${id}`, payload, {
      feedback: 'all',
    }),
  deleteSeries: (id: number) => api.delete(`manga/series/${id}`, { feedback: 'all' }),
  previewLocalDelete: (selection: LocalDeleteSelection, files: boolean) =>
    api.post<LocalDeletePreview>('manga/local-delete', { ...selection, files }, { feedback: 'silent', timeout: 60000 }),
  confirmLocalDelete: (selection: LocalDeleteSelection, files: boolean, token: string) =>
    api.post<{ removed: number[]; pending: string[] }>(
      'manga/local-delete',
      { ...selection, files, token },
      { feedback: 'silent', timeout: 120000 },
    ),

  listItems: (params: Record<string, string | number | boolean | undefined>) =>
    api.get<{ items: MangaItem[]; total: number; page: number; count: number }>('manga/items', {
      params,
      feedback: 'silent',
    }),
  listDuplicates: () => api.get<DuplicateGroup[]>('manga/duplicates', { feedback: 'silent' }),

  readComicInfo: (itemId: number) =>
    api.get<{
      item_id: number
      file_name: string
      file_format: string
      has_comicinfo: boolean
      comicinfo: Record<string, unknown>
    }>(`manga/items/${itemId}/comicinfo`),
  writeComicInfo: (itemId: number, comicinfo: Record<string, unknown>) =>
    api.put<{ ok: boolean; message: string }>(`manga/items/${itemId}/comicinfo`, { comicinfo }, { feedback: 'all' }),
  convertItemToCbz: (itemId: number) =>
    api.post<{ dest: string; page_count: number }>(`manga/items/${itemId}/convert-cbz`, {}, { feedback: 'all' }),

  searchMetadata: (q: string, limit = 8, signal?: AbortSignal, sources?: string) =>
    api.get<{ candidates: MetadataCandidate[]; errors: Record<string, string> }>('manga/metadata/search', {
      params: { q, limit, sources },
      signal,
      timeout: 45000,
      feedback: 'silent',
    }),
  getBangumiSubject: (subjectId: string, signal?: AbortSignal) =>
    api.get<{ candidate: MetadataCandidate }>(`manga/metadata/subject/${encodeURIComponent(subjectId)}`, {
      signal,
      timeout: 45000,
      feedback: 'silent',
    }),
  matchSeriesMetadata: (
    seriesId: number,
    candidate: Pick<MetadataCandidate, 'source' | 'id'>,
    lock = true,
    syncComicInfo = true,
  ) =>
    api.post(
      `manga/series/${seriesId}/metadata/match`,
      { candidate, lock, sync_comicinfo: syncComicInfo },
      { feedback: 'all', timeout: 120000 },
    ),
  syncSeriesComicInfo: (seriesId: number) =>
    api.post<{ ok: number; failed: number; messages: string[] }>(
      `manga/series/${seriesId}/metadata/sync-comicinfo`,
      {},
      { feedback: 'all' },
    ),
  scrapeAll: (limit = 20, force = false, useAi = false) =>
    api.post<ScrapeStatus>('manga/metadata/scrape-all', { limit, force, use_ai: useAi }, { feedback: 'all' }),
  getScrapeStatus: () => api.get<ScrapeStatus>('manga/metadata/scrape/status', { feedback: 'silent' }),

  getIngestCandidates: () =>
    api.get<{ items: IngestCandidate[]; warning: string | null; status: IngestStatus }>('manga/ingest/candidates'),
  runIngest: (payload: {
    download_hash?: string
    source_path?: string
    torrent_name?: string
    force?: boolean
    create_copy?: boolean
  }) => api.post('manga/ingest/run', payload, { feedback: 'all' }),
  getIngestStatus: () => api.get<IngestStatus>('manga/ingest/status', { feedback: 'silent' }),
  getIngestRecords: (page = 1, count = 30) =>
    api.get<{ items: IngestRecord[]; total: number }>('manga/ingest/records', { params: { page, count } }),

  getSeriesRelations: (seriesId: number, options: { refresh?: boolean; includeVolumes?: boolean } = {}) =>
    api.get<SeriesRelationsResult>(`manga/series/${seriesId}/relations`, {
      params: {
        refresh: options.refresh ? true : undefined,
        include_volumes: options.includeVolumes ? true : undefined,
      },
      feedback: 'silent',
    }),
  getBangumiArchiveStatus: () => api.get<BangumiArchiveStatus>('manga/bangumi-archive/status', { feedback: 'silent' }),
  syncBangumiArchive: (localPath = '') =>
    api.post<MangaTask>('manga/bangumi-archive/sync', { local_path: localPath }, { feedback: 'all' }),
  clearBangumiArchive: () => api.delete<{ removed: boolean }>('manga/bangumi-archive', { feedback: 'all' }),
}

export type ExploreSource = 'kzz' | 'bangumi' | 'anilist'

export interface BangumiRelationItem {
  id: string
  type: number
  type_label: string
  relation: string
  is_volume_edition?: boolean
  name?: string
  name_cn?: string
  title: string
  cover_url?: string | null
  score?: number | null
  rank?: number | null
  date?: string
  url: string
  source: 'api' | 'archive'
  local_series_id?: number | null
  local_series_title?: string | null
  local_novel_series?: string | null
  explore_source?: ExploreSource | null
}

export interface SeriesRelationsResult {
  bound: boolean
  bangumi_id: string | null
  source: 'api' | 'archive' | null
  archive_available: boolean
  total: number
  volume_count: number
  items: BangumiRelationItem[]
}

export interface BangumiArchiveStatus {
  installed: boolean
  subject_count: number
  book_count: number
  relation_count: number
  imported_at: number | null
  release_tag: string
  source: string
  db_size: number
  task?: MangaTask | null
}

export interface ExploreComic {
  comic_id: string
  source?: ExploreSource
  title: string
  authors: string[]
  cover_url: string
  last_update: string
  score: number | null
  rank?: number | null
  status: string
  language: string
  source_url?: string
  from_archive?: boolean
}

export interface ExploreList {
  source?: ExploreSource
  items: ExploreComic[]
  total_pages: number
  current_page: number
  page: number
  from_archive?: boolean
}

export interface ExploreVolume {
  vol_id: string
  title: string
  file_count: number
  size_mobi_mb: number
  size_epub_mb: number
}

export interface ExploreCategoryItem {
  name: string
  count?: number | null
}

export interface ExploreRatingBucket {
  star: number
  percent: number
}

export interface ExploreRelationItem {
  id: string
  type?: number
  type_label?: string
  relation: string
  title: string
  cover_url?: string | null
  url?: string
  explore_source?: ExploreSource | null
}

export interface ExploreComicDetail {
  comic_id: string
  source?: ExploreSource
  book_id: string
  title: string
  alt_titles?: string[]
  badges?: string[]
  authors: string[]
  status: string
  region: string
  language: string
  last_publish?: string
  last_update?: string
  publisher?: string
  scanner?: string
  maintainer?: string
  subscribe_count?: number | null
  favorite_count?: number | null
  read_count?: number | null
  heat_score?: number | null
  categories: string[]
  category_items?: ExploreCategoryItem[]
  score: number | null
  rating_count?: number | null
  rating_distribution?: ExploreRatingBucket[]
  cover_url: string
  description: string
  volumes: ExploreVolume[]
  relations?: ExploreRelationItem[]
  source_url: string
}

export interface ExploreSettings {
  cookie: string
  cookie_configured: boolean
}

export interface ExploreListParams {
  source?: ExploreSource
  page?: number
  category?: string
  region?: string
  status?: string
  sort?: string
  lang?: string
  size?: string
  color?: boolean
  hd?: boolean
  year?: string
  book_cat?: string
}

export const exploreApi = {
  getSettings: () => api.get<ExploreSettings>('manga/explore/settings', { feedback: 'silent' }),
  saveSettings: (cookie: string) => api.put<ExploreSettings>('manga/explore/settings', { cookie }, { feedback: 'all' }),
  list: (params: ExploreListParams = {}) => api.get<ExploreList>('manga/explore/list', { params, feedback: 'silent' }),
  detail: (comicId: string, source: ExploreSource = 'kzz') =>
    api.get<ExploreComicDetail>(`manga/explore/detail/${encodeURIComponent(comicId)}`, {
      params: source !== 'kzz' ? { source } : undefined,
      feedback: 'silent',
    }),
  imageUrl: (url: string) => `/api/v1/manga/explore/image?url=${encodeURIComponent(url)}`,
  /** 复用或建立本地系列，保存追更规则并立即检查一次。 */
  follow: (
    comicId: string,
    options: { kind: 'volume' | 'chapter'; download: boolean },
    source: ExploreSource = 'kzz',
  ) =>
    api.post<{ series_id: number; created: boolean }>(
      `manga/explore/follow/${encodeURIComponent(comicId)}`,
      { ...options, source },
      {
        params: source !== 'kzz' ? { source } : undefined,
        feedback: 'silent',
        timeout: 60000,
      },
    ),
  match: (items: { comic_id: string; title: string; alt_titles?: string[]; authors?: string[] }[]) => {
    if (!items.length) return Promise.resolve({} as Record<string, ExploreMatchResult | null>)
    return api.post<Record<string, ExploreMatchResult | null>>('manga/explore/match', { items }, { feedback: 'silent' })
  },
}
