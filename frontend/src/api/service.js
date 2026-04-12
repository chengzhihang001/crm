import request from '@/utils/request'

// 获取服务列表
export const getServiceList = (params) => {
  return request({
    url: '/services',
    method: 'get',
    params
  })
}

// 获取服务详情
export const getServiceDetail = (id) => {
  return request({
    url: `/services/${id}`,
    method: 'get'
  })
}

// 创建服务
export const createService = (data) => {
  return request({
    url: '/services',
    method: 'post',
    data
  })
}

// 更新服务
export const updateService = (id, data) => {
  return request({
    url: `/services/${id}`,
    method: 'put',
    data
  })
}

// 删除服务
export const deleteService = (id) => {
  return request({
    url: `/services/${id}`,
    method: 'delete'
  })
}

// 获取服务进度
export const getServiceProgress = (id) => {
  return request({
    url: `/services/${id}/progress`,
    method: 'get'
  })
}

// 更新节点状态
export const updateStageStatus = (serviceId, stageId, data) => {
  return request({
    url: `/services/${serviceId}/stages/${stageId}`,
    method: 'put',
    data
  })
}

// 获取服务模板列表
export const getServiceTemplates = () => {
  return request({
    url: '/services/templates/list',
    method: 'get'
  })
}

// 创建服务模板
export const createServiceTemplate = (data) => {
  return request({
    url: '/services/templates',
    method: 'post',
    data
  })
}
