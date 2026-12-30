import { ref } from 'vue'
import { exploreApi } from '@/api/manga'

/** 探索页与站点设置共用同一读写契约；站点设置无需回显已保存的值。 */
export function useExploreSettings(showValue = false) {
  const cookieConfigured = ref(false)
  const cookieValue = ref('')
  let sequence = 0

  async function refreshCookie(save = false) {
    const request = ++sequence
    const settings = save ? await exploreApi.saveSettings(cookieValue.value.trim()) : await exploreApi.getSettings()
    if (request !== sequence) return
    cookieConfigured.value = settings.cookie_configured
    if (showValue || save) cookieValue.value = showValue ? settings.cookie || '' : ''
  }
  return { cookieConfigured, cookieValue, refreshCookie }
}
