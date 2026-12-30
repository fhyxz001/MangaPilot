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
