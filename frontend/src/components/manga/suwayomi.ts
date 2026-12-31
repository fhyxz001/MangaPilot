import { getApiErrorMessage } from '@/api'
import type { SuwayomiManga } from '@/api/mangaSuwayomi'

/** 优先展示服务返回的具体错误，网络异常回退到操作提示。 */
export function suwayomiError(err: unknown, fallback: string) {
  return getApiErrorMessage(err) || (err instanceof Error && err.message) || fallback
}

/** 详情确认阅读进度后，同步当前列表里的未读数。 */
export function updateUnread(books: SuwayomiManga[], id: number, delta: number) {
  const book = books.find(item => item.id === id)
  if (book) book.unread_count = Math.max(0, book.unread_count + delta)
}
