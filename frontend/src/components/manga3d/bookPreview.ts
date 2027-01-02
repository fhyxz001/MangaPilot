import type { MangaItem, MangaSeries, MetadataCandidate } from '@/api/manga'
import type { SeriesProgress } from '@/api/mangaReader'
import type { U115IndexItem } from '@/api/mangaU115'
import type { ShelfBookData } from './types'

/** 书架单卷/缺卷扩展字段，兼容 types.ts 并发补充的 ShelfVolume。 */
export interface PreviewShelfVolume {
  id?: number
  cid?: string
  label: string
  number?: number | string | null
  chapter?: boolean
  gap?: boolean
  disabled?: boolean
  issue?: string
  finished?: boolean
}

/** 预览层读取的 ShelfBookData 扩展字段，兼容并发扩展。 */
export type PreviewShelfBook = ShelfBookData & {
  localMatch?: ShelfBookData
  selectedVolume?: PreviewShelfVolume
  matchedBy?: string
  bayIndex?: number
  gapCount?: number
  hasUpdates?: boolean
  favorite?: boolean
  lastReadAt?: number | null
  nextVolumeLabel?: string
  finished?: boolean
  shelfVolumes?: PreviewShelfVolume[]
}

/** 预览目录只保留展示与进入阅读器所需的信息，不暴露本地路径。 */
export interface PreviewVolume {
  id: number
  title: string
  note: string
  disabled?: boolean
  finished?: boolean
  chapter?: boolean
  cid?: string
  volumeNo?: number | null
  chapterNo?: number | null
  issue?: string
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
      volumeNo: item.volume_no,
      chapterNo: item.chapter_no,
      disabled: !!issue,
      issue: issue || undefined,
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
    issue: !item.id || !item.cid ? '暂不可读' : undefined,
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

function normalizeLabel(value: string) {
  return value.replace(/\s+/g, '').toLowerCase()
}

/** 从已加载卷册中匹配书脊点击传入的特定分卷，优先精确 ID/CID，其次标题/卷号。 */
export function matchSelectedVolume(
  volumes: PreviewVolume[],
  selected?: PreviewShelfVolume | null,
): PreviewVolume | undefined {
  if (!selected || !volumes.length) return undefined
  if (typeof selected.id === 'number' && selected.id > 0) {
    const byId = volumes.find(v => v.id === selected.id && (!selected.cid || v.cid === selected.cid))
    if (byId) return byId
  }
  const targetLabel = normalizeLabel(selected.label || '')
  if (targetLabel) {
    const byLabel = volumes.find(v => normalizeLabel(v.title) === targetLabel)
    if (byLabel) return byLabel
  }
  if (selected.number != null && String(selected.number).trim() !== '') {
    const numStr = String(selected.number).trim()
    const byNum = volumes.find(v => {
      const candidate = selected.chapter ? v.chapterNo : v.volumeNo
      return candidate != null && String(candidate) === numStr
    })
    if (byNum) return byNum
  }
  return undefined
}

/** 构造选定特定可读卷时的主按钮文案。 */
export function selectedVolumeActionLabel(volume: PreviewVolume, displayLabel: string) {
  const label = displayLabel || volume.title
  if (!volume.finished && /^\d+\s*\/\s*\d+/.test(volume.note)) return `继续阅读 · ${label}`
  return `阅读 ${label}`
}

/** 格式化顶部收藏位置标题，如「漫画推荐 · 06 / 24」。 */
export function formatCollectionPosition(collectionLabel?: string, position?: number, count?: number) {
  const parts: string[] = []
  const label = collectionLabel?.trim()
  if (label) parts.push(label)
  if (typeof position === 'number' && typeof count === 'number' && position > 0 && count > 0) {
    const width = Math.max(2, String(count).length)
    parts.push(`${String(position).padStart(width, '0')} / ${String(count).padStart(width, '0')}`)
  }
  return parts.join(' · ')
}

/** 与 compareMetadata 一致的候选排序，避免测试 stub 缺少具名函数导出。 */
export function sortMetadataCandidates(candidates: MetadataCandidate[]): MetadataCandidate[] {
  return [...candidates].sort(
    (a, b) => (b.confidence ?? 0) - (a.confidence ?? 0) || Number(b.source === 'bangumi') - Number(a.source === 'bangumi'),
  )
}

/** 将刮削匹配后的后端 MangaSeries 合并回 ShelfBookData，保留书架配色与扩展字段。 */
export function buildMatchedShelfBook(base: PreviewShelfBook, series: MangaSeries): ShelfBookData {
  const displayTitle = series.title_zh || series.title || base.title
  const subtitle = series.title_ja || series.title_en || (series.title !== displayTitle ? series.title : base.subtitle)
  const count = series.item_count ?? base.volumeCount ?? 0
  return {
    ...base,
    title: displayTitle,
    subtitle,
    volumeLabel: !count && series.archived_count ? '已归档 115' : `${count} 卷/话`,
    volumeNumber: String(count).padStart(2, '0'),
    volumeCount: count,
    scraped: Boolean(series.metadata_source || series.metadata_updated_at),
    tags: series.tags?.length ? series.tags : base.tags,
    author: series.authors?.length ? series.authors.join(' / ') : base.author,
    publisher: series.publisher || series.metadata_source || base.publisher,
    rating: series.rating ?? base.rating,
    summary: series.summary ?? base.summary,
    coverUrl: series.cover_url ?? base.coverUrl,
  }
}
