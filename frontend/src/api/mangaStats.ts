import api from '@/api'

export type ReadingLogSource = 'local' | 'doujin' | '115' | 'suwayomi' | 'novel'

/** 一段连续阅读，时长已排除后台和长时间无操作。 */
export interface ReadingLogEntry {
  /** 客户端生成的唯一标识，重复提交只计一次。 */
  id: string
  source: ReadingLogSource
  item: number
  series: string
  title: string
  seconds: number
  pages: number
  finished: boolean
  /** 结束时间，Unix 秒。 */
  at: number
}

interface ReadingTotals {
  seconds: number
  pages: number
  finished: number
}

/** 指定年份的阅读汇总，日期为北京时间自然日。 */
export interface ReadingStats extends ReadingTotals {
  year: number
  /** 有记录的年份，倒序。 */
  years: number[]
  works: number
  active_days: number
  current_streak: number
  longest_streak: number
  days: (ReadingTotals & { date: string })[]
  /** 一月到十二月的阅读秒数。 */
  months: number[]
  /** 零点到二十三点的阅读秒数。 */
  hours: number[]
  series: (ReadingTotals & { title: string; days: number })[]
  sources: (ReadingTotals & { source: ReadingLogSource })[]
}

export const statsApi = {
  log: (entries: ReadingLogEntry[]) =>
    api.post<{ count: number }>(
      'manga/reading/log',
      { entries },
      { feedback: 'silent', skipNavigationCancellation: true },
    ),
  get: (year?: number) =>
    api.get<ReadingStats>('manga/reading/stats', { params: year ? { year } : undefined, feedback: 'silent' }),
}

/** 不足一小时只显示分钟，避免出现 0 小时。 */
export function formatDuration(seconds: number) {
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} 分钟`
  const rest = minutes % 60
  return `${Math.floor(minutes / 60).toLocaleString()} 小时${rest ? ` ${rest} 分` : ''}`
}
