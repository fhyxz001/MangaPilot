import { readerApi, type SeriesProgress } from '@/api/mangaReader'

/** 两个书架共享用户选择的封面密度，但不共享请求或书目数据。 */
const coverSizes = [124, 164, 220]
const coverLabels = ['小', '标准', '大']
const sizeKey = 'mangapilot.shelf-cover-size.v1'
const coverSize = ref(1)
try {
  const stored = Number(localStorage.getItem(sizeKey) ?? 1)
  if (Number.isInteger(stored) && stored >= 0 && stored < coverSizes.length) coverSize.value = stored
} catch {
  // 隐私模式下仍可临时调整封面。
}
watch(coverSize, size => {
  try {
    localStorage.setItem(sizeKey, String(size))
  } catch {
    // 不因浏览器禁止存储中断当前操作。
  }
})

export function useShelfDisplay() {
  let current = 0
  const progressBySeries = shallowRef<Record<number, SeriesProgress>>({})
  const reading = computed(() => {
    // resumeId 仅在最近一卷尚未读完时提供，卡片据此显示「继续阅读」；下一卷编号在列表页未知，不猜测。
    const badges: Record<number, { label: string; percent: number; finished: boolean; resumeId?: number }> = {}
    for (const [id, progress] of Object.entries(progressBySeries.value)) {
      if (!progress?.readable_count) continue
      const { latest, finished_count: finishedCount, readable_count: count } = progress
      const finished = finishedCount >= count
      // 卷页数差异较大，以每卷等权计算整部进度，最后一页未确认读完时不提前显示已读。
      const partial = progress.volumes.reduce(
        (sum, v) => sum + (v.finished ? 0 : Math.min(1, v.page / Math.max(1, v.total))),
        0,
      )
      const percent = finished ? 100 : Math.min(99, Math.max(1, Math.round((100 * (finishedCount + partial)) / count)))
      const label = finished ? '已读完' : latest.finished ? `已读 ${finishedCount}/${count} 卷` : `阅读中 ${percent}%`
      badges[Number(id)] = { label, percent, finished, resumeId: latest.finished ? undefined : latest.id }
    }
    return badges
  })

  async function loadProgress(ids: number[]) {
    const request = ++current
    progressBySeries.value = {}
    if (!ids.length) return
    try {
      const result = await readerApi.progress(ids)
      if (request === current) progressBySeries.value = result
    } catch {
      // 进度不可用时仍允许查找和打开书目。
    }
  }
  return { coverSize, coverSizes, coverLabels, reading, loadProgress }
}
