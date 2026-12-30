import { onDeactivated, onScopeDispose, ref } from 'vue'
import api from '@/api'
import type { SuwayomiManga, SuwayomiSettings, SuwayomiSource } from '@/api/mangaSuwayomi'

/** 聚合检索仅使用可选的 Suwayomi 数据，不影响站点请求、查重或全局离线判断。 */
export function useSuwayomiSearch() {
  const books = ref<SuwayomiManga[]>([])
  const loading = ref(false)
  const partial = ref(false)
  let active: AbortController | undefined

  function cancel() {
    active?.abort()
    active = undefined
    loading.value = false
  }
  function clear() {
    cancel()
    books.value = []
    partial.value = false
  }
  onScopeDispose(cancel)
  onDeactivated(cancel)

  async function search(keyword: string) {
    clear()
    const controller = new AbortController()
    active = controller
    const { signal } = controller
    const quiet = { signal, feedback: 'silent' as const, skipConnectionTracking: true, timeout: 5000 }
    loading.value = true
    // 独立总时限和有限并发，防止大量慢扩展占满浏览器的同源连接。
    const timer = setTimeout(() => controller.abort(), 15000)
    try {
      const config = await api.get<SuwayomiSettings>('manga/suwayomi/settings', quiet)
      if (signal.aborted || !config?.enabled || !config.base_url) return
      const sources = await api.get<SuwayomiSource[]>('manga/suwayomi/sources', quiet)
      const pending = new Map(sources.filter(s => s.id).map(s => [s.id, s])).values()
      const seen = new Set<string>()
      async function worker() {
        for (const source of pending) {
          if (signal.aborted) return
          try {
            const data = await api.get<{ items: SuwayomiManga[] }>('manga/suwayomi/search', {
              ...quiet,
              params: { source_id: source.id, q: keyword, mode: 'search', page: 1 },
            })
            if (signal.aborted) return
            for (const book of data.items) {
              const key = `${source.id}:${book.id}`
              if (!book.id || !book.title || seen.has(key)) continue
              seen.add(key)
              books.value.push({ ...book, source_id: source.id, source_name: source.name })
            }
          } catch {
            if (active === controller) partial.value = true
          }
        }
      }
      await Promise.all(Array.from({ length: Math.min(3, sources.length) }, worker))
    } catch {
      // 服务未连接或不可访问时，保持普通站点搜索体验。
    } finally {
      clearTimeout(timer)
      if (active === controller) {
        loading.value = false
        active = undefined
      }
    }
  }
  return { books, loading, partial, search, clear }
}
