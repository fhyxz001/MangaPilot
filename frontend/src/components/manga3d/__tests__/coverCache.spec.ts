import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createCoverCache, type CoverCache } from '../coverCache'

const requests: TestImage[] = []
class TestImage {
  src = ''
  naturalWidth = 1024
  naturalHeight = 1024
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  removeAttribute = vi.fn()
  constructor() {
    requests.push(this)
  }
}
let cache: CoverCache
beforeEach(() => {
  requests.length = 0
  vi.stubGlobal('Image', TestImage)
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  cache = createCoverCache()
})
afterEach(() => {
  cache.dispose()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('焦点提升同 URL 的排队优先级，最多八个在途，暂停期间不补位', async () => {
  const receive = vi.fn()
  for (const name of ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i']) cache.request(name, 2, receive)
  const cancel = cache.request('i', 0, receive)
  await Promise.resolve()
  expect(requests.map(image => image.src)).toEqual(['i', 'a', 'b', 'c', 'd', 'e', 'f', 'g'])
  cancel()
  cache.setPaused(true)
  requests[0].onload!()
  await Promise.resolve()
  expect(receive).toHaveBeenCalledExactlyOnceWith(requests[0])
  expect(requests).toHaveLength(8)
  cache.setPaused(false)
  await Promise.resolve()
  expect(requests[8].src).toBe('h')
})

it('跨场景同轮退订再订阅保留在途资源，异步命中可取消', async () => {
  const first = vi.fn()
  const second = vi.fn()
  const leave = cache.request('a', 1, first)
  await Promise.resolve()
  leave()
  cache.request('a', 0, second)
  await Promise.resolve()
  expect(requests).toHaveLength(1)
  requests[0].onload!()
  await Promise.resolve()
  expect(first).not.toHaveBeenCalled()
  expect(second).toHaveBeenCalledExactlyOnceWith(requests[0])
  cache.request('a', 0, first)()
  cache.request('a', 1, second)
  expect(second).toHaveBeenCalledTimes(1)
  await Promise.resolve()
  expect(first).not.toHaveBeenCalled()
  expect(second).toHaveBeenCalledTimes(2)
  expect(requests).toHaveLength(1)
})

it('最后一个消费者离开后中止，迟到结果不污染同名新请求，关闭清理待派发结果', async () => {
  const done = vi.fn()
  const leave = cache.request('a', 0, done)
  await Promise.resolve()
  const late = requests[0].onload!
  leave()
  await Promise.resolve()
  expect(requests[0].removeAttribute).toHaveBeenCalledWith('src')
  cache.request('a', 0, done)
  cache.request('b', 1, done)
  await Promise.resolve()
  late()
  await Promise.resolve()
  expect(done).not.toHaveBeenCalled()
  requests[1].onload!()
  cache.dispose()
  await Promise.resolve()
  expect(requests[2].removeAttribute).toHaveBeenCalledWith('src')
  expect(vi.getTimerCount()).toBe(0)
  expect(done).not.toHaveBeenCalled()
})

it('加载失败和超时都返回空结果且不缓存失败', async () => {
  const done = vi.fn()
  cache.request('bad', 0, done)
  cache.request('slow', 1, done)
  await Promise.resolve()
  requests[0].onerror!()
  vi.advanceTimersByTime(10000)
  await Promise.resolve()
  expect(done.mock.calls).toEqual([[null], [null]])
  cache.request('bad', 0, done)
  await Promise.resolve()
  expect(requests).toHaveLength(3)
})

it('按最近访问顺序和解码字节降档淘汰，超过预算的单图只派发不挤出其他图', async () => {
  const done = vi.fn()
  for (const name of ['a', 'b', 'c']) cache.request(name, 0, done)
  await Promise.resolve()
  for (const image of requests) {
    image.naturalHeight = 3072 // 每张 12 MiB，低画质的 24 MiB 预算只能容纳两张。
    image.onload!()
  }
  await Promise.resolve()
  cache.request('a', 0, done)
  cache.setQuality('low')
  cache.request('large', 0, done)
  await Promise.resolve()
  requests[3].naturalHeight = 6145 // 刚好超过 24 MiB，不应挤出已缓存的两张图。
  requests[3].onload!()
  await Promise.resolve()
  expect(done).toHaveBeenLastCalledWith(requests[3])
  for (const name of ['a', 'b', 'c', 'large']) cache.request(name, 0, done)
  await Promise.resolve()
  expect(requests.slice(4).map(image => image.src)).toEqual(['b', 'large'])
})
