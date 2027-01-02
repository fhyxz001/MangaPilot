import api from '@/api'

/** 本地完整备份，创建时间为 Unix 秒。 */
export interface FullBackup {
  name: string
  created: number
  size: number
}

/** 备份列表及恢复状态。 */
export interface BackupOverview {
  /** 服务器上的备份目录，迁移时把归档复制到新机器的同一目录。 */
  directory: string
  items: FullBackup[]
  /** 已通过校验、等待重启执行的恢复。 */
  pending: { name: string; created?: string; version?: string } | null
  last_restore: { name?: string; at: number; success: boolean; message?: string; rollback?: string } | null
}

const root = 'manga/backups'
export const backupApi = {
  list: () => api.get<BackupOverview>(root, { feedback: 'silent' }),
  create: () => api.post<{ task_id: number }>(root, {}, { feedback: 'all' }),
  remove: (name: string) => api.delete<BackupOverview>(`${root}/${encodeURIComponent(name)}`),
  // 校验和解包大型备份可能需要数分钟。
  restore: (name: string) =>
    api.post<BackupOverview>(`${root}/${encodeURIComponent(name)}/restore`, {}, { timeout: 600000 }),
  cancel: () => api.delete<BackupOverview>(`${root}/pending/restore`),
  restart: () => api.get<null>('system/restart'),
}
