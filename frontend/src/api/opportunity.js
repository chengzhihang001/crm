import request from '@/utils/request'

// 获取销售机会列表
export const getOpportunityList = (params) => {
  return request({
    url: '/opportunities',
    method: 'get',
    params
  })
}

// 获取销售机会详情
export const getOpportunityDetail = (id) => {
  return request({
    url: `/opportunities/${id}`,
    method: 'get'
  })
}

// 创建销售机会
export const createOpportunity = (data) => {
  return request({
    url: '/opportunities',
    method: 'post',
    data
  })
}

// 更新销售机会
export const updateOpportunity = (id, data) => {
  return request({
    url: `/opportunities/${id}`,
    method: 'put',
    data
  })
}

// 删除销售机会
export const deleteOpportunity = (id) => {
  return request({
    url: `/opportunities/${id}`,
    method: 'delete'
  })
}

// 更新销售阶段
export const updateOpportunityStage = (id, data) => {
  return request({
    url: `/opportunities/${id}/stage`,
    method: 'put',
    data
  })
}

// 获取销售漏斗数据
export const getSalesFunnel = (params) => {
  return request({
    url: '/opportunities/funnel/data',
    method: 'get',
    params
  })
}

// 获取合同列表
export const getContractList = (params) => {
  return request({
    url: '/opportunities/contracts/list',
    method: 'get',
    params
  })
}

// 创建合同
export const createContract = (data) => {
  return request({
    url: '/opportunities/contracts',
    method: 'post',
    data
  })
}
