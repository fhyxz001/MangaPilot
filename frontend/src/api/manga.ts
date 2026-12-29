import api from '@/api'

export interface MangaSettings {
  library_dirs: string[]
  auto_scan_interval_minutes: number
  verify_zip_crc: boolean
  extract_covers: boolean
  preferred_sources: string[]
  bangumi_token: string
  auto_sync_comicinfo: boolean
  auto_ingest_enabled: boolean
  ingest_downloader: string
  ingest_target_tags: string[]
  ingest_done_tag: string
  downloader_path_prefix: string
  local_path_prefix: string
  ingest_library_dir: string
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
  item_count: number
  corrupt_count: number
  duplicate_count: number
  total_size: number
  created_at: number
  updated_at: number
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
  last_scanned_at: number
  updated_at: number
}

export interface MetadataCandidate {
  source: string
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

export const mangaApi = {
  getSettings: () => api.get<MangaSettings>('manga/settings'),
  saveSettings: (payload: MangaSettings) => api.put<MangaSettings>('manga/settings', payload, { feedback: 'all' }),
  getStats: () => api.get<MangaStats>('manga/stats', { feedback: 'silent' }),

  triggerScan: (opts: { roots?: string[]; force?: boolean } = {}) =>
    api.post<ScanStatus>('manga/scan', opts, { feedback: 'all' }),
  getScanStatus: () => api.get<ScanStatus>('manga/scan/status', { feedback: 'silent' }),
  purgeMissing: () => api.delete<{ removed: number }>('manga/missing', { feedback: 'all' }),

  listSeries: (params: Record<string, string | number | boolean | undefined>) =>
    api.get<{ items: MangaSeries[]; total: number; page: number; count: number }>('manga/series', { params }),
  getSeriesDetail: (id: number) =>
    api.get<{ series: MangaSeries; items: MangaItem[] }>(`manga/series/${id}`),
  updateSeries: (id: number, payload: Partial<MangaSeries> & { sync_comicinfo?: boolean }) =>
    api.put<{ series: MangaSeries; synced?: { ok: number; failed: number } }>(`manga/series/${id}`, payload, {
      feedback: 'all',
    }),
  deleteSeries: (id: number) => api.delete(`manga/series/${id}`, { feedback: 'all' }),

  listItems: (params: Record<string, string | number | boolean | undefined>) =>
    api.get<{ items: MangaItem[]; total: number; page: number; count: number }>('manga/items', { params }),
  listDuplicates: () => api.get<DuplicateGroup[]>('manga/duplicates'),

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

  searchMetadata: (q: string, limit = 8) =>
    api.get<{ candidates: MetadataCandidate[]; errors: Record<string, string> }>('manga/metadata/search', {
      params: { q, limit },
    }),
  getBangumiSubject: (subjectId: string) =>
    api.get<{ candidate: MetadataCandidate }>(`manga/metadata/subject/${encodeURIComponent(subjectId)}`),
  matchSeriesMetadata: (seriesId: number, candidate: MetadataCandidate, lock = true, syncComicInfo = true) =>
    api.post(
      `manga/series/${seriesId}/metadata/match`,
      { candidate, lock, sync_comicinfo: syncComicInfo },
      { feedback: 'all' },
    ),
  syncSeriesComicInfo: (seriesId: number) =>
    api.post<{ ok: number; failed: number; messages: string[] }>(
      `manga/series/${seriesId}/metadata/sync-comicinfo`,
      {},
      { feedback: 'all' },
    ),
  scrapeAll: (limit = 20, force = false) =>
    api.post<ScrapeStatus>(
      'manga/metadata/scrape-all',
      { limit, force },
      { feedback: 'all' },
    ),
  getScrapeStatus: () => api.get<ScrapeStatus>('manga/metadata/scrape/status', { feedback: 'silent' }),

  getIngestCandidates: () =>
    api.get<{ items: IngestCandidate[]; warning: string | null; status: IngestStatus }>('manga/ingest/candidates'),
  runIngest: (payload: { download_hash?: string; source_path?: string; torrent_name?: string; force?: boolean }) =>
    api.post('manga/ingest/run', payload, { feedback: 'all' }),
  getIngestStatus: () => api.get<IngestStatus>('manga/ingest/status', { feedback: 'silent' }),
  getIngestRecords: (page = 1, count = 30) =>
    api.get<{ items: IngestRecord[]; total: number }>('manga/ingest/records', { params: { page, count } }),
}

export interface ExploreComic {
  comic_id: string
  title: string
  authors: string[]
  cover_url: string
  last_update: string
  score: number | null
  status: string
  language: string
}

export interface ExploreList {
  items: ExploreComic[]
  total_pages: number
  current_page: number
  page: number
}

export interface ExploreVolume {
  vol_id: string
  title: string
  file_count: number
  size_mobi_mb: number
  size_epub_mb: number
}

export interface ExploreComicDetail {
  comic_id: string
  book_id: string
  title: string
  authors: string[]
  status: string
  region: string
  language: string
  categories: string[]
  score: number | null
  cover_url: string
  description: string
  volumes: ExploreVolume[]
  source_url: string
}

export interface ExploreSettings {
  cookie: string
  cookie_configured: boolean
}

export interface ExploreListParams {
  page?: number
  category?: string
  region?: string
  status?: string
  sort?: string
  lang?: string
  size?: string
  color?: boolean
  hd?: boolean
}

export const exploreApi = {
  getSettings: () => api.get<ExploreSettings>('manga/explore/settings', { feedback: 'silent' }),
  saveSettings: (cookie: string) =>
    api.put<ExploreSettings>('manga/explore/settings', { cookie }, { feedback: 'all' }),
  list: (params: ExploreListParams = {}) =>
    api.get<ExploreList>('manga/explore/list', { params, feedback: 'silent' }),
  detail: (comicId: string) =>
    api.get<ExploreComicDetail>(`manga/explore/detail/${encodeURIComponent(comicId)}`, { feedback: 'silent' }),
  imageUrl: (url: string) => `/api/v1/manga/explore/image?url=${encodeURIComponent(url)}`,
}
