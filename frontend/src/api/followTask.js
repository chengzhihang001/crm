import request from '@/utils/request'

// 查询跟进任务列表（附带统计摘要）
export const getFollowTaskList = (params) => {
  return request({
    url: '/follow-tasks',
    method: 'get',
    params
  })
}

// 获取指定月份日历任务聚合数据
export const getFollowCalendar = (params) => {
  return request({
    url: '/follow-tasks/calendar',
    method: 'get',
    params
  })
}

// 新建跟进任务
export const createFollowTask = (data) => {
  return request({
    url: '/follow-tasks',
    method: 'post',
    data
  })
}

// 标记跟进任务已完成
export const completeFollowTask = (id) => {
  return request({
    url: `/follow-tasks/${id}/complete`,
    method: 'put'
  })
}

// 取消跟进任务
export const cancelFollowTask = (id) => {
  return request({
    url: `/follow-tasks/${id}/cancel`,
    method: 'put'
  })
}

// 更新/改期跟进任务
export const updateFollowTask = (id, data) => {
  return request({
    url: `/follow-tasks/${id}`,
    method: 'put',
    data
  })
}
