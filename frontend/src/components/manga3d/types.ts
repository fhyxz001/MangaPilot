import type { MangaSeries } from '@/api/manga'
import type { Work } from '@/components/manga/doujin'

/** 同人志每个文件对应一本，不显示漫画系列的卷话提示。 */
export function mapWorkToShelfBook(work: Work, index: number): ShelfBookData {
  const artKind = ART_KINDS[index % ART_KINDS.length]
  return {
    id: `doujin-${work.id}`,
    seriesId: work.series_id ?? 0,
    source: 'local',
    title: work.title,
    author: work.author,
    volumeLabel: `${work.page_count} 页`,
    volumeNumber: String(index + 1).padStart(2, '0'),
    publisher: '同人志',
    summary: work.title,
    coverUrl: work.cover_url,
    artKind,
    ...PRINT_PALETTES[artKind],
  }
}
import type { U115IndexSeries } from '@/api/mangaU115'

export type ShelfSource = 'local' | '115'
export type ShelfLayoutMode = 'gallery' | 'spine' | 'arc'
export type StageMood = 'obsidian' | 'alabaster'
export type WavePreset = 'gentle' | 'dramatic' | 'surge'

export type CoverArtKind =
  | 'eclipse'
  | 'torii'
  | 'cyber'
  | 'wave'
  | 'forest'
  | 'sakura'
  | 'mecha'
  | 'crystal'
  | 'origami'
  | 'katana'
  | 'astrolabe'
  | 'train'
  | 'bamboo'

export interface ShelfBookData {
  id: string
  /** 后端系列 ID（本地书架或 115 索引系列 ID）。 */
  seriesId: number
  /** 书架来源：本地书库或 115 本地索引。 */
  source?: ShelfSource
  /** 115 索引对应的直达阅读参数。 */
  cloudBookId?: number | null
  cloudCid?: string
  title: string
  subtitle?: string
  volumeLabel: string
  volumeNumber: string
  author: string
  publisher: string
  rating?: number | null
  summary: string
  /** 书衣的局部套印色，不参与场景照明 */
  accent: string
  secondaryAccent: string
  bgPrimary: string
  bgSecondary: string
  /** 真实后端封面 URL（若有） */
  coverUrl?: string | null
  /** 馆藏缺图时用于生成封面的插画类型。 */
  artKind: CoverArtKind
}

/** 馆藏缺图时使用的封面纸色、套印色及文字油墨。 */
const PRINT_PALETTES: Record<
  CoverArtKind,
  Pick<ShelfBookData, 'accent' | 'secondaryAccent' | 'bgPrimary' | 'bgSecondary'>
> = {
  eclipse: { accent: '#d9ae70', secondaryAccent: '#f5e7c6', bgPrimary: '#1f3240', bgSecondary: '#68777b' },
  torii: { accent: '#ac4434', secondaryAccent: '#3d3630', bgPrimary: '#ebdec4', bgSecondary: '#f6e9cf' },
  cyber: { accent: '#dba565', secondaryAccent: '#172f3b', bgPrimary: '#69858a', bgSecondary: '#bcc1af' },
  wave: { accent: '#ab5038', secondaryAccent: '#243f53', bgPrimary: '#ceded9', bgSecondary: '#f3e9d1' },
  forest: { accent: '#b6673b', secondaryAccent: '#25493e', bgPrimary: '#b1bfa7', bgSecondary: '#e5dcbc' },
  sakura: { accent: '#b05b64', secondaryAccent: '#573d42', bgPrimary: '#ecd9cc', bgSecondary: '#f6ebdc' },
  mecha: { accent: '#e4995a', secondaryAccent: '#f2e9d3', bgPrimary: '#323f49', bgSecondary: '#8e978d' },
  crystal: { accent: '#e0af90', secondaryAccent: '#f1e4d6', bgPrimary: '#504861', bgSecondary: '#99859a' },
  origami: { accent: '#a04f42', secondaryAccent: '#3b504f', bgPrimary: '#e3d6ac', bgSecondary: '#f3e6c8' },
  katana: { accent: '#e3c08d', secondaryAccent: '#f5ead6', bgPrimary: '#883c31', bgSecondary: '#cd8760' },
  astrolabe: { accent: '#d6b477', secondaryAccent: '#ece0c0', bgPrimary: '#29374b', bgSecondary: '#48627c' },
  train: { accent: '#a54b34', secondaryAccent: '#462e27', bgPrimary: '#dda778', bgSecondary: '#f2d6aa' },
  bamboo: { accent: '#ad463b', secondaryAccent: '#303c37', bgPrimary: '#f2ebda', bgSecondary: '#ded9bf' },
}

const ART_KINDS = Object.keys(PRINT_PALETTES) as CoverArtKind[]

export function mapSeriesToShelfBook(series: MangaSeries, index: number): ShelfBookData {
  const artKind = ART_KINDS[index % ART_KINDS.length]
  const displayTitle = series.title_zh || series.title
  const subtitle = series.title_ja || series.title_en || (series.title !== displayTitle ? series.title : undefined)
  const count = series.item_count || 0

  return {
    id: `series-${series.id}`,
    seriesId: series.id,
    source: 'local',
    title: displayTitle,
    subtitle,
    volumeLabel: !count && series.archived_count ? '已归档 115' : `${count} 卷/话`,
    volumeNumber: String(count).padStart(2, '0'),
    author: series.authors?.length ? series.authors.join(' / ') : '未知作者',
    publisher: series.publisher || series.metadata_source || 'MangaPilot Library',
    rating: series.rating,
    summary: series.summary || '点击进入详情页，查看卷话清单、在线刮削元数据或编辑 ComicInfo.xml。',
    ...PRINT_PALETTES[artKind],
    coverUrl: series.cover_url,
    artKind,
  }
}

export function mapU115IndexToShelfBook(entry: U115IndexSeries, index: number): ShelfBookData {
  const artKind = ART_KINDS[index % ART_KINDS.length]
  const count = entry.book_count || 0
  const label = entry.picture_count > 0 && count === 1 ? `${entry.picture_count} 页` : `${count} 卷/话`

  return {
    id: `u115-${entry.id}`,
    seriesId: entry.id,
    source: '115',
    cloudBookId: entry.first_book_id,
    cloudCid: entry.first_book_cid || entry.folder_cid,
    title: entry.title || entry.raw_name,
    subtitle: entry.root_name ? `115 · ${entry.root_name}` : '115 云书架',
    volumeLabel: label,
    volumeNumber: String(count).padStart(2, '0'),
    author: entry.author || '115 云书架',
    publisher: entry.root_name || '115 云盘索引',
    rating: null,
    summary: entry.path || '来自本地 115 索引，点击即可直接在线阅读。',
    ...PRINT_PALETTES[artKind],
    coverUrl: entry.cover_url ?? null,
    artKind,
  }
}
