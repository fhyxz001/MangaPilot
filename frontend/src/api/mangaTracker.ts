import api from '@/api'

export type TrackerSource = 'bangumi' | 'anilist'

/** 单个系列在某个来源上的绑定和最近一次回写结果。 */
export interface TrackerLink {
  source: TrackerSource
  label: string
  /** 已填写令牌并开启同步。 */
  enabled: boolean
  remote_id: string
  /** 由用户指定的条目不会被自动匹配覆盖。 */
  manual: boolean
  url: string | null
  /** 最近一次成功时间，Unix 秒。 */
  synced?: number | null
  message: string
  error: string
}

const root = 'manga/trackers'
export const trackerApi = {
  check: (source: TrackerSource) => api.post<{ username: string }>(`${root}/check`, { source }, { feedback: 'all' }),
  syncAll: () => api.post<{ task_id: number }>(`${root}/sync`, {}, { feedback: 'all' }),
  series: (id: number) => api.get<TrackerLink[]>(`${root}/series/${id}`, { feedback: 'silent' }),
  bind: (id: number, source: TrackerSource, remote_id: string) =>
    api.put<TrackerLink[]>(`${root}/series/${id}`, { source, remote_id }),
  // 需要依次访问两个站点，等待时间长于普通请求。
  sync: (id: number) =>
    api.post<{ items: TrackerLink[]; message: string }>(`${root}/series/${id}/sync`, {}, { timeout: 90000 }),
}
