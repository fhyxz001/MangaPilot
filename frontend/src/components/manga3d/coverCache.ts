import { resolveQuality, type Quality } from './shelfState'

// 只计已解码原图的 RGBA 字节，书衣和书脊的 GPU 贴图由各自的使用方管理。
const budgets = { low: 24, standard: 48, high: 96 }
const maxRequests = 8
const timeoutMs = 10000
type Receiver = (image: HTMLImageElement | null) => void
interface Subscription {
  priority: number
  done?: Receiver
}
interface Job {
  url: string
  subscribers: Set<Subscription>
  stop?: (abort: boolean) => void
}

/** 全屏书架会话独占：完整 URL 只作内存键，不跨会话保存云端签名。 */
export function createCoverCache() {
  const images = new Map<string, { image: HTMLImageElement; bytes: number }>()
  const jobs = new Map<string, Job>()
  let budget = budgets.standard * 1024 * 1024
  let bytes = 0
  let running = 0
  let scheduled = false
  let paused = false
  let disposed = false
  let handoff: ReturnType<typeof setTimeout> | undefined

  function trim() {
    for (const [url, entry] of images) {
      if (bytes <= budget) break
      images.delete(url)
      bytes -= entry.bytes
    }
  }

  // 即便命中也等调用方拿到退订函数。一个消费者取消或抛错不影响其他消费者。
  function deliver(sub: Subscription, image: HTMLImageElement | null) {
    queueMicrotask(() => {
      const done = sub.done
      sub.done = undefined
      if (!disposed) done?.(image)
    })
  }

  function start(job: Job) {
    const image = new Image()
    running++
    const timer = window.setTimeout(() => finish(false), timeoutMs)
    job.stop = abort => {
      running--
      window.clearTimeout(timer)
      image.onload = image.onerror = null
      if (abort) image.removeAttribute('src')
    }
    function finish(loaded: boolean) {
      if (jobs.get(job.url) !== job) return
      jobs.delete(job.url)
      const size = image.naturalWidth * image.naturalHeight * 4
      const success = loaded && size > 0
      job.stop?.(!success)
      if (success && size <= budget) {
        images.set(job.url, { image, bytes: size })
        bytes += size
        trim()
      }
      for (const sub of job.subscribers) deliver(sub, success ? image : null)
      schedule()
    }
    image.crossOrigin = 'anonymous'
    image.decoding = 'async'
    image.onload = () => finish(true)
    image.onerror = () => finish(false)
    image.src = job.url
  }

  // 同一轮 Vue 卸载/挂载可接续原请求。先清理无人使用的任务，再按剩余订阅的最高优先级补位。
  function flush() {
    scheduled = false
    if (disposed) return
    const queue: { job: Job; priority: number }[] = []
    for (const job of jobs.values()) {
      if (!job.subscribers.size) {
        // 新场景须等异步组件挂载和首帧裁剪后才知道需要哪些书。仅接续已发出的请求。
        if (job.stop && handoff !== undefined) continue
        jobs.delete(job.url)
        job.stop?.(true)
      } else if (!paused && !job.stop) {
        let priority = Infinity
        for (const sub of job.subscribers) priority = Math.min(priority, sub.priority)
        queue.push({ job, priority })
      }
    }
    queue.sort((a, b) => a.priority - b.priority)
    for (const { job } of queue) {
      if (running >= maxRequests) break
      start(job)
    }
  }
  function schedule() {
    if (scheduled || disposed) return
    scheduled = true
    queueMicrotask(flush)
  }

  /** 数字越小越优先；每次调用独立退订，同一图片在书脊、展台、封面间共享。 */
  function request(url: string, priority: number, done: Receiver) {
    if (disposed) return () => {}
    const sub: Subscription = { priority, done }
    const cached = images.get(url)
    if (cached) {
      images.delete(url)
      images.set(url, cached)
      deliver(sub, cached.image)
    } else {
      let job = jobs.get(url)
      if (!job) {
        job = { url, subscribers: new Set() }
        jobs.set(url, job)
      }
      job.subscribers.add(sub)
      schedule()
    }
    return () => {
      sub.done = undefined
      if (jobs.get(url)?.subscribers.delete(sub)) schedule()
    }
  }

  return {
    request,
    bridge() {
      if (!running || disposed) return
      clearTimeout(handoff)
      handoff = setTimeout(() => {
        handoff = undefined
        schedule()
      }, 280)
    },
    setQuality(quality: Quality) {
      budget = budgets[resolveQuality(quality)] * 1024 * 1024
      trim()
    },
    setPaused(value: boolean) {
      paused = value
      if (!paused) schedule()
    },
    dispose() {
      disposed = true
      clearTimeout(handoff)
      for (const job of jobs.values()) job.stop?.(true)
      jobs.clear()
      images.clear()
      bytes = 0
    },
  }
}

/** 主视口持有，场景只退订自己的请求。 */
export type CoverCache = Omit<ReturnType<typeof createCoverCache>, 'bridge'>
