import request from '@/utils/request'

// 获取客户列表
export const getCustomerList = (params) => {
  return request({
    url: '/customers',
    method: 'get',
    params
  })
}

// 获取客户详情
export const getCustomerDetail = (id) => {
  return request({
    url: `/customers/${id}`,
    method: 'get'
  })
}

// 创建客户
export const createCustomer = (data) => {
  return request({
    url: '/customers',
    method: 'post',
    data
  })
}

// 更新客户
export const updateCustomer = (id, data) => {
  return request({
    url: `/customers/${id}`,
    method: 'put',
    data
  })
}

// 删除客户
export const deleteCustomer = (id) => {
  return request({
    url: `/customers/${id}`,
    method: 'delete'
  })
}

// 转移客户
export const transferCustomer = (id, data) => {
  return request({
    url: `/customers/${id}/transfer`,
    method: 'post',
    data
  })
}

// 领取客户
export const claimCustomer = (id) => {
  return request({
    url: `/customers/${id}/claim`,
    method: 'post'
  })
}

// 退回公海池
export const returnToPool = (id) => {
  return request({
    url: `/customers/${id}/return-to-pool`,
    method: 'put'
  })
}

// 获取客户标签列表
export const getCustomerTags = () => {
  return request({
    url: '/customers/tags/list',
    method: 'get'
  })
}

// 创建客户标签
export const createCustomerTag = (data) => {
  return request({
    url: '/customers/tags',
    method: 'post',
    data
  })
}

// 导出客户列表（xlsx，沿用列表筛选与数据范围）
export const exportCustomers = (params) => {
  return request({
    url: '/customers/export',
    method: 'get',
    params,
    responseType: 'blob'
  })
}

// 查询超期未跟进公海回收规则
export const getPoolRecycleRule = () => {
  return request({
    url: '/pool/recycle-rule',
    method: 'get'
  })
}

// 保存超期未跟进公海回收规则
export const savePoolRecycleRule = (days) => {
  return request({
    url: '/pool/recycle-rule',
    method: 'put',
    data: { days }
  })
}

// 预览超期未跟进回收候选客户
export const getPoolRecycleCandidates = (params) => {
  return request({
    url: '/pool/recycle-candidates',
    method: 'get',
    params
  })
}

// 执行公海回收（传入明确勾选的客户 ID 列表）
export const executePoolRecycle = (data) => {
  return request({
    url: '/pool/recycle-execute',
    method: 'post',
    data
  })
}
