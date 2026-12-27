import request from '@/utils/request'

// 推进销售机会阶段（lead -> proposal -> closed_won，支持直接输单）
export const advanceOpportunity = (id, data) => {
  return request({
    url: `/opportunities/${id}/advance`,
    method: 'post',
    data
  })
}

// 销售机会转合同（body 可传 {} 由后端按商机自动生成）
export const convertOpportunityToContract = (id, data = {}) => {
  return request({
    url: `/opportunities/${id}/convert-contract`,
    method: 'post',
    data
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

// 更新合同（部分字段更新）
export const updateContract = (id, data) => {
  return request({
    url: `/opportunities/contracts/${id}`,
    method: 'put',
    data
  })
}

// 删除合同
export const deleteContract = (id) => {
  return request({
    url: `/opportunities/contracts/${id}`,
    method: 'delete'
  })
}
