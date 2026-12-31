import type { MangaItem } from '@/api/manga'

/** 仅保留书架和弹窗用到的本地条目信息。 */
export type ShelfItem = Pick<
  MangaItem,
  'id' | 'series_id' | 'file_path' | 'cover_url' | 'page_count' | 'file_size' | 'availability' | 'is_corrupt'
>
/** 展示名直接来自文件名，不使用卷话解析后的标题。 */
export type Work = ShelfItem & { title: string; author: string }
const collator = new Intl.Collator('zh-CN', { numeric: true })

/** 限定根目录 / 作者 / 作品三段结构，避免误收普通书库或嵌套合集。 */
export function groupWorks(items: ShelfItem[], root: string, query: string) {
  const groups = new Map<string, Work[]>()
  const normalized = root.replaceAll('\\', '/')
  let end = normalized.length
  while (end && normalized[end - 1] === '/') end--
  const prefix = normalized.slice(0, end) + '/'
  const windows = /^(?:[a-z]:|\/\/)/i.test(prefix)
  const search = query.trim().toLowerCase()
  for (const item of items) {
    const path = item.file_path.replaceAll('\\', '/')
    const base = path.slice(0, prefix.length)
    if (!root || (windows ? base.toLowerCase() !== prefix.toLowerCase() : base !== prefix)) continue
    const parts = path.slice(prefix.length).split('/')
    const [author, file] = parts
    if (parts.length !== 2 || !author || author === '.' || author === '..' || !/\.(zip|cbz|rar|cbr|pdf)$/i.test(file))
      continue
    const title = file.slice(0, file.lastIndexOf('.'))
    if (search && !author.toLowerCase().includes(search) && !title.toLowerCase().includes(search)) continue
    const works = groups.get(author) ?? []
    works.push({ ...item, author, title })
    groups.set(author, works)
  }
  return Array.from(groups, ([author, works]) => ({
    author,
    works: works.sort((a, b) => collator.compare(a.title, b.title)),
  })).sort((a, b) => collator.compare(a.author, b.author))
}
