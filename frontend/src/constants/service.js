/**
 * 服务类型与服务状态字典
 * 历史服务单由案件进度迁移，type 为 legal，对应「诉讼服务」
 * 同时兼容业务线 code（finance/tech）及系统原有服务类型 key
 */

export const SERVICE_TYPE_OPTIONS = [
  { label: '诉讼服务', value: 'legal' },
  { label: '咨询服务', value: 'consulting' },
  { label: '实施服务', value: 'implementation' },
  { label: '培训服务', value: 'training' },
  { label: '运维服务', value: 'maintenance' },
  { label: '财税服务', value: 'finance' },
  { label: '科技项目服务', value: 'tech' }
]

export const SERVICE_TYPE_MAP = {
  legal: '诉讼服务',
  litigation: '诉讼服务',
  non_litigation: '非诉法律服务',
  consulting: '咨询服务',
  implementation: '实施服务',
  training: '培训服务',
  maintenance: '运维服务',
  finance: '财税服务',
  tech: '科技项目服务'
}

export const SERVICE_STATUS_OPTIONS = [
  { label: '待开始', value: 'pending', type: 'info' },
  { label: '进行中', value: 'processing', type: 'warning' },
  { label: '已完成', value: 'completed', type: 'success' },
  { label: '已取消', value: 'cancelled', type: 'danger' }
]

const SERVICE_STATUS_MAP = {
  pending: { label: '待开始', type: 'info' },
  processing: { label: '进行中', type: 'warning' },
  completed: { label: '已完成', type: 'success' },
  cancelled: { label: '已取消', type: 'danger' }
}

export const getServiceTypeText = (type) => {
  if (!type) return '—'
  if (SERVICE_TYPE_MAP[type]) return SERVICE_TYPE_MAP[type]
  return /[\u4e00-\u9fa5]/.test(String(type)) ? String(type) : '其他服务'
}

export const getServiceStatusText = (status) => {
  if (!status) return '—'
  const item = SERVICE_STATUS_MAP[status]
  if (item) return item.label
  return /[\u4e00-\u9fa5]/.test(String(status)) ? String(status) : '其他状态'
}

export const getServiceStatusType = (status) => {
  return SERVICE_STATUS_MAP[status]?.type || 'info'
}
