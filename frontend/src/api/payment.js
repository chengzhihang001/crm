import request from '@/utils/request'

// 获取收款列表
export const getPaymentList = (params) => {
  return request({
    url: '/payments',
    method: 'get',
    params
  })
}

// 获取收款详情
export const getPaymentDetail = (id) => {
  return request({
    url: `/payments/${id}`,
    method: 'get'
  })
}

// 创建收款记录
export const createPayment = (data) => {
  return request({
    url: '/payments',
    method: 'post',
    data
  })
}

// 更新收款记录
export const updatePayment = (id, data) => {
  return request({
    url: `/payments/${id}`,
    method: 'put',
    data
  })
}

// 删除收款记录
export const deletePayment = (id) => {
  return request({
    url: `/payments/${id}`,
    method: 'delete'
  })
}

// 核对收款
export const reconcilePayment = (id, data) => {
  return request({
    url: `/payments/${id}/reconcile`,
    method: 'put',
    data
  })
}

// 获取合同的收款计划
export const getPaymentPlans = (contractId) => {
  return request({
    url: `/payments/plans/contract/${contractId}`,
    method: 'get'
  })
}

// 创建收款计划
export const createPaymentPlan = (contractId, data) => {
  return request({
    url: `/payments/plans/contract/${contractId}`,
    method: 'post',
    data
  })
}

// 获取收款提醒列表
export const getPaymentReminders = (params) => {
  return request({
    url: '/payments/reminders',
    method: 'get',
    params
  })
}

// 导出收款列表（xlsx，沿用列表筛选与数据范围）
export const exportPayments = (params) => {
  return request({
    url: '/payments/export',
    method: 'get',
    params,
    responseType: 'blob'
  })
}
