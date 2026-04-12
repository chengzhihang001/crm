import request from '@/utils/request'

// 获取操作日志列表
export const getOperationLogs = (params) => {
  return request({
    url: '/operation-logs',
    method: 'get',
    params
  })
}

// 获取操作统计
export const getOperationStatistics = () => {
  return request({
    url: '/operation-logs/statistics',
    method: 'get'
  })
}

// 清理操作日志
export const cleanupOperationLogs = (days) => {
  return request({
    url: '/operation-logs/cleanup',
    method: 'delete',
    params: { days }
  })
}
