import { shallowRef } from 'vue'
import api from '@/api'

/** 用户词典只参与显示，筛选和保存始终使用原文。 */
export interface EhOptions {
  language: 'zh' | 'en' | 'both'
  configured: boolean
  dictionary: Record<string, string>
}

/** 刮削任务快照；人工待确认和失败共享分页。 */
export interface EhQueue {
  paused: boolean
  counts: Record<'pending' | 'running' | 'failed' | 'review' | 'done', number>
  items: {
    id: number
    name: string
    reason: string
    candidates: { title: string; page_count: number; source_url: string }[]
  }[]
}

const options = shallowRef<EhOptions>()
let loading: Promise<EhOptions> | undefined
export const ehRevision = shallowRef(0)

/** 同页的书架和详情复用词典，服务暂不可用时保持原文。 */
export async function loadEhSettings() {
  loading ??= api.get<EhOptions>('doujin/eh/settings', { feedback: 'silent' })
  try {
    const data = await loading
    options.value = data
    return data
  } finally {
    loading = undefined
  }
}

/** 保存时不发送未修改的凭据。 */
export async function saveEhSettings(
  language: EhOptions['language'],
  cookie?: string,
  dictionary?: EhOptions['dictionary'],
) {
  options.value = await api.post<EhOptions>('doujin/eh/settings', { language, cookie, dictionary })
  return options.value
}

/** 解析 EhTagTranslation Database 的 db.text.json / db.raw.json。 */
export function parseEhDictionary(text: string): Record<string, string> {
  const source = JSON.parse(text)
  const dictionary: Record<string, string> = {}
  for (const group of source.data) {
    if (typeof group.namespace !== 'string' || !group.data) continue
    for (const [key, entry] of Object.entries(group.data)) {
      const name = (entry as { name?: unknown } | null)?.name
      if (typeof name === 'string' && name.trim()) dictionary[`${group.namespace}:${key}`.toLowerCase()] = name.trim()
    }
  }
  if (!Object.keys(dictionary).length) throw new Error('词典为空')
  return dictionary
}

/** 响应式显示标签：缺失译名回退原文。 */
export function useEhTags() {
  if (!options.value) void loadEhSettings().catch(() => undefined)
  function formatTag(namespace: string, value: string) {
    const data = options.value
    const name = data?.dictionary?.[`${namespace}:${value}`.toLowerCase()]
    if (!name || !data || data.language === 'en' || name === value) return value
    return data.language === 'zh' ? name : `${name} · ${value}`
  }
  return { formatTag }
}

/** 单本或批量入队后通知队列面板刷新。 */
export async function enqueueEh(ids: number[], url?: string) {
  const result = await api.post<{ queued: number }>('doujin/eh/queue', { ids, url })
  ehRevision.value++
  return result
}

/** 读取待确认列表以及进度快照。 */
export function ehStatus(page: number) {
  return api.get<EhQueue>('doujin/eh/queue', { params: { page }, feedback: 'silent' })
}

/** 队列操作在当前作品处理结束后生效。 */
export function ehControl(action: 'pause' | 'resume' | 'retry') {
  return api.post(`doujin/eh/queue/${action}`, {})
}
