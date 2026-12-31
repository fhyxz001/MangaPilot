import api from '@/api'
import type { ShelfItem } from '@/components/manga/doujin'

/** 内置模块的扫描状态，独立于普通书架任务。 */
interface ScanStatus {
  running: boolean
  error: string
  scanned: number
}

/** 同一后端内的同人志专用接口。 */
export const doujinApi = {
  scan: () => api.post<ScanStatus>('doujin/scan', {}),
  status: () => api.get<ScanStatus>('doujin/scan/status', { feedback: 'silent' }),
  listItems: (page: number) =>
    api.get<{ items: ShelfItem[]; total: number }>('doujin/items', { params: { page, count: 200 } }),
}

/** 缺图或非预期路径使用书架默认封面，避免同名主库封面串入。 */
export function doujinCover(url?: string | null) {
  return url && /^\/api\/v1\/doujin\/covers\/\d+\.jpg(?:\?v=\d+)?$/.test(url) ? url : null
}
