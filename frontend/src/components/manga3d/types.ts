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
  /** 主题强调色（用于动态聚光灯、光晕、底部反射与 UI 高亮） */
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

const FALLBACK_PALETTES = [
  { accent: '#f59e0b', secondary: '#fef3c7', bg1: '#0f1018', bg2: '#2d1c0c' },
  { accent: '#ef4444', secondary: '#fecaca', bg1: '#140c10', bg2: '#3a1118' },
  { accent: '#22d3ee', secondary: '#f472b6', bg1: '#08121f', bg2: '#1b1033' },
  { accent: '#3b82f6', secondary: '#93c5fd', bg1: '#091529', bg2: '#133052' },
  { accent: '#10b981', secondary: '#a7f3d0', bg1: '#091a16', bg2: '#163d31' },
  { accent: '#a855f7', secondary: '#e9d5ff', bg1: '#140d21', bg2: '#341954' },
  { accent: '#f97316', secondary: '#fed7aa', bg1: '#17100c', bg2: '#3d1f0e' },
]

const ART_KINDS: CoverArtKind[] = [
  'eclipse',
  'torii',
  'cyber',
  'wave',
  'forest',
  'sakura',
  'mecha',
  'crystal',
  'origami',
  'katana',
  'astrolabe',
  'train',
  'bamboo',
]

export function mapSeriesToShelfBook(series: MangaSeries, index: number): ShelfBookData {
  const palette = FALLBACK_PALETTES[index % FALLBACK_PALETTES.length]
  const displayTitle = series.title_zh || series.title
  const subtitle =
    series.title_ja || series.title_en || (series.title !== displayTitle ? series.title : undefined)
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
    accent: palette.accent,
    secondaryAccent: palette.secondary,
    bgPrimary: palette.bg1,
    bgSecondary: palette.bg2,
    coverUrl: series.cover_url,
    artKind: ART_KINDS[index % ART_KINDS.length],
  }
}
