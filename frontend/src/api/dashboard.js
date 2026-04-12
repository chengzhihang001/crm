import request from '@/utils/request'

export const getDashboardData = () => {
  return request({
    url: '/reports/dashboard',
    method: 'get'
  })
}