import api from '@/api'

export interface SuwayomiSettings {
  enabled: boolean
  base_url: string
  auth_mode: 'none' | 'basic' | 'bearer'
  username: string
  password_configured: boolean
  token_configured: boolean
  timeout: number
}

export interface SuwayomiSettingsPayload {
  enabled: boolean
  base_url: string
  auth_mode: 'none' | 'basic' | 'bearer'
  username: string
  password: string
  token: string
  timeout: number
}

export interface SuwayomiSource {
  id: string
  name: string
  lang: string
  icon_url?: string | null
  is_nsfw: boolean
  supports_latest: boolean
}

export interface SuwayomiManga {
  id: number
  title: string
  artist?: string | null
  author?: string | null
  description?: string
  genre?: string[]
  status?: string
  in_library: boolean
  source_id: string
  source_name?: string | null
  source_lang?: string | null
  thumbnail_url?: string | null
  real_url?: string | null
  unread_count: number
  download_count: number
  chapter_count: number
}

export interface SuwayomiChapter {
  id: number
  manga_id: number
  name: string
  chapter_number?: number | null
  scanlator?: string | null
  upload_date?: string | number | null
  page_count: number
  is_read: boolean
  is_bookmarked: boolean
  is_downloaded: boolean
  last_page_read: number
  real_url?: string | null
}

export interface SuwayomiCategory {
  id: number
  name: string
  order: number
  default: boolean
}

export interface SuwayomiDownloadItem {
  chapter_id: number
  chapter_name: string
  chapter_number?: number | null
  manga_id: number
  manga_title: string
  state: string
  progress: number
  tries: number
}

export interface SuwayomiDownloadStatus {
  state: string
  queue: SuwayomiDownloadItem[]
}

export interface ApiResp<T> {
  success: boolean
  message?: string
  data: T
}

export const mangaSuwayomiApi = {
  getSettings: () => api.get<never, ApiResp<SuwayomiSettings>>('manga/suwayomi/settings'),
  saveSettings: (payload: SuwayomiSettingsPayload) =>
    api.put<never, ApiResp<SuwayomiSettings>>('manga/suwayomi/settings', payload),
  testConnection: (payload?: SuwayomiSettingsPayload) =>
    api.post<never, ApiResp<Record<string, any>>>('manga/suwayomi/test', payload),
  listSources: () => api.get<never, ApiResp<SuwayomiSource[]>>('manga/suwayomi/sources'),
  search: (params: { source_id: string; q?: string; page?: number; mode?: 'search' | 'popular' | 'latest' }) =>
    api.get<never, ApiResp<{ items: SuwayomiManga[]; has_next_page: boolean; page: number }>>('manga/suwayomi/search', {
      params,
    }),
  listLibrary: (category_id?: number | null) =>
    api.get<never, ApiResp<{ categories: SuwayomiCategory[]; items: SuwayomiManga[] }>>('manga/suwayomi/library', {
      params: category_id != null ? { category_id } : undefined,
    }),
  updateLibrary: (category_id?: number | null) =>
    api.post<never, ApiResp<{ is_running: boolean }>>('manga/suwayomi/library/update', {
      category_id: category_id ?? null,
    }),
  getManga: (mangaId: number, refresh = false) =>
    api.get<never, ApiResp<{ manga: SuwayomiManga; chapters: SuwayomiChapter[] }>>(`manga/suwayomi/manga/${mangaId}`, {
      params: { refresh },
    }),
  toggleLibrary: (mangaId: number, in_library: boolean) =>
    api.post<never, ApiResp<{ id: number; title: string; in_library: boolean }>>(
      `manga/suwayomi/manga/${mangaId}/library`,
      { in_library },
    ),
  getChapterPages: (chapterId: number) =>
    api.get<never, ApiResp<{ chapter_id: number; page_count: number; pages: { index: number; url: string }[] }>>(
      `manga/suwayomi/chapters/${chapterId}/pages`,
    ),
  updateProgress: (
    chapterId: number,
    payload: { is_read?: boolean; last_page_read?: number; is_bookmarked?: boolean },
  ) =>
    api.post<never, ApiResp<{ id: number; is_read: boolean; last_page_read: number; is_bookmarked: boolean }>>(
      `manga/suwayomi/chapters/${chapterId}/progress`,
      payload,
    ),
  getDownloads: () => api.get<never, ApiResp<SuwayomiDownloadStatus>>('manga/suwayomi/downloads'),
  enqueueDownloads: (chapter_ids: number[]) =>
    api.post<never, ApiResp<{ state: string; enqueued: number }>>('manga/suwayomi/downloads/enqueue', { chapter_ids }),
  controlDownloads: (action: 'start' | 'stop' | 'clear') =>
    api.post<never, ApiResp<SuwayomiDownloadStatus>>('manga/suwayomi/downloads/control', { action }),
}
