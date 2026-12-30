import api from '@/api'

export interface U115Status {
  connected: boolean
}

export interface U115QrResult {
  ticket: string
  content: string
}

export interface U115PollResult {
  status: number
  tip: string
}

export interface U115Folder {
  id: string
  name: string
}

export interface U115Book {
  id: number
  name: string
  size?: number | null
}

export interface U115Listing {
  folders: U115Folder[]
  books: U115Book[]
}

export interface U115TransferStart {
  task_id?: number
  running?: boolean
}

export interface U115ArchivePayload {
  series_id?: number
  item_ids?: number[]
  target_dir?: string
}

/** 远端原始编号不能转换为 JS 数字；reason 非空表示冲突或执行失败。 */
export interface U115RenameRow {
  id: string
  type: 'dir' | 'file'
  before: string
  after: string
  reason: string
}

/** 预览返回计划摘要，执行后返回逐项结果。 */
export interface U115RenameResult {
  token: string
  rows: U115RenameRow[]
}

export interface U115RestorePayload {
  cid: string
  item_id?: number
  name?: string
  target_dir?: string
}

const root = 'manga/115'
const quiet = { feedback: 'silent' as const, timeout: 45000 }

export const mangaU115Api = {
  status: () => api.get<U115Status>(`${root}/status`, quiet),
  qr: () => api.post<U115QrResult>(`${root}/qr`, {}, quiet),
  poll: (ticket: string) => api.post<U115PollResult>(`${root}/poll`, { ticket }, quiet),
  disconnect: () => api.post<Record<string, never>>(`${root}/disconnect`, {}, quiet),
  rename: (cid: string, token = '', ids: string[] = []) =>
    api.post<U115RenameResult>(`${root}/rename`, { cid, token, ids }, { ...quiet, timeout: 300000 }),
  files: (cid = '0', refresh = false) =>
    api.get<U115Listing>(`${root}/files`, {
      ...quiet,
      params: { cid, refresh },
    }),
  archive: (payload: U115ArchivePayload) =>
    api.post<U115TransferStart>(`${root}/archive`, payload, { feedback: 'all', timeout: 60000 }),
  restore: (payload: U115RestorePayload) =>
    api.post<U115TransferStart>(`${root}/restore`, payload, { feedback: 'all', timeout: 60000 }),
}
