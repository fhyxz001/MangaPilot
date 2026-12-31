import api from './index'

/** 清空全部站点数据。 */
export function resetSiteData(): Promise<null> {
  return api.post<null>('site/reset', undefined, { feedback: 'silent' })
}
