import request from '@/utils/request'

// 获取客户的跟进记录列表
export const getFollowRecords = (customerId, params) => {
  return request({
    url: `/follow-records/customer/${customerId}`,
    method: 'get',
    params
  })
}

// 创建跟进记录
export const createFollowRecord = (customerId, data) => {
  return request({
    url: `/follow-records/customer/${customerId}`,
    method: 'post',
    data
  })
}

// 获取跟进记录详情
export const getFollowRecordDetail = (id) => {
  return request({
    url: `/follow-records/${id}`,
    method: 'get'
  })
}

// 删除跟进记录
export const deleteFollowRecord = (id) => {
  return request({
    url: `/follow-records/${id}`,
    method: 'delete'
  })
}
