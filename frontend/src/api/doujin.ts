import api from '@/api'
import type { ShelfItem, Tag } from '@/components/manga/doujin'

/** 扫描报告只包含挂载内的相对路径。 */
export interface ScanStatus {
  running: boolean
  error: string
  scanned: number
  corrupt?: number
  skipped_count?: number
  skipped?: { path: string; reason: string }[]
}

/** 合集只保存成员 ID，动态分类保存可复用的查询，不复制原文件。 */
export interface ShelfGroups {
  collections: { id: number; name: string; ids: number[]; tags: Tag[] }[]
  filters: { id: number; name: string; q: string }[]
}

/** 缺省字段不提交，避免修改收藏时意外锁定标题与标签。 */
export type WorkUpdate = Partial<Pick<ShelfItem, 'title' | 'favorite' | 'finished' | 'source_url' | 'tags'>>

/** 同人志接口返回的条目类型，兼容旧索引缺省最近阅读时间。 */
export type DoujinListItem = ShelfItem & {
  last_read_at?: number | null
}

/** 同一后端内的同人志专用接口。 */
export const doujinApi = {
  scan: () => api.post<ScanStatus>('doujin/scan', {}),
  status: () => api.get<ScanStatus>('doujin/scan/status', { feedback: 'silent' }),
  listItems: (page: number, q = '', sort = 'id', count = 200, ids?: number[] | string) => {
    const params: { page: number; count: number; q: string; sort: string; ids?: string } = {
      page,
      count,
      q,
      sort,
    }
    const idsParam = Array.isArray(ids) ? ids.join(',') : ids
    if (idsParam) params.ids = idsParam
    return api.get<{ items: DoujinListItem[]; total: number }>('doujin/items', { params })
  },
  recent: (limit = 24) =>
    api.get<DoujinListItem[]>('doujin/recent', { params: { limit }, feedback: 'silent' }),
  authors: (q = '') => api.get<{ authors: { author: string; count: number }[] }>('doujin/authors', { params: { q } }),
  detail: (id: number) => api.get<DoujinListItem>(`doujin/items/${id}`),
  update: (id: number, change: WorkUpdate) => api.post<DoujinListItem>(`doujin/items/${id}`, change),
  groups: () => api.get<ShelfGroups>('doujin/groups'),
  saveGroup: (group: { id?: number; name: string } & ({ ids: number[] } | { q: string })) =>
    api.post<ShelfGroups>('doujin/groups', group),
  deleteGroup: (id: number) => api.delete<ShelfGroups>(`doujin/groups/${id}`),
  rules: (rule: Tag & { target?: Tag; apply: boolean }) =>
    api.post<{ count: number; ids: number[] }>('doujin/rules', rule),
}

/** 缺图或非预期路径使用书架默认封面，避免同名主库封面串入。 */
export function doujinCover(url?: string | null) {
  return url && /^\/api\/v1\/doujin\/covers\/\d+\.jpg(?:\?v=\d+)?$/.test(url) ? url : null
}
