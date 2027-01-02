import type { MangaItem } from '@/api/manga'
import { doujinCover } from '@/api/doujin'

/** 中文译名只用于展示，搜索和编辑使用原始值。 */
export interface Tag {
  namespace: string
  value: string
  source?: string
  locked?: boolean
}

/** 独立索引的书架和详情条目，旧索引字段缺失时仍可阅读。 */
export type ShelfItem = Pick<
  MangaItem,
  'id' | 'series_id' | 'file_path' | 'cover_url' | 'page_count' | 'file_size' | 'availability' | 'is_corrupt'
> & {
  title?: string
  author?: string
  title_source?: string
  title_locked?: boolean
  tags?: Tag[]
  rating?: number | null
  source_url?: string
  scrape_status?: string
  favorite?: boolean
  finished?: boolean
  page?: number
  originals?: { id: number; title: string; url: string }[]
}
/** 标题和作者均已通过索引字段或原文件名补齐。 */
export type Work = ShelfItem & { title: string; author: string }

/** 统一引用空格和引号，防止标签中的检索符被解释为其他条件。 */
export function exactTag(namespace: string, value: string) {
  return `${namespace}:${JSON.stringify(value)}$`
}

/** 作者目录下可直接放作品，CBZ 还可放在单独的作品目录内。 */
export function toWork(item: ShelfItem, root = '/doujin'): Work | undefined {
  const normalized = root.replaceAll('\\', '/')
  let end = normalized.length
  while (end && normalized[end - 1] === '/') end--
  const prefix = normalized.slice(0, end) + '/'
  const windows = /^(?:[a-z]:|\/\/)/i.test(prefix)
  const path = item.file_path.replaceAll('\\', '/')
  const base = path.slice(0, prefix.length)
  if (!root || (windows ? base.toLowerCase() !== prefix.toLowerCase() : base !== prefix)) return
  const parts = path.slice(prefix.length).split('/')
  if (parts.some(part => !part || part === '.' || part === '..')) return
  const file = parts[parts.length - 1]
  if (parts.length !== 2 && !(parts.length === 3 && file.toLowerCase().endsWith('.cbz'))) return
  const title = item.title || file.replace(/\.(zip|cbz|rar|cbr|pdf|7z|cb7|epub|mobi|azw3?)$/i, '')
  return { ...item, title, author: item.author || parts[0], cover_url: doujinCover(item.cover_url) }
}

/** 兼容离线小批书架按作者分组；在线筛选由数据库返回分页结果。 */
export function groupWorks(items: ShelfItem[], root: string, query: string) {
  const groups = new Map<string, Work[]>()
  const search = query.trim().toLowerCase()
  for (const item of items) {
    const work = toWork(item, root)
    if (!work || (search && !work.author.toLowerCase().includes(search) && !work.title.toLowerCase().includes(search)))
      continue
    const works = groups.get(work.author) ?? []
    works.push(work)
    groups.set(work.author, works)
  }
  const collator = new Intl.Collator('zh-CN', { numeric: true })
  return Array.from(groups, ([author, works]) => ({
    author,
    works: works.sort((a, b) => collator.compare(a.title, b.title)),
  })).sort((a, b) => collator.compare(a.author, b.author))
}
