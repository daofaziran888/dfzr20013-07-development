/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type ZoneBoard = {
  模块: string
  分区: {
    场地分区: string
    生效版本: string | null
    承载上限: number | null
    已占用承载: number
    剩余可放行: number | null
    在场设备: {
      id: number
      设备件号: string
      设备名称: string
      占用重量: number
      搭建班组: string
      核定版本: string | null
      status: string
    }[]
    等候进场: {
      id: number
      设备件号: string
      设备名称: string
      设备重量: number
      搭建班组: string
      status: string
      当前能否放行: boolean
    }[]
  }[]
}
