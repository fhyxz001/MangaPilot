import type { ReaderBook, ReaderPosition, ReaderSource } from '@/api/mangaReader'

/** 已完整下载到本设备的一卷，页面图片存放在独立的表中。 */
export interface OfflineBook {
  key: string
  cloud?: ReaderSource
  book: ReaderBook
  /** 全部页面的字节数。 */
  bytes: number
  /** 下载完成时间，Unix 毫秒。 */
  savedAt: number
}

/** 断网期间的阅读位置，恢复连接后按版本号补传。 */
export interface OfflineProgress extends ReaderPosition {
  key: string
  id: number
  cloud?: ReaderSource
  at: number
}

const DATABASE = 'mp-offline-books'
const PARALLEL = 3
let opening: Promise<IDBDatabase> | undefined
/** 阅读器当前打开的卷由阅读器自己同步，后台补传时跳过，避免互相产生版本冲突。 */
let activeKey = ''

export function setActiveOfflineKey(key: string) {
  activeKey = key
}

export function offlineKey(id: number, cloud?: ReaderSource) {
  return `${cloud?.source ?? 'local'}:${cloud?.cid ?? ''}:${id}`
}

export function offlineSupported() {
  return typeof indexedDB !== 'undefined'
}

function database(): Promise<IDBDatabase> {
  if (!offlineSupported()) return Promise.reject(new Error('此浏览器不支持离线存储'))
  opening ??= new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1)
    request.onupgradeneeded = () => {
      request.result.createObjectStore('books', { keyPath: 'key' })
      request.result.createObjectStore('pages')
      request.result.createObjectStore('progress', { keyPath: 'key' })
    }
    request.onsuccess = () => {
      const db = request.result
      db.onversionchange = () => {
        db.close()
        opening = undefined
      }
      resolve(db)
    }
    request.onerror = () => {
      opening = undefined
      reject(request.error ?? new Error('无法打开离线存储'))
    }
  })
  return opening
}

/** 在一次事务中执行读写，事务提交后才返回结果。 */
async function run<T>(
  stores: string | string[],
  mode: IDBTransactionMode,
  action: (tx: IDBTransaction) => IDBRequest<T> | undefined,
): Promise<T | undefined> {
  const db = await database()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(stores, mode)
    const request = action(tx)
    tx.oncomplete = () => resolve(request?.result)
    tx.onerror = tx.onabort = () => reject(tx.error ?? new Error('离线存储写入失败'))
  })
}

/** 页面以 [卷, 页码] 为键，范围查询可一次取出整卷。 */
const pageRange = (key: string) => IDBKeyRange.bound([key, 0], [key, Number.MAX_SAFE_INTEGER])

/** 不支持离线存储时按未下载处理，调用方无需区分。 */
export async function findOffline(key: string): Promise<OfflineBook | undefined> {
  if (!offlineSupported()) return undefined
  try {
    return await run<OfflineBook | undefined>('books', 'readonly', tx => tx.objectStore('books').get(key))
  } catch {
    return undefined
  }
}

export async function listOffline(): Promise<OfflineBook[]> {
  if (!offlineSupported()) return []
  const books = await run<OfflineBook[]>('books', 'readonly', tx => tx.objectStore('books').getAll())
  return (books ?? []).sort((a, b) => b.savedAt - a.savedAt)
}

/** 返回页码到对象地址的映射，使用后须交给 releasePages 释放。 */
export async function openPages(key: string): Promise<Map<number, string>> {
  const db = await database()
  return new Promise((resolve, reject) => {
    const urls = new Map<number, string>()
    const tx = db.transaction('pages', 'readonly')
    const request = tx.objectStore('pages').openCursor(pageRange(key))
    request.onsuccess = () => {
      const cursor = request.result
      if (!cursor) return
      const [, page] = cursor.key as [string, number]
      urls.set(page, URL.createObjectURL(cursor.value as Blob))
      cursor.continue()
    }
    tx.oncomplete = () => resolve(urls)
    tx.onerror = tx.onabort = () => {
      releasePages(urls)
      reject(tx.error ?? new Error('读取离线页面失败'))
    }
  })
}

export function releasePages(urls: Map<number, string>) {
  for (const url of urls.values()) URL.revokeObjectURL(url)
  urls.clear()
}

export async function removeOffline(key: string) {
  await run(['books', 'pages'], 'readwrite', tx => {
    tx.objectStore('pages').delete(pageRange(key))
    tx.objectStore('books').delete(key)
    return undefined
  })
}

async function fetchPage(url: string, page: number, signal: AbortSignal): Promise<Blob> {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(url, { credentials: 'same-origin', signal })
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      const blob = await response.blob()
      if (!blob.size || !blob.type.startsWith('image/')) throw new Error('响应不是图片')
      return blob
    } catch (error) {
      if (signal.aborted) throw error
      if (attempt === 3) throw new Error(`第 ${page} 页下载失败，请检查网络后重试`)
      await new Promise(resolve => setTimeout(resolve, attempt * 600))
    }
  }
}

/** 全部页面写入后才登记为已下载；中断或失败时清除半成品。 */
export async function downloadBook(
  book: ReaderBook,
  cloud: ReaderSource | undefined,
  pageUrl: (page: number) => string,
  onProgress: (done: number) => void,
  signal: AbortSignal,
): Promise<OfflineBook> {
  const key = offlineKey(book.id, cloud)
  // 请求持久化可降低被系统自动清理的概率，被拒绝时仍可下载。
  await navigator.storage?.persist?.().catch(() => false)
  await removeOffline(key)
  const stop = new AbortController()
  const abort = () => stop.abort()
  signal.addEventListener('abort', abort)
  let next = 1
  let done = 0
  let bytes = 0
  async function worker() {
    while (next <= book.total) {
      const page = next++
      const blob = await fetchPage(pageUrl(page), page, stop.signal)
      await run('pages', 'readwrite', tx => tx.objectStore('pages').put(blob, [key, page]))
      bytes += blob.size
      onProgress(++done)
    }
  }
  const workers = Array.from({ length: Math.min(PARALLEL, book.total) }, worker)
  try {
    if (signal.aborted) throw new DOMException('已取消', 'AbortError')
    await Promise.all(workers)
    // 响应式对象无法直接写入 IndexedDB，先转为普通数据。
    const entry: OfflineBook = {
      key,
      cloud: cloud ? { ...cloud } : undefined,
      book: JSON.parse(JSON.stringify(book)) as ReaderBook,
      bytes,
      savedAt: Date.now(),
    }
    await run('books', 'readwrite', tx => tx.objectStore('books').put(entry))
    return entry
  } catch (error) {
    stop.abort()
    await Promise.allSettled(workers)
    await removeOffline(key).catch(() => undefined)
    if (error instanceof DOMException && error.name === 'QuotaExceededError') throw new Error('设备存储空间不足')
    throw error
  } finally {
    signal.removeEventListener('abort', abort)
  }
}

/** 在线保存成功后更新离线副本的位置，下次断网时从这里继续。 */
export async function updateOfflinePosition(key: string, position: ReaderPosition) {
  const saved = await findOffline(key)
  if (!saved) return
  Object.assign(saved.book, position)
  await run('books', 'readwrite', tx => tx.objectStore('books').put(saved))
}

export async function queueProgress(entry: OfflineProgress) {
  await run('progress', 'readwrite', tx =>
    tx.objectStore('progress').put({ ...entry, cloud: entry.cloud ? { ...entry.cloud } : undefined }),
  )
}

export async function queuedProgress(key: string): Promise<OfflineProgress | undefined> {
  if (!offlineSupported()) return undefined
  return run<OfflineProgress | undefined>('progress', 'readonly', tx => tx.objectStore('progress').get(key))
}

export async function clearProgress(key: string) {
  await run('progress', 'readwrite', tx => tx.objectStore('progress').delete(key))
}

/** 等待补传的全部记录，不含阅读器正在处理的卷。 */
export async function pendingProgress(): Promise<OfflineProgress[]> {
  if (!offlineSupported()) return []
  const rows = await run<OfflineProgress[]>('progress', 'readonly', tx => tx.objectStore('progress').getAll())
  return (rows ?? []).filter(row => row.key !== activeKey)
}
