import api from '@/api'
import type { MangaItem, ScanStatus } from '@/api/manga'

/** 独立容器使用与主库相同的内部目录和响应格式，所有客户端请求必须走专用前缀。 */
export const doujinApi = {
  scan: () => api.post<ScanStatus>('doujin/scan', {}),
  status: () => api.get<ScanStatus>('doujin/scan/status', { feedback: 'silent' }),
  listItems: (page: number) =>
    api.get<{ items: MangaItem[]; total: number }>('doujin/items', { params: { page, count: 200, missing: false } }),
}

/** 缺图或非预期路径使用书架默认封面，避免同名主库封面串入。 */
export function doujinCover(url?: string | null) {
  const filename = url?.match(/^\/api\/v1\/manga\/covers\/([\w.-]+)$/)?.[1]
  return filename && filename !== '.' && filename !== '..' ? `/api/v1/doujin/covers/${filename}` : null
}
