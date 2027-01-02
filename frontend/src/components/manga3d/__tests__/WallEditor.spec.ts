import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Placement } from '../modernBookstore/wallStickers'

const storageState = vi.hoisted(() => ({
  items: [] as Placement[],
  writes: [] as Placement[][],
}))

const drawLog = vi.hoisted(() => ({
  calls: [] as Array<{ canvas: HTMLCanvasElement; args: unknown[]; x: number; y: number }>,
}))

const mockMakeSticker = vi.hoisted(() =>
  vi.fn(async (placement: Placement) => {
    const canvas = document.createElement('canvas')
    canvas.width = 200
    canvas.height = placement.place === 'standee' ? 500 : 200
    const ctx = canvas.getContext('2d')!
    return {
      ...placement,
      place: placement.place ?? 'wall',
      kind: placement.kind ?? 'sticker',
      scale: placement.scale ?? 1,
      offset: placement.offset ?? 0,
      canvas,
      ctx,
    }
  }),
)

const mockWallStorage = vi.hoisted(() =>
  vi.fn(async (items?: Placement[]) => {
    if (items) {
      storageState.writes.push(items.map(item => ({ ...item })))
      storageState.items = items.map(item => ({ ...item }))
      return storageState.items
    }
    return storageState.items.map(item => ({ ...item }))
  }),
)

vi.mock('../modernBookstore/plaster', () => ({
  paintPlaster: vi.fn(),
}))

vi.mock('../modernBookstore/wallStickers', async () => {
  const actual = await vi.importActual<typeof import('../modernBookstore/wallStickers')>(
    '../modernBookstore/wallStickers',
  )
  return {
    ...actual,
    makeSticker: mockMakeSticker,
    wallStorage: mockWallStorage,
    importSticker: vi.fn(async (file: File) => new Blob([file], { type: 'image/webp' })),
  }
})

function createMockContext(canvas: HTMLCanvasElement) {
  let tx = 0
  let ty = 0
  const stack: Array<{ tx: number; ty: number }> = []
  return {
    canvas,
    fillStyle: '',
    strokeStyle: '',
    lineWidth: 1,
    font: '',
    textAlign: 'left',
    textBaseline: 'alphabetic',
    shadowColor: '',
    shadowBlur: 0,
    shadowOffsetY: 0,
    globalCompositeOperation: 'source-over',
    save: vi.fn(() => stack.push({ tx, ty })),
    restore: vi.fn(() => {
      const prev = stack.pop()
      if (prev) {
        tx = prev.tx
        ty = prev.ty
      }
    }),
    translate: vi.fn((x: number, y: number) => {
      tx += x
      ty += y
    }),
    rotate: vi.fn(),
    fillRect: vi.fn(),
    clearRect: vi.fn(),
    strokeRect: vi.fn(),
    beginPath: vi.fn(),
    closePath: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    arc: vi.fn(),
    ellipse: vi.fn(),
    roundRect: vi.fn(),
    fill: vi.fn(),
    stroke: vi.fn(),
    setLineDash: vi.fn(),
    fillText: vi.fn(),
    measureText: vi.fn((text: string) => ({ width: text.length * 8 })),
    createLinearGradient: vi.fn(() => ({ addColorStop: vi.fn() })),
    drawImage: vi.fn((...args: unknown[]) => {
      drawLog.calls.push({ canvas, args, x: tx, y: ty })
    }),
    getImageData: vi.fn(() => ({ data: new Uint8ClampedArray([255, 255, 255, 255]) })),
  }
}

function makeBlob(label: string) {
  return new Blob([label], { type: 'image/webp' })
}

let origGetContext: typeof HTMLCanvasElement.prototype.getContext
let origToDataURL: typeof HTMLCanvasElement.prototype.toDataURL
let origShowModal: (() => void) | undefined
let origClose: (() => void) | undefined
let origMatchMedia: typeof window.matchMedia | undefined
let narrowMatches = false

beforeEach(() => {
  storageState.items = []
  storageState.writes = []
  drawLog.calls = []
  narrowMatches = false

  origGetContext = HTMLCanvasElement.prototype.getContext
  origToDataURL = HTMLCanvasElement.prototype.toDataURL
  origShowModal = (HTMLDialogElement.prototype as Partial<HTMLDialogElement>).showModal
  origClose = (HTMLDialogElement.prototype as Partial<HTMLDialogElement>).close
  origMatchMedia = window.matchMedia

  const ctxCache = new WeakMap<HTMLCanvasElement, ReturnType<typeof createMockContext>>()
  HTMLCanvasElement.prototype.getContext = vi.fn(function (this: HTMLCanvasElement) {
    let ctx = ctxCache.get(this)
    if (!ctx) {
      ctx = createMockContext(this)
      ctxCache.set(this, ctx)
    }
    return ctx as unknown as RenderingContext
  }) as unknown as typeof HTMLCanvasElement.prototype.getContext

  HTMLCanvasElement.prototype.toDataURL = vi.fn(() => 'data:image/png;base64,stub')

  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.setAttribute('open', '')
    Object.defineProperty(this, 'open', { value: true, configurable: true })
  }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    Object.defineProperty(this, 'open', { value: false, configurable: true })
    this.dispatchEvent(new Event('close'))
  }

  window.matchMedia = vi.fn((query: string) => ({
    matches: query.includes('max-width: 780px') ? narrowMatches : false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia
})

afterEach(() => {
  HTMLCanvasElement.prototype.getContext = origGetContext
  HTMLCanvasElement.prototype.toDataURL = origToDataURL
  if (origShowModal) HTMLDialogElement.prototype.showModal = origShowModal
  else delete (HTMLDialogElement.prototype as Partial<HTMLDialogElement>).showModal
  if (origClose) HTMLDialogElement.prototype.close = origClose
  else delete (HTMLDialogElement.prototype as Partial<HTMLDialogElement>).close
  if (origMatchMedia) window.matchMedia = origMatchMedia
})

async function mountEditor(initialItems: Placement[] = []) {
  storageState.items = initialItems.map(item => ({ ...item }))
  const { default: WallEditor } = await import('../modernBookstore/WallEditor.vue')
  const wrapper = mount(WallEditor, {
    attachTo: document.body,
  })
  await flushPromises()
  const canvas = wrapper.find('canvas').element as HTMLCanvasElement
  canvas.setPointerCapture = vi.fn()
  vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 1024, 512))
  return { wrapper, canvas }
}

function getButton(wrapper: ReturnType<typeof mount>, label: string) {
  const btn = wrapper.findAll('button').find(node => node.text().includes(label))
  expect(btn, `expected button containing "${label}"`).toBeTruthy()
  return btn!
}

function dispatchPointer(canvas: HTMLCanvasElement, type: string, clientX: number, clientY: number, shiftKey = false) {
  const evt = new MouseEvent(type, { bubbles: true, cancelable: true, button: 0, clientX, clientY, shiftKey })
  Object.defineProperty(evt, 'pointerId', { value: 1 })
  canvas.dispatchEvent(evt)
}

describe('WallEditor', () => {
  it('supports clean open and close via back() and close()', async () => {
    const { wrapper } = await mountEditor()
    const vm = wrapper.vm as unknown as {
      open: (p?: 'wall' | 'standee') => void
      back: () => boolean
      close: () => boolean
    }

    expect(vm.back()).toBe(false)
    expect(vm.close()).toBe(false)

    vm.open('wall')
    await flushPromises()
    expect(wrapper.find('dialog').element.open).toBe(true)
    expect(wrapper.emitted('editing')?.at(-1)).toEqual([true])

    // Clean close skips unsaved confirmation prompt
    expect(vm.back()).toBe(true)
    await flushPromises()
    expect(wrapper.find('[role="alertdialog"]').exists()).toBe(false)
    expect(wrapper.find('dialog').element.open).toBe(false)
    expect(wrapper.emitted('editing')?.at(-1)).toEqual([false])
    expect(vm.back()).toBe(false)

    // close() delegates to back()
    vm.open('wall')
    await flushPromises()
    expect(vm.close()).toBe(true)
    await flushPromises()
    expect(wrapper.find('dialog').element.open).toBe(false)
    wrapper.unmount()
  })

  it('prompts unsaved confirmation when dirty and handles continue, discard, and save', async () => {
    const wallBlob = makeBlob('wall-1')
    const standeeBlob = makeBlob('standee-1')
    const { wrapper } = await mountEditor([
      { source: wallBlob, x: 400, y: 300, size: 300, angle: 0, kind: 'sticker', place: 'wall', scale: 1, offset: 0 },
      { source: standeeBlob, x: 1024, y: 500, size: 960, angle: 0, kind: 'acrylic', place: 'standee', scale: 1, offset: 0 },
    ])
    const vm = wrapper.vm as unknown as {
      open: (p?: 'wall' | 'standee') => void
      back: () => boolean
      getStandee: () => { scale: number; angle: number } | undefined
    }

    vm.open('standee')
    await flushPromises()
    mockWallStorage.mockClear()

    // Change height via preset button (180 cm) to dirty draft
    await getButton(wrapper, '180').trigger('click')
    await flushPromises()
    expect(wrapper.find('.status').text()).toContain('180 cm')

    // back() opens confirm dialog instead of closing
    expect(vm.back()).toBe(true)
    await flushPromises()
    const confirm = wrapper.find('[role="alertdialog"]')
    expect(confirm.exists()).toBe(true)
    expect(confirm.text()).toContain('当前布置尚未保存')
    expect(confirm.text()).toContain('继续编辑')
    expect(confirm.text()).toContain('放弃修改')
    expect(confirm.text()).toContain('保存并退出')

    // back() while confirm is open dismisses confirm and keeps editing
    expect(vm.back()).toBe(true)
    await flushPromises()
    expect(wrapper.find('[role="alertdialog"]').exists()).toBe(false)
    expect(wrapper.find('dialog').element.open).toBe(true)
    expect(wrapper.find('.status').text()).toContain('180 cm')

    // Cancel button triggers confirm; discard restores saved state without writing storage
    await getButton(wrapper, '取消').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alertdialog"]').exists()).toBe(true)
    await getButton(wrapper, '放弃修改').trigger('click')
    await flushPromises()
    expect(storageState.writes).toHaveLength(0)
    expect(wrapper.find('dialog').element.open).toBe(false)
    expect(wrapper.emitted('preview')?.at(-1)).toEqual([false])
    expect(wrapper.emitted('editing')?.at(-1)).toEqual([false])
    expect(wrapper.emitted('draft-standee')?.at(-1)?.[0]).toMatchObject({ scale: 1, angle: 0 })
    expect(vm.getStandee()?.scale).toBe(1)

    // Re-open, dirty draft, Esc opens confirm, save persists to storage
    vm.open('standee')
    await flushPromises()
    await getButton(wrapper, '200').trigger('click')
    await flushPromises()
    wrapper.find('dialog').element.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(wrapper.find('[role="alertdialog"]').exists()).toBe(true)
    await getButton(wrapper, '保存并退出').trigger('click')
    await flushPromises()
    expect(storageState.writes).toHaveLength(1)
    expect(vm.getStandee()?.scale).toBeCloseTo(200 / 168, 4)
    expect(wrapper.find('dialog').element.open).toBe(false)
    expect(wrapper.emitted('preview')?.at(-1)).toEqual([false])
    expect(wrapper.emitted('editing')?.at(-1)).toEqual([false])
    wrapper.unmount()
  })

  it('previews draft in 3D without writing storage, exits via back(), and restores saved board on discard', async () => {
    const wallBlob = makeBlob('wall-preview')
    const standeeBlob = makeBlob('standee-preview')
    const { wrapper } = await mountEditor([
      { source: wallBlob, x: 420, y: 300, size: 300, angle: 0, kind: 'sticker', place: 'wall', scale: 1, offset: 0 },
      { source: standeeBlob, x: 1024, y: 500, size: 960, angle: 0, kind: 'acrylic', place: 'standee', scale: 1, offset: 0 },
    ])
    const vm = wrapper.vm as unknown as {
      board: HTMLCanvasElement
      open: (p?: 'wall' | 'standee') => void
      back: () => boolean
      getStandee: () => { scale: number; angle: number } | undefined
      getDraftStandee: () => { scale: number; angle: number } | undefined
    }

    vm.open('wall')
    await flushPromises()

    // Select wall layer and nudge right with Shift+ArrowRight (+10px -> x = 430)
    await wrapper.find('.layer-row').trigger('click')
    wrapper
      .find('dialog')
      .element.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true }))
    await flushPromises()

    // Switch to standee tab and change height preset to 180 cm
    await getButton(wrapper, '等身立牌').trigger('click')
    await flushPromises()
    await getButton(wrapper, '180').trigger('click')
    await flushPromises()

    mockWallStorage.mockClear()
    drawLog.calls = []
    const refreshBefore = wrapper.emitted('refresh')?.length ?? 0

    // Enter scene preview
    await getButton(wrapper, '场景预览').trigger('click')
    await flushPromises()

    expect(mockWallStorage).not.toHaveBeenCalled()
    expect(storageState.writes).toHaveLength(0)
    expect(wrapper.find('dialog').element.open).toBe(false)
    expect(wrapper.find('.preview-bar').exists()).toBe(true)
    expect(wrapper.find('.preview-bar').text()).toContain('拖动调整镜头查看实际效果')
    expect(wrapper.find('.preview-bar').text()).toContain('返回编辑')
    expect(wrapper.emitted('preview')?.at(-1)).toEqual([true])
    // Editing stays true throughout preview (dialog close handler did not clear draft!)
    expect(wrapper.emitted('editing')?.every(args => args[0] === true)).toBe(true)
    expect((wrapper.emitted('refresh')?.length ?? 0) > refreshBefore).toBe(true)
    expect(wrapper.emitted('draft-standee')?.at(-1)?.[0]).toMatchObject({
      scale: vm.getDraftStandee()?.scale,
    })
    expect(vm.getDraftStandee()?.scale).toBeCloseTo(180 / 168, 4)
    expect(vm.getStandee()?.scale).toBe(1)

    const previewBoardDraw = drawLog.calls.filter(entry => entry.canvas === vm.board)
    expect(previewBoardDraw.some(entry => Math.round(entry.x) === 430)).toBe(true)

    // back() exits preview back to edit dialog while keeping draft
    expect(vm.back()).toBe(true)
    await flushPromises()
    expect(wrapper.emitted('preview')?.at(-1)).toEqual([false])
    expect(wrapper.find('dialog').element.open).toBe(true)
    expect(wrapper.find('.preview-bar').exists()).toBe(false)
    expect(vm.getDraftStandee()?.scale).toBeCloseTo(180 / 168, 4)

    // Enter preview again and discard -> restores saved board (x = 420) & saved standee
    await getButton(wrapper, '场景预览').trigger('click')
    await flushPromises()
    drawLog.calls = []
    await getButton(wrapper, '放弃修改').trigger('click')
    await flushPromises()

    const restoredBoardDraw = drawLog.calls.filter(entry => entry.canvas === vm.board)
    expect(restoredBoardDraw.some(entry => Math.round(entry.x) === 420)).toBe(true)
    expect(wrapper.emitted('draft-standee')?.at(-1)?.[0]).toMatchObject({ scale: 1, angle: 0 })
    expect(wrapper.emitted('preview')?.at(-1)).toEqual([false])
    expect(wrapper.emitted('editing')?.at(-1)).toEqual([false])
    expect(storageState.writes).toHaveLength(0)
    wrapper.unmount()
  })

  it('supports standee canvas drag rotation, wheel height (normal + Shift fine step), and double-click reset', async () => {
    const standeeBlob = makeBlob('standee-ergo')
    const { wrapper, canvas } = await mountEditor([
      { source: standeeBlob, x: 1024, y: 500, size: 960, angle: 0, kind: 'acrylic', place: 'standee', scale: 1, offset: 0 },
    ])
    const vm = wrapper.vm as unknown as {
      open: (p?: 'wall' | 'standee') => void
      getDraftStandee: () => { scale: number; angle: number } | undefined
    }

    vm.open('standee')
    await flushPromises()
    expect(wrapper.find('.status').text()).toContain('168 cm')

    // Drag directly on canvas (outside top bar and compass) to rotate smoothly
    dispatchPointer(canvas, 'pointerdown', 200, 300)
    dispatchPointer(canvas, 'pointermove', 320, 300) // dx=120 CSS px -> 240 canvas px -> +90 deg
    dispatchPointer(canvas, 'pointerup', 320, 300)
    await flushPromises()
    expect((vm.getDraftStandee()?.angle ?? 0) * (180 / Math.PI)).toBeCloseTo(90, 0)

    // Double-click resets orientation to 0 deg and pushes history (undo restores 90 deg)
    canvas.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(vm.getDraftStandee()?.angle).toBe(0)
    await getButton(wrapper, '撤销').trigger('click')
    await flushPromises()
    expect((vm.getDraftStandee()?.angle ?? 0) * (180 / Math.PI)).toBeCloseTo(90, 0)

    // Wheel up adjusts height by +5cm (168 -> 173)
    canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, bubbles: true, cancelable: true }))
    await flushPromises()
    expect(wrapper.find('.status').text()).toContain('173 cm')

    // Shift + wheel up adjusts height by +1cm (173 -> 174)
    canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, shiftKey: true, bubbles: true, cancelable: true }))
    await flushPromises()
    expect(wrapper.find('.status').text()).toContain('174 cm')

    // Wheel down adjusts height by -5cm (174 -> 169)
    canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, bubbles: true, cancelable: true }))
    await flushPromises()
    expect(wrapper.find('.status').text()).toContain('169 cm')

    // Shift + wheel down adjusts height by -1cm (169 -> 168)
    canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, shiftKey: true, bubbles: true, cancelable: true }))
    await flushPromises()
    expect(wrapper.find('.status').text()).toContain('168 cm')

    wrapper.unmount()
  })

  it('defaults layers panel collapsed on narrow screens (<= 780px)', async () => {
    narrowMatches = true
    const { wrapper } = await mountEditor()
    const vm = wrapper.vm as unknown as { open: (p?: 'wall' | 'standee') => void }
    vm.open('wall')
    await flushPromises()
    expect(wrapper.find('.layers-panel').exists()).toBe(false)
    expect(getButton(wrapper, '图层').attributes('aria-pressed')).toBe('false')
    wrapper.unmount()
  })
})
