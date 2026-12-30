/** 兼容旧版全局偏好；缩放仅在启用单部偏好时跨卷保留。 */
export interface Preferences {
  mode: 'single' | 'double' | 'scroll'
  fit: 'screen' | 'width' | 'original'
  tone: 'night' | 'paper' | 'gray'
  rtl: boolean
  zoom: number
}
export const defaults: Preferences = { mode: 'single', fit: 'screen', tone: 'night', rtl: false, zoom: 100 }
export const prefKey = 'mp-reader-settings-v1'

export function readPreferences(key: string): Preferences | undefined {
  try {
    const pref = JSON.parse(localStorage.getItem(key) || 'null')
    if (!pref || typeof pref !== 'object' || Array.isArray(pref)) return
    return {
      mode: ['single', 'double', 'scroll'].includes(pref.mode) ? pref.mode : defaults.mode,
      fit: ['screen', 'width', 'original'].includes(pref.fit) ? pref.fit : defaults.fit,
      tone: ['night', 'paper', 'gray'].includes(pref.tone) ? pref.tone : defaults.tone,
      rtl: pref.rtl === true,
      zoom: Number.isInteger(pref.zoom) && pref.zoom >= 50 && pref.zoom <= 250 ? pref.zoom : defaults.zoom,
    }
  } catch {
    return undefined
  }
}
