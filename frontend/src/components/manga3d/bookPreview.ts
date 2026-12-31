import type { MangaItem } from '@/api/manga'
import type { SeriesProgress } from '@/api/mangaReader'
import type { U115IndexItem } from '@/api/mangaU115'
import type { ShelfBookData } from './types'

/** 预览目录只保留展示与进入阅读器所需的信息，不暴露本地路径。 */
export interface PreviewVolume {
  id: number
  title: string
  note: string
  disabled?: boolean
  finished?: boolean
  chapter?: boolean
  cid?: string
}

/** 与详情页一致，保留服务端卷、话自然顺序；缺失或损坏的条目只展示，不进入阅读器。 */
export function localVolumes(items: MangaItem[], progress?: SeriesProgress): PreviewVolume[] {
  const byId = new Map(progress?.volumes.map(v => [v.id, v]))
  return items.map(item => {
    const record = byId.get(item.id)
    const chapter = item.chapter_no != null
    const title =
      item.number_label ||
      (chapter
        ? `第 ${item.chapter_no} 话`
        : item.volume_no != null
          ? `第 ${item.volume_no} 卷`
          : item.title || item.file_name)
    const issue = item.is_corrupt
      ? '已损坏'
      : item.missing
        ? '已缺失'
        : item.availability === 'archived_115'
          ? '已归档'
          : item.availability !== 'available'
            ? '暂不可读'
            : ''
    return {
      id: item.id,
      title,
      chapter,
      disabled: !!issue,
      finished: record?.finished,
      note:
        issue ||
        (record
          ? record.finished
            ? '已读完'
            : `${record.page} / ${record.total} 页`
          : item.page_count
            ? `${item.page_count} 页`
            : '未读'),
    }
  })
}

/** 最新卷已读完时优先后续未读，其次回补较早的未读卷；全读完才从首卷重读。 */
export function resumeVolume(volumes: PreviewVolume[], latestId?: number) {
  const ready = volumes.filter(v => !v.disabled)
  const index = ready.findIndex(v => v.id === latestId)
  if (index < 0) return { volume: ready[0], label: '开始阅读' }
  const latest = ready[index]
  if (!latest.finished) return { volume: latest, label: '继续阅读' }
  const next = ready.slice(index + 1).find(v => !v.finished)
  if (next) return { volume: next, label: next.chapter ? '阅读下一话' : '阅读下一卷' }
  const earlier = ready.find(v => !v.finished)
  return earlier ? { volume: earlier, label: '继续阅读' } : { volume: ready[0], label: '重新阅读' }
}

/** 115 索引不返回逐卷进度；仅记住本标签页选过的索引项，页码由云端阅读器恢复。 */
export function cloudVolumes(items: U115IndexItem[], previous: string | null): PreviewVolume[] {
  return items.map(item => ({
    id: item.id,
    cid: item.cid,
    title: item.title || item.name,
    disabled: !item.id || !item.cid,
    note: previous === `${item.cid}:${item.id}` ? '上次打开' : item.kind === 'pictures' ? '图片集' : '压缩包',
  }))
}

export function readingRoute(book: ShelfBookData, volume: PreviewVolume) {
  const query: Record<string, string> = { id: String(volume.id) }
  if (book.source === '115') {
    query.source = '115'
    query.cid = volume.cid!
  } else if (book.source === 'doujin') query.source = 'doujin'
  if (volume.finished) query.restart = '1'
  return { path: '/manga/reader', query }
}
