import request from '@/utils/request'

// 案件进度列表（原四张在线表格迁入）
export const getCaseList = (params) => {
  return request({
    url: '/cases',
    method: 'get',
    params
  })
}

// 案件详情（含跟进记录）
export const getCaseDetail = (id) => {
  return request({
    url: `/cases/${id}`,
    method: 'get'
  })
}

// 修改案件字段（系统字段写列，自定义字段写 extra）
export const updateCase = (id, values) => {
  return request({
    url: `/cases/${id}`,
    method: 'put',
    data: { values }
  })
}

// 跟进记录列表
export const getCaseNotes = (id) => {
  return request({
    url: `/cases/${id}/notes`,
    method: 'get'
  })
}

// 新增跟进记录
export const addCaseNote = (id, data) => {
  return request({
    url: `/cases/${id}/notes`,
    method: 'post',
    data
  })
}

// 字段定义列表
export const getFieldDefs = (params) => {
  return request({
    url: '/field-defs/defs',
    method: 'get',
    params
  })
}

// 新增自定义字段
export const createFieldDef = (data) => {
  return request({
    url: '/field-defs/defs',
    method: 'post',
    data
  })
}

// 修改字段定义
export const updateFieldDef = (id, data) => {
  return request({
    url: `/field-defs/defs/${id}`,
    method: 'put',
    data
  })
}

// 启用 / 停用字段
export const setFieldDefStatus = (id, status) => {
  return request({
    url: `/field-defs/defs/${id}/status`,
    method: 'post',
    data: { status }
  })
}
