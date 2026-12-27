/**
 * 客户状态统一字典（与后端及详情页保持一致）
 * 标准状态：lead线索、intentional意向、negotiating洽谈、deal成交、lost流失
 * 兼容历史数据值：potential/following/cooperating 仅用于展示兜底与筛选回显映射
 */

export const CUSTOMER_STATUS_OPTIONS = [
  { value: 'lead', label: '线索', type: 'info' },
  { value: 'intentional', label: '意向', type: 'warning' },
  { value: 'negotiating', label: '洽谈', type: 'primary' },
  { value: 'deal', label: '成交', type: 'success' },
  { value: 'lost', label: '流失', type: 'danger' }
]

export const CUSTOMER_STATUS_MAP = {
  lead: { label: '线索', type: 'info' },
  intentional: { label: '意向', type: 'warning' },
  negotiating: { label: '洽谈', type: 'primary' },
  deal: { label: '成交', type: 'success' },
  lost: { label: '流失', type: 'danger' },
  // 历史旧值兜底显示
  potential: { label: '线索', type: 'info' },
  following: { label: '意向', type: 'warning' },
  cooperating: { label: '成交', type: 'success' }
}

// 旧值转新标准值（编辑表单回填时使用）
export const LEGACY_STATUS_TO_STANDARD = {
  potential: 'lead',
  following: 'intentional',
  cooperating: 'deal'
}

export const getCustomerStatusLabel = (status) => {
  if (!status) return '—'
  const item = CUSTOMER_STATUS_MAP[status]
  if (item) return item.label
  return /[\u4e00-\u9fa5]/.test(String(status)) ? String(status) : '其他'
}

export const getCustomerStatusType = (status) => {
  return CUSTOMER_STATUS_MAP[status]?.type || 'info'
}

export const normalizeCustomerStatus = (status) => {
  return LEGACY_STATUS_TO_STANDARD[status] || status || 'lead'
}
