import { ref, watch } from 'vue'

const STAY_MS = 3000
// 不大于工具栏高度，从边缘唤出后鼠标必然落在工具栏上。
const EDGE_PX = 48
const SCROLL_HIDE_PX = 120
const HINT_KEY = 'mp-reader-tools-hint'

export interface ReaderToolsOptions {
  /** 工具栏元素的选择器。 */
  bars: string
  /** 返回 true 时不自动隐藏，例如加载中、设置打开或有未同步提示。 */
  held: () => boolean
  /** 鼠标靠近下边缘时是否唤出工具栏。 */
  bottomEdge?: () => boolean
  /** 同一会话内首次隐藏时调用一次。 */
  onFirstHide?: () => void
}

/** 阅读器工具栏的停留计时、边缘唤出和焦点处理；监听器绑定在阅读器根元素上。 */
export function useReaderTools({ bars, held, bottomEdge = () => true, onFirstHide }: ReaderToolsOptions) {
  const tools = ref(true)
  const hovering = ref(false)
  const focused = ref(false)
  const dragging = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  let scrollMark = 0
  let hinted = false

  const inBar = (target: EventTarget | null) => target instanceof Element && !!target.closest(bars)
  // 获得焦点的按钮被移除或禁用时没有 focusout，需要同时核对当前焦点。
  const busy = () => held() || hovering.value || dragging.value || (focused.value && inBar(document.activeElement))

  function firstHide() {
    if (hinted) return false
    hinted = true
    try {
      if (sessionStorage.getItem(HINT_KEY)) return false
      sessionStorage.setItem(HINT_KEY, '1')
    } catch {
      // 存储不可用时退化为每次进入阅读器提示一次。
    }
    return true
  }

  function close() {
    clearTimeout(timer)
    tools.value = false
    // 焦点留在看不见的按钮上时，回车会误触发它。
    const focus = document.activeElement
    if (focus instanceof HTMLElement && inBar(focus)) focus.blur()
    if (firstHide()) onFirstHide?.()
  }

  /** 重新开始停留计时。 */
  function stayTools() {
    clearTimeout(timer)
    if (!tools.value) return
    timer = setTimeout(() => (busy() ? stayTools() : close()), STAY_MS)
  }

  function showTools() {
    tools.value = true
    stayTools()
  }

  /** 翻页等操作后立即隐藏；工具栏正在使用时保持显示。 */
  function hideTools() {
    if (tools.value && !busy()) close()
  }

  /** 读者主动点击画面，不受保持条件限制。 */
  function toggleTools() {
    if (tools.value) close()
    else showTools()
  }

  /** 失活或卸载时调用；关闭状态下不会再启动计时。 */
  function stopTools() {
    clearTimeout(timer)
    tools.value = hovering.value = focused.value = dragging.value = false
  }

  /** 程序改变滚动位置后调用，避免恢复进度被算成读者滚动。 */
  function markScroll(top: number) {
    scrollMark = top
  }

  function scrolled(top: number) {
    if (!tools.value || top < scrollMark) scrollMark = top
    else if (top - scrollMark > SCROLL_HIDE_PX) hideTools()
  }

  function keepInBar(e: Event) {
    if (inBar(e.target)) stayTools()
  }
  function release() {
    dragging.value = false
  }

  const toolsListeners = {
    click: keepInBar,
    input: keepInBar,
    pointerdown(e: PointerEvent) {
      dragging.value = e.target instanceof HTMLInputElement && inBar(e.target)
    },
    pointerup: release,
    pointercancel: release,
    pointermove(e: PointerEvent) {
      if (e.pointerType === 'touch') return
      if (!e.buttons) release()
      hovering.value =
        inBar(e.target) || e.clientY < EDGE_PX || (e.clientY > window.innerHeight - EDGE_PX && bottomEdge())
      if (hovering.value && !tools.value) showTools()
    },
    pointerleave() {
      hovering.value = false
    },
    focusin(e: FocusEvent) {
      if (!inBar(e.target)) return
      // 鼠标点过的按钮也会留下焦点，只有键盘焦点才占住工具栏。
      focused.value = (e.target as Element).matches(':focus-visible')
      if (!tools.value) showTools()
    },
    focusout() {
      focused.value = false
    },
  }

  // 占用状态变化后重新计时，避免刚移开鼠标或关闭设置就立刻收起。
  watch([held, hovering, focused, dragging], () => stayTools())

  return {
    tools,
    showTools,
    hideTools,
    toggleTools,
    stayTools,
    stopTools,
    markScroll,
    scrolled,
    toolsListeners,
  }
}
