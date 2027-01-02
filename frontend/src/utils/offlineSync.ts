import { readerApi } from '@/api/mangaReader'
import { flushReadingLog } from '@/composables/useReadingLog'
import { useAuthStore } from '@/stores'
import { clearProgress, pendingProgress, updateOfflinePosition } from '@/utils/offlineBooks'

let running = false

/** 补传断网期间的进度和阅读时长；两端都有变化时保留读得更远的位置。 */
export async function syncOfflineReading() {
  if (running || !navigator.onLine || !useAuthStore().token) return
  running = true
  try {
    await flushReadingLog()
    for (const entry of await pendingProgress()) {
      const position = { page: entry.page, finished: entry.finished, revision: entry.revision }
      try {
        let result = await readerApi.save(entry.id, position, entry.cloud)
        const ahead = !result.saved && !result.finished && (entry.finished || entry.page > result.page)
        if (ahead) result = await readerApi.save(entry.id, { ...position, revision: result.revision }, entry.cloud)
        if (result.saved) await updateOfflinePosition(entry.key, { ...position, revision: result.revision })
        await clearProgress(entry.key)
      } catch (error) {
        const status = (error as { status?: number }).status
        // 卷册已移除或页码失效时不再重试，网络和服务端错误留待下次。
        // 卷册已移除或页码失效时不再重试；鉴权失效、网络和服务端错误留待下次。
        if (status && status >= 400 && status < 500 && status !== 401 && status !== 403) await clearProgress(entry.key)
        else return
      }
    }
  } catch {
    // 离线存储不可用时没有待补传内容。
  } finally {
    running = false
  }
}

/** 应用启动和网络恢复时各检查一次。 */
export function startOfflineSync() {
  window.addEventListener('online', () => void syncOfflineReading())
  window.setTimeout(() => void syncOfflineReading(), 5000)
}
