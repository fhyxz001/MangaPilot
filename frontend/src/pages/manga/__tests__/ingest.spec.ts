import { flushPromises, shallowMount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import { mangaApi } from '@/api/manga'
import Ingest from '../ingest.vue'
vi.mock('@/api/manga', () => ({
  formatBytes: () => '1 MB',
  mangaApi: { getIngestCandidates: vi.fn(), getIngestRecords: vi.fn(), runIngest: vi.fn(), getIngestStatus: vi.fn() },
}))
beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(mangaApi.getIngestCandidates).mockResolvedValue({
    items: ['pending', 'completed', 'failed'].map((ingest_status, i) => ({
      hash: String(i),
      name: `任务${i}`,
      path_exists: i !== 2,
      ingest_status,
    })),
    status: { running: false },
  } as never)
  vi.mocked(mangaApi.getIngestStatus).mockResolvedValue({ running: false } as never)
  vi.mocked(mangaApi.getIngestRecords).mockResolvedValue({
    items: [{ id: 1, torrent_name: '旧记录', status: 'skipped_unsupported' }],
    total: 1,
  } as never)
})
async function setup() {
  const wrapper = shallowMount(Ingest, {
    global: {
      renderStubDefaultSlot: true,
      stubs: {
        VBtn: { template: '<button><slot/></button>' },
        VTextField: { template: `<input @input="$emit('update:modelValue',$event.target.value)" />` },
        VCard: true,
        VDialog: true,
        VCardText: true,
        VCardActions: true,
        VChip: true,
        VSelect: true,
        VSpacer: true,
      },
    },
  })
  await flushPromises()
  return wrapper
}
it('优先呈现待处理，阻止无效路径，已完成可重新处理，按需加载历史', async () => {
  const w = await setup()
  try {
    expect(w.findAll('article')).toHaveLength(2)
    expect(w.text()).not.toContain('任务1')
    expect(w.get('article:nth-of-type(2) button').attributes('disabled')).toBeDefined()
    expect(mangaApi.getIngestRecords).not.toHaveBeenCalled()
    await w.findAll('nav button')[1].trigger('click')
    expect(w.get('article').text()).toContain('已入库')
    await w.get('article button').trigger('click')
    await flushPromises()
    expect(mangaApi.runIngest).toHaveBeenCalledWith({ download_hash: '1', force: true })
    await w.findAll('nav button')[2].trigger('click')
    await flushPromises()
    expect(w.get('article').text()).toContain('格式不支持')
    expect(mangaApi.getIngestRecords).toHaveBeenCalledWith(1, 50)
  } finally {
    w.unmount()
  }
})
it('手动入库仅在弹窗填写有效路径后提交', async () => {
  const w = await setup()
  try {
    expect(w.find('form').exists()).toBe(false)
    await w.findAll('header button').at(-1)!.trigger('click')
    await w.get('form').trigger('submit')
    expect(mangaApi.runIngest).not.toHaveBeenCalled()
    await w.get('form input').setValue(' /data/books ')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(mangaApi.runIngest).toHaveBeenCalledWith(
      expect.objectContaining({ source_path: '/data/books', force: false, create_copy: false }),
    )
    expect(w.find('form').exists()).toBe(false)
  } finally {
    w.unmount()
  }
})
