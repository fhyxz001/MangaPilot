import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import * as THREE from 'three'
import { describe, expect, it, vi } from 'vitest'
import MangaShelf3D from '../MangaShelf3D.vue'
import { createBookProjection } from '../nearBookLod'
import {
  clampArcSpread,
  clampSensitivity,
  isDiscreteWheelTick,
  spineDockResponse,
  tapTolerance,
} from '../shelfMotion'
import type { ShelfBookData } from '../types'

vi.mock('../coverArt', () => ({
  generateSpineCanvas: () => document.createElement('canvas'),
  generateFrontCoverCanvas: () => document.createElement('canvas'),
  isUnreadBook: () => false,
}))

function createBooks(): ShelfBookData[] {
  const local: ShelfBookData = {
    id: '1',
    seriesId: 1,
    title: '灯塔',
    author: '林川',
    volumeLabel: '3 卷',
    volumeNumber: '03',
    summary: '一次海边旅行',
    publisher: '出版社',
    progress: 0.5,
    artKind: 'wave',
    accent: '#aaa',
    secondaryAccent: '#bbb',
    bgPrimary: '#ccc',
    bgSecondary: '#ddd',
  }
  return [
    local,
    {
      ...local,
      id: '2',
      seriesId: 2,
      title: '海风',
      source: '115',
      summary: '/private/library/book.zip',
      publisher: '云书架',
    },
  ]
}

function setupFallbackEnv() {
  const context = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView')
  const scroll = vi.fn()
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scroll })
  return {
    scroll,
    restore() {
      context.mockRestore()
      if (originalScroll) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', originalScroll)
      else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
    },
  }
}

it('降级书脊仅抬升当前书并提示书名和卷号，点击才选书，离开或切换模式时收起', async () => {
  const env = setupFallbackEnv()
  const books = createBooks()
  const wrapper = mount(MangaShelf3D, { props: { books, layoutMode: 'spine' } })
  try {
    await nextTick()
    const [first, second] = wrapper.findAll('.fallback-book')
    await first.trigger('mouseenter')
    expect(first.classes()).toContain('is-peak')
    const hint = wrapper.get('[role="status"]')
    expect(hint.text()).toContain('灯塔')
    expect(hint.text()).toContain('3 卷')
    expect(hint.text()).toContain('50%')
    expect(hint.text()).not.toContain('一次海边旅行')
    expect(hint.find('progress').exists()).toBe(false)
    expect(hint.find('.spine-card__thumb').exists()).toBe(true)
    expect(wrapper.emitted('select')).toBeUndefined()
    await first.trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual([books[0], 0])
    await first.trigger('mouseleave')
    expect(wrapper.find('.spine-card').exists()).toBe(false)
    await second.trigger('focus')
    expect(wrapper.get('.spine-card').text()).toContain('海风')
    expect(wrapper.get('.spine-card').text()).not.toContain('/private/')
    env.scroll.mockClear()
    await wrapper.setProps({ layoutMode: 'gallery', focusId: '2' })
    await nextTick()
    expect(wrapper.find('.spine-card').exists()).toBe(false)
    // 模式和目标同帧改变时，不要先滚到旧书或在下一帧再次跳动。
    expect(env.scroll.mock.contexts).toEqual([wrapper.findAll('.fallback-book')[1].element])
    expect(wrapper.emitted('center-change')?.at(-1)).toEqual([books[1]])
    await wrapper.setProps({ layoutMode: 'arc' })
    expect(env.scroll.mock.contexts.at(-1)).toBe(wrapper.findAll('.fallback-book')[1].element)
    expect(wrapper.emitted('select')).toHaveLength(1)
  } finally {
    wrapper.unmount()
    env.restore()
  }
})

describe('MangaShelf3D interactions and decoupled motion', () => {
  it('右键 contextmenu 与触摸长按 500ms 触发 quick，移动超容差或提前松开/卸载会取消', async () => {
    vi.useFakeTimers()
    const env = setupFallbackEnv()
    const books = createBooks()
    books[0].coverUrl = 'https://example.com/cover-1.jpg'
    const wrapper = mount(MangaShelf3D, { props: { books, layoutMode: 'spine' } })
    try {
      await nextTick()
      const [first, second] = wrapper.findAll('.fallback-book')

      // Right-click contextmenu triggers quick and prevents native menu
      await first.trigger('contextmenu', { clientX: 120, clientY: 80 })
      expect(wrapper.emitted('quick')?.[0]).toEqual([books[0], { x: 120, y: 80 }])

      // Cover thumbnail renders img when coverUrl is available
      await first.trigger('mouseenter')
      expect(wrapper.get('.spine-card img.spine-card__thumb').attributes('src')).toBe(books[0].coverUrl)

      // Touch long-press with small jitter (<= 12px) triggers at 500ms and suppresses trailing click
      await second.trigger('pointerdown', { pointerType: 'touch', pointerId: 1, clientX: 200, clientY: 150 })
      await second.trigger('pointermove', { pointerType: 'touch', pointerId: 1, clientX: 208, clientY: 153 })
      vi.advanceTimersByTime(499)
      expect(wrapper.emitted('quick')).toHaveLength(1)
      vi.advanceTimersByTime(1)
      expect(wrapper.emitted('quick')).toHaveLength(2)
      expect(wrapper.emitted('quick')?.[1]).toEqual([books[1], { x: 200, y: 150 }])
      await second.trigger('pointerup', { pointerType: 'touch', pointerId: 1, clientX: 208, clientY: 153 })
      await second.trigger('click')
      expect(wrapper.emitted('select')).toBeUndefined()

      // Moving past touch tolerance (> 12px) cancels long-press
      await first.trigger('pointerdown', { pointerType: 'touch', pointerId: 2, clientX: 100, clientY: 100 })
      await first.trigger('pointermove', { pointerType: 'touch', pointerId: 2, clientX: 115, clientY: 100 })
      vi.advanceTimersByTime(600)
      expect(wrapper.emitted('quick')).toHaveLength(2)

      // Early pointerup cancels long-press
      await first.trigger('pointerdown', { pointerType: 'touch', pointerId: 3, clientX: 100, clientY: 100 })
      vi.advanceTimersByTime(250)
      await first.trigger('pointerup', { pointerType: 'touch', pointerId: 3, clientX: 100, clientY: 100 })
      vi.advanceTimersByTime(400)
      expect(wrapper.emitted('quick')).toHaveLength(2)

      // Unmount cancels pending timer cleanly
      const onQuick = vi.fn()
      const tempWrapper = mount(MangaShelf3D, { props: { books, layoutMode: 'spine', onQuick } })
      await nextTick()
      await tempWrapper.findAll('.fallback-book')[0].trigger('pointerdown', {
        pointerType: 'touch',
        pointerId: 4,
        clientX: 50,
        clientY: 50,
      })
      tempWrapper.unmount()
      vi.advanceTimersByTime(600)
      expect(onQuick).not.toHaveBeenCalled()
      wrapper.unmount()
    } finally {
      env.restore()
      vi.useRealTimers()
    }
  })

  it('still 与 quality 解耦且仍尊重 prefers-reduced-motion', async () => {
    const env = setupFallbackEnv()
    const originalMatchMedia = window.matchMedia
    let changeHandler: ((e: { matches: boolean }) => void) | undefined
    const mql = {
      matches: false,
      addEventListener: vi.fn((_ev: string, fn: (e: { matches: boolean }) => void) => {
        changeHandler = fn
      }),
      removeEventListener: vi.fn(),
    }
    Object.defineProperty(window, 'matchMedia', { configurable: true, value: vi.fn(() => mql) })
    const books = createBooks()
    const wrapper = mount(MangaShelf3D, { props: { books, quality: 'low', still: false } })
    try {
      await nextTick()
      expect(wrapper.classes()).not.toContain('is-still')

      await wrapper.setProps({ quality: 'high', still: true })
      await nextTick()
      expect(wrapper.classes()).toContain('is-still')

      await wrapper.setProps({ still: false })
      await nextTick()
      expect(wrapper.classes()).not.toContain('is-still')

      mql.matches = true
      changeHandler?.({ matches: true })
      await nextTick()
      expect(wrapper.classes()).toContain('is-still')
    } finally {
      wrapper.unmount()
      Object.defineProperty(window, 'matchMedia', { configurable: true, value: originalMatchMedia })
      env.restore()
    }
  })

  it('暴露 focus(id) 与 resetView() 方法', async () => {
    const env = setupFallbackEnv()
    const books = createBooks()
    const wrapper = mount(MangaShelf3D, { props: { books, layoutMode: 'spine', focusId: '1' } })
    try {
      await nextTick()
      env.scroll.mockClear()
      const vm = wrapper.vm as unknown as { focus: (id: string) => void; resetView: () => void }
      vm.focus('2')
      expect(env.scroll.mock.contexts.at(-1)).toBe(wrapper.findAll('.fallback-book')[1].element)
      expect(wrapper.emitted('center-change')?.at(-1)).toEqual([books[1]])

      await wrapper.findAll('.fallback-book')[0].trigger('mouseenter')
      expect(wrapper.find('.spine-card').exists()).toBe(true)
      vm.resetView()
      await nextTick()
      expect(wrapper.find('.spine-card').exists()).toBe(false)
      expect(env.scroll.mock.contexts.at(-1)).toBe(wrapper.findAll('.fallback-book')[1].element)
    } finally {
      wrapper.unmount()
      env.restore()
    }
  })

  it('arc 模式下点击侧边书先居中聚焦，再次点击已居中书才触发 select', async () => {
    const env = setupFallbackEnv()
    const books = createBooks()
    const wrapper = mount(MangaShelf3D, { props: { books, layoutMode: 'arc', focusId: '1' } })
    try {
      await nextTick()
      const [, second] = wrapper.findAll('.fallback-book')
      env.scroll.mockClear()

      await second.trigger('click')
      expect(wrapper.emitted('select')).toBeUndefined()
      expect(env.scroll.mock.contexts.at(-1)).toBe(second.element)
      expect(wrapper.emitted('center-change')?.at(-1)).toEqual([books[1]])

      await second.trigger('click')
      expect(wrapper.emitted('select')).toHaveLength(1)
      expect(wrapper.emitted('select')?.[0]).toEqual([books[1], 1])
    } finally {
      wrapper.unmount()
      env.restore()
    }
  })

  it('shelfMotion 与 nearBookLod 辅助函数行为正确', () => {
    expect(tapTolerance('mouse')).toBe(5)
    expect(tapTolerance('pen')).toBe(6)
    expect(tapTolerance('touch')).toBe(12)

    expect(clampSensitivity(0.1)).toBe(0.4)
    expect(clampSensitivity(5)).toBe(2.5)
    expect(clampSensitivity(1.3)).toBe(1.3)
    expect(clampSensitivity(Number.NaN)).toBe(1)

    expect(clampArcSpread(0.2)).toBe(0.65)
    expect(clampArcSpread(2.4)).toBe(1.5)
    expect(clampArcSpread(1.1)).toBe(1.1)

    expect(spineDockResponse(0).scale).toBeGreaterThan(1)
    expect(spineDockResponse(1).push).toBeGreaterThan(0)
    expect(spineDockResponse(-1).push).toBeLessThan(0)
    expect(spineDockResponse(4)).toEqual({ scale: 1, push: 0 })

    expect(isDiscreteWheelTick({ deltaMode: 1, deltaX: 0, deltaY: 3 })).toBe(true)
    expect(isDiscreteWheelTick({ deltaMode: 0, deltaX: 0, deltaY: 100 })).toBe(true)
    expect(isDiscreteWheelTick({ deltaMode: 0, deltaX: 0, deltaY: 12 })).toBe(false)
    expect(isDiscreteWheelTick({ deltaMode: 0, deltaX: 100, deltaY: 100 })).toBe(false)

    const proj = createBookProjection()
    const camera = new THREE.PerspectiveCamera(22, 16 / 9, 0.1, 60)
    camera.position.set(0, 1, 5)
    camera.lookAt(0, 1, 0)
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
    const fakeRenderer = {
      getSize(target: THREE.Vector2) {
        return target.set(1440, 900)
      },
    } as THREE.WebGLRenderer
    const group = new THREE.Group()
    proj.begin(camera, fakeRenderer)
    expect(proj.level(group, { w: 1.2, h: 1.8, d: 0.3 }, false, false, false, 'close', true)).toBe('simple')
    expect(proj.level(group, { w: 1.2, h: 1.8, d: 0.3 }, false, false, false, 'close', false)).toBe('close')
  })
})
