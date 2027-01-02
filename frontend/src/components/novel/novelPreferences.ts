import { reactive, watch } from 'vue'

/** 阅读器侧栏的分类。 */
export type NovelPanelTab = 'toc' | 'marks' | 'search' | 'settings'

/** 文字阅读偏好，保存在当前浏览器，对所有轻小说生效。 */
export interface NovelPreferences {
  /** 分页布局在宽屏上自动使用双栏。 */
  layout: 'page' | 'scroll'
  theme: 'paper' | 'sepia' | 'green' | 'gray' | 'night'
  font: 'system' | 'serif' | 'kai'
  /** 字号，像素。 */
  size: number
  /** 行高的百分比。 */
  leading: number
  /** 段间距，以字号的百分比计。 */
  spacing: number
  /** 单栏正文的最大宽度，像素。 */
  width: number
  indent: boolean
  justify: boolean
}

export const themes: { value: NovelPreferences['theme']; title: string; background: string; color: string }[] = [
  { value: 'paper', title: '纸白', background: '#ffffff', color: '#1b1b1b' },
  { value: 'sepia', title: '米黄', background: '#f4ecd8', color: '#3b3226' },
  { value: 'green', title: '豆绿', background: '#dfeede', color: '#233528' },
  { value: 'gray', title: '深灰', background: '#333335', color: '#d2d2d2' },
  { value: 'night', title: '夜间', background: '#101010', color: '#a6a6a6' },
]

export const fonts: { value: NovelPreferences['font']; title: string; family: string }[] = [
  { value: 'system', title: '系统字体', family: 'inherit' },
  {
    value: 'serif',
    title: '宋体',
    family: '"Noto Serif SC", "Source Han Serif SC", "Songti SC", "Yu Mincho", SimSun, serif',
  },
  { value: 'kai', title: '楷体', family: '"LXGW WenKai", "Kaiti SC", STKaiti, KaiTi, serif' },
]

/** 数值偏好的调节范围，设置面板和读取校验共用。 */
export const ranges = {
  size: { min: 14, max: 34, step: 1 },
  leading: { min: 130, max: 260, step: 10 },
  spacing: { min: 0, max: 150, step: 10 },
  width: { min: 420, max: 1000, step: 20 },
}

const storageKey = 'mp-novel-reader-v1'
const defaults: NovelPreferences = {
  layout: 'page',
  theme: 'paper',
  font: 'serif',
  size: 19,
  leading: 180,
  spacing: 40,
  width: 680,
  indent: true,
  justify: true,
}

function restore(): NovelPreferences {
  const result = { ...defaults }
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || 'null')
    if (!saved || typeof saved !== 'object') return result
    if (['page', 'scroll'].includes(saved.layout)) result.layout = saved.layout
    if (themes.some(theme => theme.value === saved.theme)) result.theme = saved.theme
    if (fonts.some(font => font.value === saved.font)) result.font = saved.font
    for (const key of Object.keys(ranges) as (keyof typeof ranges)[]) {
      const value = saved[key]
      if (Number.isInteger(value) && value >= ranges[key].min && value <= ranges[key].max) result[key] = value
    }
    if (typeof saved.indent === 'boolean') result.indent = saved.indent
    if (typeof saved.justify === 'boolean') result.justify = saved.justify
  } catch {
    // 存储损坏或不可用时使用默认设置。
  }
  return result
}

/** 每次进入阅读器重新读取，其他标签页的修改也能生效。 */
export function useNovelPreferences() {
  const preferences = reactive(restore())
  watch(preferences, value => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(value))
    } catch {
      // 无法保存时设置仅在本次阅读生效。
    }
  })
  return preferences
}
