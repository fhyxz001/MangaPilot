import type { MangaSeries } from '@/api/manga'

export type ShelfLayoutMode = 'gallery' | 'spine' | 'arc'
export type StageMood = 'obsidian' | 'alabaster'
export type WavePreset = 'gentle' | 'dramatic' | 'surge'
export type ShelfSourceMode = 'auto' | 'library' | 'showcase'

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
  /** 若为真实书架系列则带后端 ID */
  seriesId?: number
  isShowcase: boolean
  title: string
  subtitle?: string
  volumeLabel: string
  volumeNumber: string
  author: string
  publisher: string
  year?: number | null
  rating?: number | null
  status: string
  itemCountLabel: string
  tags: string[]
  summary: string
  obiTagline: string
  /** 书衣的局部套印色，不参与场景照明 */
  accent: string
  secondaryAccent: string
  bgPrimary: string
  bgSecondary: string
  /** 真实后端封面 URL（若有） */
  coverUrl?: string | null
  /** 典藏示例的程序化插画类型 */
  artKind?: CoverArtKind
  /** 模拟章节列表（用于示例弹窗预览） */
  sampleChapters?: string[]
}

export const MANGA_STATUS_TEXT: Record<string, { label: string; color: string }> = {
  ongoing: { label: '连载中', color: '#38bdf8' },
  completed: { label: '已完结', color: '#34d399' },
  hiatus: { label: '休刊中', color: '#fbbf24' },
  cancelled: { label: '已停刊', color: '#f87171' },
  unknown: { label: '收藏版', color: '#a78bfa' },
}

/** 封面纸色、套印色及文字油墨。馆藏缺图时与典藏示例共用同一套色谱。 */
export const PRINT_PALETTES: Record<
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
  const count = Math.max(series.item_count || 0, 1)

  return {
    id: `series-${series.id}`,
    seriesId: series.id,
    isShowcase: false,
    title: displayTitle,
    subtitle,
    volumeLabel: series.item_count > 0 ? `${series.item_count} 卷/话` : '已入库',
    volumeNumber: String(count).padStart(2, '0'),
    author: series.authors?.length ? series.authors.join(' / ') : '未知作者',
    publisher: series.publisher || series.metadata_source || 'MangaPilot Library',
    year: series.year,
    rating: series.rating,
    status: series.status || 'unknown',
    itemCountLabel: `${series.item_count || 0} 卷/话`,
    tags: series.tags?.slice(0, 4) || [],
    summary: series.summary || '点击进入详情页，查看卷话清单、在线刮削元数据或编辑 ComicInfo.xml。',
    obiTagline: series.metadata_locked ? '已锁定元数据 · 馆藏精装' : '本地书架 · 实时同步',
    ...PRINT_PALETTES[artKind],
    coverUrl: series.cover_url,
    artKind,
  }
}
