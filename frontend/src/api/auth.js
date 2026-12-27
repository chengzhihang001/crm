import request from '@/utils/request'

export const login = (data) => {
  // 转换为表单格式（OAuth2 密码模式）
  const formData = new URLSearchParams()
  formData.append('username', data.username)
  formData.append('password', data.password)

  return request({
    url: '/auth/login',
    method: 'post',
    data: formData.toString(),
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded'
    }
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

export const logout = (refreshToken) => {
  return request({
    url: '/auth/logout',
    method: 'post',
    data: refreshToken ? { refresh_token: refreshToken } : {}
  })
}
