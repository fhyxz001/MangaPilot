import type { ExploreComic, MangaSeries, ShelfFacets } from '@/api/manga'
import { exploreApi } from '@/api/manga'
import type { U115IndexSeries } from '@/api/mangaU115'
import type { Work } from '@/components/manga/doujin'

export type { ShelfFacets }

export interface ShelfVolume {
  id?: number
  cid?: string
  label: string
  number?: number
  kind?: 'volume' | 'chapter' | 'other'
  gap?: boolean
  disabled?: boolean
  issue?: string
  page?: number
  total?: number
  finished?: boolean
  progress?: number
}

export type ShelfFilter =
  | 'all'
  | 'unread'
  | 'reading'
  | 'completed'
  | 'favorite'
  | 'has_updates'
  | 'has_gaps'
  | 'unscraped'

export type ShelfSort = 'updated' | 'title' | 'created' | 'last_read' | 'favorite_at' | 'random'

export type ShelfCollection = 'library' | 'explore' | 'continue' | 'pins' | 'category' | 'unscraped' | 'search'

export interface BayConfig {
  labels: [string, string, string, string]
  rules: [string, string, string, string]
  defaultBay: 0 | 1 | 2 | 3
}

/** 同人志每个文件对应一本，不显示漫画系列的卷话提示。 */
export function mapWorkToShelfBook(work: Work & { last_read_at?: number | null }, index: number): ShelfBookData {
  const artKind = ART_KINDS[index % ART_KINDS.length]
  const progress = work.finished
    ? '已读'
    : work.page
      ? `读至 ${work.page}/${work.page_count} 页`
      : `${work.page_count} 页`
  return {
    id: `doujin-${work.id}`,
    seriesId: work.series_id ?? 0,
    source: 'doujin',
    doujinId: work.id,
    title: work.title,
    author: work.author,
    volumeLabel: work.favorite ? `已收藏 · ${progress}` : progress,
    volumeCount: 1,
    scraped: Boolean(
      work.source_url ||
        work.scrape_status === 'matched' ||
        work.scrape_status === 'scraped' ||
        work.tags?.some(tag => tag.source),
    ),
    tags: work.tags?.length ? work.tags.map(tag => tag.value).filter(Boolean) : undefined,
    rating: work.rating,
    volumeNumber: String(index + 1).padStart(2, '0'),
    publisher: '同人志',
    summary: work.title,
    coverUrl: work.cover_url,
    ...(typeof work.finished === 'boolean' ? { finished: work.finished } : {}),
    ...(typeof work.favorite === 'boolean' ? { favorite: work.favorite } : {}),
    ...(work.last_read_at !== undefined ? { lastReadAt: work.last_read_at } : {}),
    artKind,
    ...PRINT_PALETTES[artKind],
  }
}

export type ShelfSource = 'local' | '115' | 'doujin'
export type ShelfLayoutMode = 'gallery' | 'spine' | 'arc'
export type StageMood = 'obsidian' | 'alabaster' | 'afternoon'
export type WavePreset = 'gentle' | 'dramatic' | 'surge'
/** 装帧形态，缺省时由来源、标题关键词和书目 ID 稳定推导。 */
export type BookBinding =
  | 'paperback'
  | 'bunko'
  | 'large'
  | 'kanzenban'
  | 'hardcover'
  | 'doujin'
  | 'artbook'
  | 'boxset'
  | 'limited'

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
  /** 归一化阅读进度，未取得记录时留空。 */
  progress?: number
  /** 后端系列 ID（本地书架或 115 索引系列 ID）。 */
  seriesId: number
  /** 书架来源决定阅读器使用的索引与进度空间。 */
  source?: ShelfSource
  /** 同人志按文件而非漫画系列进入阅读器。 */
  doujinId?: number
  /** 探索模块推荐条目 ID（仅展示于 01 漫画推荐展台，点击跳转探索详情）。 */
  exploreComicId?: string
  /** 115 索引对应的直达阅读参数。 */
  cloudBookId?: number | null
  cloudCid?: string
  title: string
  subtitle?: string
  volumeLabel: string
  volumeNumber: string
  /** 系列真实总卷/话数（用于书架同系列多卷展开，绝不编造不存在的卷册）。 */
  volumeCount?: number
  /** 是否已完成元数据刮削（false 时归入右侧无标签待刮削书架；undefined 表示来源无刮削概念）。 */
  scraped?: boolean
  /** 后端真实作品标签，用于左侧书架分区标签与归组。 */
  tags?: string[]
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
  /** 可选的显式装帧类型；缺省时由 bookAppearance 稳定推导。 */
  binding?: BookBinding
  lastReadAt?: number | null
  nextVolumeLabel?: string
  nextVolumeId?: number
  nextVolumeCid?: string
  finished?: boolean
  favorite?: boolean
  socialStatus?: string
  hasUpdates?: boolean
  gapCount?: number
  bayIndex?: number
  matchedBy?: string
  localMatch?: ShelfBookData
  shelfVolumes?: ShelfVolume[]
  selectedVolume?: ShelfVolume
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
    volumeCount: count,
    scraped: Boolean(series.metadata_source || series.metadata_updated_at),
    tags: series.tags?.length ? series.tags : undefined,
    author: series.authors?.length ? series.authors.join(' / ') : '未知作者',
    publisher: series.publisher || series.metadata_source || 'MangaPilot Library',
    rating: series.rating,
    summary: series.summary || '',
    ...PRINT_PALETTES[artKind],
    coverUrl: series.cover_url,
    ...(series.reading_status === 'completed' ? { finished: true } : {}),
    ...(typeof series.favorite === 'boolean' ? { favorite: series.favorite } : {}),
    ...(series.social_status || series.reading_status
      ? { socialStatus: series.social_status || series.reading_status }
      : {}),
    ...(typeof series.has_updates === 'boolean' ? { hasUpdates: series.has_updates } : {}),
    ...(typeof series.gap_count === 'number' ? { gapCount: series.gap_count } : {}),
    ...(series.last_read_at !== undefined ? { lastReadAt: series.last_read_at } : {}),
    ...(typeof series.bay_index === 'number' &&
    Number.isInteger(series.bay_index) &&
    series.bay_index >= 0 &&
    series.bay_index <= 3
      ? { bayIndex: series.bay_index }
      : {}),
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
    volumeCount: count,
    author: entry.author || '115 云书架',
    publisher: entry.root_name || '115 云盘索引',
    rating: null,
    summary: entry.path || '来自本地 115 索引，点击即可直接在线阅读。',
    ...PRINT_PALETTES[artKind],
    coverUrl: entry.cover_url ?? null,
    ...(entry.last_read_at !== undefined ? { lastReadAt: entry.last_read_at } : {}),
    ...(typeof entry.bay_index === 'number' &&
    Number.isInteger(entry.bay_index) &&
    entry.bay_index >= 0 &&
    entry.bay_index <= 3
      ? { bayIndex: entry.bay_index }
      : {}),
    artKind,
  }
}

/** 将探索模块推荐条目映射为 01 漫画推荐展台书本模型，仅使用真实返回字段。 */
export function mapExploreComicToShelfBook(entry: ExploreComic, index: number): ShelfBookData {
  const artKind = ART_KINDS[index % ART_KINDS.length]
  const label = [entry.status, entry.language].filter(Boolean).join(' · ') || '探索推荐'
  return {
    id: `explore-${entry.comic_id}`,
    seriesId: 0,
    exploreComicId: entry.comic_id,
    title: entry.title,
    volumeLabel: label,
    volumeNumber: String(index + 1).padStart(2, '0'),
    volumeCount: 1,
    author: entry.authors?.length ? entry.authors.join(' / ') : '未知作者',
    publisher: entry.last_update ? `更新 ${entry.last_update}` : '探索推荐',
    rating: entry.score,
    summary: entry.title,
    ...PRINT_PALETTES[artKind],
    coverUrl: entry.cover_url ? exploreApi.imageUrl(entry.cover_url) : null,
    artKind,
  }
}
