import { expect, it, vi } from 'vitest'
import { loadEhSettings, parseEhDictionary, saveEhSettings, useEhTags } from '../doujinEh'

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/api', () => ({ default: { get, post } }))

it('离线词典中只保留名称，切换语言不改写检索值', async () => {
  const dictionary = parseEhDictionary(
    JSON.stringify({ data: [{ namespace: 'artist', data: { example: { name: '示例', intro: '忽略简介' } } }] }),
  )
  expect(dictionary).toEqual({ 'artist:example': '示例' })
  expect(() => parseEhDictionary('{"data":[]}')).toThrow()
  get.mockResolvedValue({ dictionary, language: 'both' })
  await loadEhSettings()
  const { formatTag } = useEhTags()
  expect(formatTag('artist', 'Example')).toBe('示例 · Example')
  expect(formatTag('group', 'Example')).toBe('Example')
  post.mockImplementation((_url, payload) => ({ dictionary, language: payload.language }))
  await saveEhSettings('zh')
  expect(formatTag('artist', 'Example')).toBe('示例')
  await saveEhSettings('en')
  expect(formatTag('artist', 'Example')).toBe('Example')
})
