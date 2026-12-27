import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as loginApi, getUserInfo, logout as logoutApi } from '@/api/auth'

export const useUserStore = defineStore('user', () => {
  // State
  const token = ref(localStorage.getItem('token') || '')
  const refreshToken = ref(localStorage.getItem('refreshToken') || '')
  const userInfo = ref(null)

  // Getters
  const isLoggedIn = computed(() => !!token.value)
  // 权限点列表：null 表示超级管理员不受限；[] 表示无任何权限
  const permissions = computed(() => {
    const info = userInfo.value
    if (!info) return []
    if (info.is_superuser) return null
    return info.permissions === undefined ? [] : info.permissions
  })
  // 判断是否拥有某权限点；支持 module:* / * 通配
  const can = (code) => {
    const info = userInfo.value
    if (!info) return false
    if (info.is_superuser) return true
    const ps = info.permissions
    if (ps === null || ps === undefined) return false
    if (!Array.isArray(ps)) return false
    if (ps.includes('*') || ps.includes(code)) return true
    const parts = String(code).split(':')
    if (ps.includes(parts[0] + ':*')) return true
    if (parts.length > 2 && ps.includes(parts[0] + ':' + parts[1] + ':*')) return true
    return false
  }

  // Actions
  const setToken = (newToken, newRefreshToken) => {
    token.value = newToken
    refreshToken.value = newRefreshToken
    localStorage.setItem('token', newToken)
    localStorage.setItem('refreshToken', newRefreshToken)
  }

  const clearToken = () => {
    token.value = ''
    refreshToken.value = ''
    userInfo.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('refreshToken')
  }

  const login = async (credentials) => {
    const res = await loginApi(credentials)
    // 响应拦截器已经返回了 res.data，即 {access_token, refresh_token, ...}
    if (!res || !res.access_token) {
      throw new Error('登录响应格式错误')
    }
    setToken(res.access_token, res.refresh_token)
    return res
  }

  const fetchUserInfo = async () => {
    const res = await getUserInfo()
    userInfo.value = res
    return res
  }

  const logout = () => {
    // 通知后端吊销当前访问令牌与刷新令牌（失败不阻塞本地登出）
    if (token.value) {
      logoutApi(refreshToken.value).catch(() => {})
    }
    clearToken()
  }

  return {
    token,
    refreshToken,
    userInfo,
    isLoggedIn,
    permissions,
    can,
    setToken,
    clearToken,
    login,
    fetchUserInfo,
    logout
  }
})
