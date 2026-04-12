import request from '@/utils/request'

// 获取销售目标列表
export const getSalesTargets = (params) => {
  return request({
    url: '/sales-targets/targets',
    method: 'get',
    params
  })
}

// 创建销售目标
export const createSalesTarget = (data) => {
  return request({
    url: '/sales-targets/targets',
    method: 'post',
    data
  })
}

// 更新销售目标
export const updateSalesTarget = (id, data) => {
  return request({
    url: `/sales-targets/targets/${id}`,
    method: 'put',
    data
  })
}

// 删除销售目标
export const deleteSalesTarget = (id) => {
  return request({
    url: `/sales-targets/targets/${id}`,
    method: 'delete'
  })
}

// 获取销售业绩统计
export const getSalesPerformance = (params) => {
  return request({
    url: '/sales-targets/performance',
    method: 'get',
    params
  })
}

// 获取销售排名
export const getSalesRanking = (params) => {
  return request({
    url: '/sales-targets/ranking',
    method: 'get',
    params
  })
}

// 获取业绩趋势
export const getPerformanceTrend = (userId, params) => {
  return request({
    url: `/sales-targets/trend/${userId}`,
    method: 'get',
    params
  })
}
