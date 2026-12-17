import request from '@/utils/request'

export const login = (data) => {
  console.log('auth.login 被调用, 参数:', data)
  
  // 转换为表单格式
  const formData = new URLSearchParams()
  formData.append('username', data.username)
  formData.append('password', data.password)
  
  console.log('请求数据:', formData.toString())
  
  // 使用axios直接请求，不经过响应拦截器处理
  return request({
    url: '/auth/login',
    method: 'post',
    data: formData.toString(),
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded'
    }
  }).then(res => {
    console.log('login API 原始响应:', res)
    // 返回完整的响应数据，包含code/message/data
    return res
  }).catch(err => {
    console.error('login API 错误:', err)
    throw err
  })
}

export const getUserInfo = () => {
  return request({
    url: '/auth/me',
    method: 'get'
  })
}

export const changePassword = (data) => {
  return request({
    url: '/auth/password',
    method: 'put',
    data
  })
}
