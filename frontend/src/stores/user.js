import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as loginApi, getUserInfo } from '@/api/auth'

export const useUserStore = defineStore('user', () => {
  // State
  const token = ref(localStorage.getItem('token') || '')
  const refreshToken = ref(localStorage.getItem('refreshToken') || '')
  const userInfo = ref(null)
  
  // Getters
  const isLoggedIn = computed(() => !!token.value)
  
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
    console.log('userStore.login 被调用, 参数:', credentials)
    try {
      const res = await loginApi(credentials)
      console.log('loginApi 返回:', res)
      
      // 响应拦截器已经返回了 res.data，即 {access_token, refresh_token, ...}
      // 检查是否有 access_token 字段
      if (!res || !res.access_token) {
        console.error('登录响应格式错误:', res)
        throw new Error('登录响应格式错误')
      }
      
      // res 包含 {access_token, refresh_token, token_type, expires_in}
      setToken(res.access_token, res.refresh_token)
      console.log('token已保存到store和localStorage')
      return res
    } catch (error) {
      console.error('userStore.login 错误:', error)
      throw error
    }
  }
  
  const fetchUserInfo = async () => {
    console.log('userStore.fetchUserInfo 被调用')
    try {
      const res = await getUserInfo()
      console.log('getUserInfo 返回:', res)
      // 响应拦截器已经返回了res.data
      userInfo.value = res
      return res
    } catch (error) {
      console.error('userStore.fetchUserInfo 错误:', error)
      throw error
    }
  }
  
  const logout = () => {
    clearToken()
  }
  
  return {
    token,
    refreshToken,
    userInfo,
    isLoggedIn,
    setToken,
    clearToken,
    login,
    fetchUserInfo,
    logout
  }
})
