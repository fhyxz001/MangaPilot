/** 分类条件；对列表元素逐项比较，数值字段由后端按对应单位转换。 */
export interface Condition {
  field: string
  op: string
  value: string
}

/** 规则保存与手动预览共用的传输结构。 */
export interface Rule {
  id: string
  name: string
  revision: number
  mode: 'all' | 'any'
  conditions: Condition[]
  automatic: boolean
  category: string
  tags: string[]
}
