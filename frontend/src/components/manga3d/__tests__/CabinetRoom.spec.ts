import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import CabinetRoom from '../CabinetRoom.vue'
import type { ShelfBookData } from '../types'

const books = Array.from({ length: 28 }, (_, i): ShelfBookData => ({
  id: `series-${i}`,
  seriesId: i,
  title: `漫画 ${i}`,
  volumeLabel: '2 卷',
  volumeNumber: '02',
  author: '作者',
  publisher: '出版社',
  summary: '',
  accent: '#888',
  secondaryAccent: '#fff',
  bgPrimary: '#222',
  bgSecondary: '#444',
  artKind: 'forest',
  coverUrl: `/mock/${i}.jpg`,
  progress: i === 1 ? 0.7 : i === 2 ? 1 : undefined,
}))
const props = {
  books,
  mood: 'obsidian',
  featured: false,
  focusId: books[3].id,
  quality: 'standard',
  arranging: false,
} as const

it('分层不重复且保留书签，精选展柜改为全封面', async () => {
  const wrapper = mount(CabinetRoom, { props })
  try {
    expect(wrapper.findAll('.layer').length).toBeGreaterThan(1)
    expect(wrapper.findAll('.slot').map(button => button.attributes('aria-label'))).toEqual(
      books.map(book => `${book.title} · ${book.volumeLabel}`),
    )
    expect(wrapper.findAll('.spine').length).toBeGreaterThan(0)
    expect(wrapper.get('.located').attributes('data-book-index')).toBe('3')
    expect(wrapper.findAll('.ribbon')).toHaveLength(1)
    expect(wrapper.findAll('.finished')).toHaveLength(1)
    await wrapper.setProps({ featured: true })
    expect(wrapper.findAll('img')).toHaveLength(books.length)
    await wrapper.get('[data-book-index="23"]').trigger('click')
    expect(wrapper.emitted('select')).toEqual([[books[23]]])
  } finally {
    wrapper.unmount()
  }
})

it('整理模式在跨层移动、取消和切换书单时不会误开书或沿用旧选择', async () => {
  const wrapper = mount(CabinetRoom, { props: { ...props, arranging: true } })
  try {
    const slots = wrapper.findAll('button')
    await slots[4].trigger('click')
    await slots[4].trigger('keydown', { key: 'Escape' })
    await slots[3].trigger('click')
    await slots[23].trigger('click')
    await slots[10].trigger('dragstart')
    await slots[1].trigger('drop')
    await slots[0].trigger('click')
    await wrapper.setProps({ books: books.slice(1) })
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('move')).toEqual([
      [3, 23],
      [10, 1],
    ])
    expect(wrapper.emitted('select')).toBeUndefined()
  } finally {
    wrapper.unmount()
  }
})
