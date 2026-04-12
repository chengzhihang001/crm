import request from '@/utils/request'

// 获取角色列表
export const getRoleList = (params) => {
  return request({
    url: '/roles',
    method: 'get',
    params
  })
}

// 创建角色
export const createRole = (data) => {
  return request({
    url: '/roles',
    method: 'post',
    data
  })
}

// 更新角色
export const updateRole = (id, data) => {
  return request({
    url: `/roles/${id}`,
    method: 'put',
    data
  })
}

// 删除角色
export const deleteRole = (id) => {
  return request({
    url: `/roles/${id}`,
    method: 'delete'
  })
}

// 获取角色权限
export const getRolePermissions = (id) => {
  return request({
    url: `/roles/${id}/permissions`,
    method: 'get'
  })
}

// 更新角色权限
export const updateRolePermissions = (id, data) => {
  return request({
    url: `/roles/${id}/permissions`,
    method: 'put',
    data
  })
}
