import request from '@/utils/request'

// 获取Dashboard数据
export const getDashboardData = () => {
  return request({
    url: '/reports/dashboard',
    method: 'get'
  })
}

// 获取客户统计
export const getCustomerStatistics = (params) => {
  return request({
    url: '/reports/customers',
    method: 'get',
    params
  })
}

// 获取服务统计
export const getServiceStatistics = (params) => {
  return request({
    url: '/reports/services',
    method: 'get',
    params
  })
}

// 获取销售统计
export const getSalesStatistics = (params) => {
  return request({
    url: '/reports/sales',
    method: 'get',
    params
  })
}
