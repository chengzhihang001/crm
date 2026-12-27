import request from '@/utils/request'

// 创建备份
export const createBackup = (data) => {
  return request({
    url: '/backups',
    method: 'post',
    params: data
  })
}

// 获取备份列表
export const getBackupList = (params) => {
  return request({
    url: '/backups',
    method: 'get',
    params
  })
}

// 获取备份详情
export const getBackupDetail = (id) => {
  return request({
    url: `/backups/${id}`,
    method: 'get'
  })
}

// 删除备份
export const deleteBackup = (id) => {
  return request({
    url: `/backups/${id}`,
    method: 'delete'
  })
}

// 恢复备份（后端要求 confirm=true 二次确认；页面已有确认弹窗）
export const restoreBackup = (id) => {
  return request({
    url: `/backups/${id}/restore`,
    method: 'post',
    params: { confirm: true }
  })
}
