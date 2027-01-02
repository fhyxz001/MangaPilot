import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type { ShelfBookData } from '../types'
import BookPreview from '../BookPreview.vue'
import { resumeVolume } from '../bookPreview'

const { detail, progress, cloud } = vi.hoisted(() => ({ detail: vi.fn(), progress: vi.fn(), cloud: vi.fn() }))
vi.mock('@/api/manga', () => ({ mangaApi: { getSeriesDetail: detail } }))
vi.mock('@/api/mangaReader', () => ({ readerApi: { progress } }))
vi.mock('@/api/mangaU115', () => ({ mangaU115Api: { getIndexSeriesDetail: cloud } }))
vi.mock('@/stores', () => ({ useUserStore: () => ({ superUser: true, userName: 'demo' }) }))
vi.mock('../coverArt', () => {
  const canvas = () => document.createElement('canvas')
  return {
    generateFrontCoverCanvas: canvas,
    generateBackCoverCanvas: canvas,
    generateEndpaperCanvas: canvas,
    generateSpineCanvas: canvas,
    generateObiFrontCanvas: canvas,
    generateObiBackCanvas: canvas,
    generateObiSpineCanvas: canvas,
    drawRealImageOnFrontCover: vi.fn(),
    drawRealImageOnSpine: vi.fn(),
    isUnreadBook: (item: { progress?: number }) => !(item.progress && item.progress > 0),
    getObiPalette: () => ({ bg: '#b93a32', fg: '#faf6ee', accent: '#f3d48c', muted: '#faf6ee' }),
  }
})
const book = { id: 'series-1', seriesId: 1, source: 'local', title: '星海', volumeLabel: '全三卷' } as ShelfBookData
function preview(item = book, instant = false) {
  return mount(BookPreview, { props: { book: item, instant, mood: 'obsidian', pinned: false } })
}

it('续读跳过损坏卷，优先最新未读，读完才重读', () => {
  const rows = [1, 2, 3].map(id => ({ id, title: String(id), note: '', finished: id === 1, disabled: id === 2 }))
  expect(resumeVolume(rows, 1).volume.id).toBe(3)
  expect(resumeVolume(rows, 3).label).toBe('继续阅读')
  rows[2].finished = true
  expect(resumeVolume(rows, 3).label).toBe('重新阅读')
  expect(resumeVolume([]).volume).toBeUndefined()
})

it('本地目录展示真实进度，按缺卷号检索并跳转下一可读卷', async ({ onTestFinished }) => {
  // jsdom 不提供滚动布局，记录展开卷册时实际定位的按钮。
  const scroll = vi.fn()
  const original = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView')
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: scroll })
  onTestFinished(() => {
    if (original) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', original)
    else Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
  })
  detail.mockResolvedValueOnce({
    items: [1, 3].map(id => ({ id, volume_no: id, availability: 'available' })),
    gaps: { volumes: ['2'] },
  })
  progress.mockResolvedValueOnce({ 1: { latest: { id: 1 }, volumes: [{ id: 1, page: 8, total: 8, finished: true }] } })
  const w = preview()
  onTestFinished(() => w.unmount())
  await flushPromises()
  expect(w.get('.read').text()).toBe('阅读下一卷')
  const overview = w.get('.collection-overview')
  expect(overview.attributes('aria-expanded')).toBe('false')
  await overview.trigger('click')
  expect(overview.attributes('aria-expanded')).toBe('true')
  expect(scroll.mock.contexts[0]).toBe(w.get('.volumes [aria-current="true"]').element)
  expect(w.get('.gaps button').text()).toContain('第2卷')
  await w.get('.gaps button').trigger('click')
  expect(w.emitted('navigate')?.[0][0]).toEqual({ path: '/resource', query: { keyword: '星海 第2卷' } })
  await w.get('.read').trigger('click')
  expect(w.emitted('navigate')?.[1][0]).toEqual({ path: '/manga/reader', query: { id: '3' } })
})

it('从本地切到同人志后丢弃旧响应，直接阅读不跳回旧书', async () => {
  let finish!: (value: unknown) => void
  detail.mockReturnValueOnce(
    new Promise(resolve => {
      finish = resolve
    }),
  )
  progress.mockResolvedValueOnce({})
  const w = preview(book, true)
  await w.setProps({ book: { ...book, id: 'doujin-8', source: 'doujin', doujinId: 8 } })
  finish({ items: [{ id: 1, availability: 'available' }] })
  await flushPromises()
  expect(w.emitted('navigate')).toEqual([[{ path: '/manga/reader', query: { source: 'doujin', id: '8' } }]])
  w.unmount()
})

it('115 只使用索引目录及本会话上次打开的有效卷册，保留长 CID', async () => {
  const cid = '10000000000000000011'
  cloud.mockResolvedValueOnce({
    items: [
      { id: 1, cid },
      { id: 2, cid },
    ],
  })
  sessionStorage.setItem('mp-3d-last:demo:u115-1', `${cid}:2`)
  const w = preview({ ...book, id: 'u115-1', source: '115' }, true)
  await flushPromises()
  expect(w.emitted('navigate')).toEqual([[{ path: '/manga/reader', query: { source: '115', id: '2', cid } }]])
  sessionStorage.removeItem('mp-3d-last:demo:u115-1')
  w.unmount()
})
