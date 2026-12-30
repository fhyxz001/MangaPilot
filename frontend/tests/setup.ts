// 每个测试后恢复真实时钟，防止定时任务跨用例残留。
import { afterEach, vi } from 'vitest'

afterEach(() => {
  vi.useRealTimers()
})
