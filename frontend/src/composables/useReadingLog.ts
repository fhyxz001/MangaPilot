import type { ReadingLogEntry } from '@/api/mangaStats'

const QUEUE_KEY = 'mp-reading-log-v1'
/** 同一页停留超过此时长视为离开，只计入上限。 */
const IDLE_MS = 3 * 60_000
const COMMIT_MS = 60_000
/** 短于此时长的片段多为误触或翻找，不计入统计。 */
const MIN_MS = 5_000
const MAX_QUEUE = 500
const BATCH = 100

export type ReadingTarget = Pick<ReadingLogEntry, 'source' | 'item' | 'series' | 'title'>

function readQueue(): ReadingLogEntry[] {
  try {
    const rows = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]')
    return Array.isArray(rows) ? rows : []
  } catch {
    return []
  }
}

function writeQueue(rows: ReadingLogEntry[]) {
  try {
    if (rows.length) localStorage.setItem(QUEUE_KEY, JSON.stringify(rows.slice(-MAX_QUEUE)))
    else localStorage.removeItem(QUEUE_KEY)
  } catch {
    // 存储不可用时放弃统计，不影响阅读。
  }
}

let sending = false

/** 分批提交本机积压的片段；服务端按标识去重，中断后可以重发。 */
export async function flushReadingLog() {
  if (sending || !navigator.onLine || !readQueue().length) return
  sending = true
  try {
    const { statsApi } = await import('@/api/mangaStats')
    for (let batch = readQueue().slice(0, BATCH); batch.length; batch = readQueue().slice(0, BATCH)) {
      await statsApi.log(batch)
      const sent = new Set(batch.map(row => row.id))
      writeQueue(readQueue().filter(row => !sent.has(row.id)))
    }
  } catch {
    // 留在队列中，下次翻页或恢复网络时重试。
  } finally {
    sending = false
  }
}

/** HTTP 部署下没有 randomUUID，以时间和随机数组合即可满足单用户去重。 */
function entryId() {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12).padEnd(10, '0')}`
}

/** 按前台实际停留时间累计阅读时长与页数。 */
export function useReadingLog() {
  let target: ReadingTarget | undefined
  let mark = 0
  let elapsed = 0
  let finished = false
  const pages = new Set<number>()

  function settle() {
    const now = Date.now()
    if (mark) elapsed += Math.min(now - mark, IDLE_MS)
    mark = now
  }

  function commit() {
    if (!target || elapsed < MIN_MS) return
    const entry: ReadingLogEntry = {
      ...target,
      id: entryId(),
      seconds: Math.round(elapsed / 1000),
      pages: pages.size,
      finished,
      at: Date.now() / 1000,
    }
    writeQueue([...readQueue(), entry])
    elapsed = 0
    finished = false
    pages.clear()
    void flushReadingLog()
  }

  /** 页面转入后台或离开阅读器时停止计时。 */
  function pause() {
    if (mark) settle()
    mark = 0
    commit()
  }

  function resume() {
    if (target && !mark) mark = Date.now()
  }

  function end() {
    pause()
    target = undefined
    elapsed = 0
    finished = false
    pages.clear()
  }

  function begin(next: ReadingTarget) {
    end()
    target = next
    if (!document.hidden) mark = Date.now()
  }

  /** 翻到新页时调用，同时作为读者仍在操作的依据。 */
  function see(...numbers: number[]) {
    if (!target) return
    settle()
    for (const page of numbers) pages.add(page)
    if (elapsed >= COMMIT_MS) commit()
  }

  function finish() {
    if (!target) return
    settle()
    finished = true
    commit()
  }

  return { begin, see, finish, pause, resume, end }
}
