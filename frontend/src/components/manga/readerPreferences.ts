/** 兼容旧版全局偏好；缩放仅在启用单部偏好时跨卷保留。 */
export interface Preferences {
  mode: 'single' | 'double' | 'scroll'
  fit: 'screen' | 'width' | 'original'
  tone: 'night' | 'paper' | 'gray'
  rtl: boolean
  zoom: number
  /** 双页布局下首页单独显示，后续页码按实体书的左右页配对。 */
  cover: boolean
  /** 单页和双页布局自动裁去白边或黑边。 */
  crop: boolean
  /** 画面亮度百分比，只调暗不增亮。 */
  brightness: number
  /** 护眼暖色强度百分比。 */
  warmth: number
}
export const defaults: Preferences = {
  mode: 'single',
  fit: 'screen',
  tone: 'night',
  rtl: false,
  zoom: 100,
  cover: true,
  crop: false,
  brightness: 100,
  warmth: 0,
}
export const prefKey = 'mp-reader-settings-v1'

function integer(value: unknown, minimum: number, maximum: number, fallback: number) {
  return Number.isInteger(value) && Number(value) >= minimum && Number(value) <= maximum ? Number(value) : fallback
}

export function readPreferences(key: string): Preferences | undefined {
  try {
    const pref = JSON.parse(localStorage.getItem(key) || 'null')
    if (!pref || typeof pref !== 'object' || Array.isArray(pref)) return
    return {
      mode: ['single', 'double', 'scroll'].includes(pref.mode) ? pref.mode : defaults.mode,
      fit: ['screen', 'width', 'original'].includes(pref.fit) ? pref.fit : defaults.fit,
      tone: ['night', 'paper', 'gray'].includes(pref.tone) ? pref.tone : defaults.tone,
      rtl: pref.rtl === true,
      zoom: integer(pref.zoom, 50, 250, defaults.zoom),
      cover: typeof pref.cover === 'boolean' ? pref.cover : defaults.cover,
      crop: pref.crop === true,
      brightness: integer(pref.brightness, 20, 100, defaults.brightness),
      warmth: integer(pref.warmth, 0, 60, defaults.warmth),
    }
  } catch {
    return undefined
  }
}
