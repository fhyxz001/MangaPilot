import { onActivated, onMounted, ref, shallowRef } from 'vue'
import { mangaApi } from '@/api/manga'

/** 统计与首页共用聚合接口，避免将不完整的响应当成空书库。 */
export function useLibraryDashboard() {
  return useMangaPanel(async () => {
    const stats = await mangaApi.getDashboard()
    if (!Array.isArray(stats?.daily) || !Array.isArray(stats.ranking)) throw new Error('统计数据不完整')
    return stats
  })
}

/** 各画格独立加载，刷新失败时保留上一次成功结果。首次激活与挂载共用在途请求。 */
export function useMangaPanel<T>(load: () => Promise<T>) {
  const data = shallowRef<T>()
  const loading = ref(false)
  const failed = ref(false)
  async function refresh() {
    if (loading.value) return
    loading.value = true
    failed.value = false
    try {
      data.value = await load()
    } catch {
      failed.value = true
    } finally {
      loading.value = false
    }
  }
  onMounted(refresh)
  onActivated(refresh)
  return { data, loading, failed, refresh }
}
