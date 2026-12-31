import { doujinApi } from '@/api/doujin'
import { mangaApi } from '@/api/manga'
import { readerApi, type SeriesProgress } from '@/api/mangaReader'
import { mangaU115Api } from '@/api/mangaU115'
import { exactTag, toWork } from '@/components/manga/doujin'
import {
  mapSeriesToShelfBook,
  mapU115IndexToShelfBook,
  mapWorkToShelfBook,
  type ShelfBookData,
  type ShelfSource,
} from './types'

/** 每次只构造一屏书衣，页码从 1 开始，搜索范围为当前来源的完整索引。 */
interface ShelfPageInput {
  source: ShelfSource
  page: number
  query: string
  author: string
  sort: 'updated' | 'title'
}

export const SHELF_PAGE_SIZE = 24
const readable = 'pages:>0'

/** 作者筛选独立于翻页与关键词，避免搜索后丢失已选作者。 */
export async function loadAuthors(): Promise<{ author: string; count: number }[]> {
  return (await doujinApi.authors(readable)).authors
}

/** 与普通书架一致，每卷等权；最后一页未确认完成时不标记已读。 */
function seriesProgress(progress?: SeriesProgress) {
  if (!progress?.readable_count || !Array.isArray(progress.volumes)) return
  const { finished_count, readable_count, volumes } = progress
  if (finished_count >= readable_count) return 1
  const partial = volumes.reduce((sum, v) => sum + (v.finished ? 0 : Math.min(1, v.page / Math.max(1, v.total))), 0)
  if (!(finished_count + partial > 0)) return
  return Math.min(0.99, Math.max(0.01, (finished_count + partial) / readable_count))
}

/** 仅本地系列批量查询阅读记录；115 只访问本地索引，同人志使用条目自带进度。 */
export async function loadShelfPage(input: ShelfPageInput): Promise<{ books: ShelfBookData[]; total: number }> {
  const page = Number.isSafeInteger(input.page) && input.page > 0 ? input.page : 1
  const offset = (page - 1) * SHELF_PAGE_SIZE
  const q = input.query.trim()
  if (input.source === 'doujin') {
    const predicate = [readable, input.author && exactTag('author', input.author), q].filter(Boolean).join(' ')
    const result = await doujinApi.listItems(
      page,
      predicate,
      input.sort === 'title' ? 'title' : 'created',
      SHELF_PAGE_SIZE,
    )
    const books = result.items.flatMap((item, index) => {
      const work = toWork(item)
      if (!work || work.is_corrupt || work.availability !== 'available' || !(work.page_count > 0)) return []
      const progress = work.finished ? 1 : work.page ? Math.min(0.99, work.page / work.page_count) : undefined
      return [{ ...mapWorkToShelfBook(work, offset + index), progress }]
    })
    // 总数必须沿用服务端的分页口径，不因当前页跳过损坏文件而吞掉后续页面。
    return { books, total: result.total }
  }

  const params = {
    page,
    count: SHELF_PAGE_SIZE,
    q: q || undefined,
    sort: input.sort === 'title' ? 'title' : 'updated_at',
  }
  if (input.source === '115') {
    const result = await mangaU115Api.listIndexSeries(params)
    return {
      books: result.items.map((item, index) => mapU115IndexToShelfBook(item, offset + index)),
      total: result.total,
    }
  }

  const result = await mangaApi.listSeries(params)
  const progress: Record<number, SeriesProgress> = await readerApi
    .progress(result.items.map(item => item.id))
    .catch(() => ({}))
  const books = result.items.map((item, index) => ({
    ...mapSeriesToShelfBook(item, offset + index),
    progress: seriesProgress(progress?.[item.id]),
  }))
  return { books, total: result.total }
}
