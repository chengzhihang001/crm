import axios from 'axios'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'

// 创建 axios 实例
const request = axios.create({
  baseURL: '/api/v1',
  timeout: 30000
})

// 请求拦截器
request.interceptors.request.use(
  (config) => {
    const userStore = useUserStore()
    if (userStore.token) {
      config.headers.Authorization = `Bearer ${userStore.token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器
request.interceptors.response.use(
  (response) => {
    console.log('响应拦截器 - 原始响应:', response)
    const res = response.data
    console.log('响应拦截器 - 响应数据:', res)
    
    // 检查是否是标准响应格式 {code, message, data}
    if (res.code !== undefined && res.message !== undefined) {
      // 标准格式
      if (res.code !== 200) {
        console.log('响应拦截器 - 业务错误:', res.message)
        ElMessage.error(res.message || '请求失败')
        return Promise.reject(new Error(res.message))
      }
      console.log('响应拦截器 - 返回data:', res.data)
      return res.data
    }
    
    // 非标准格式（如登录接口直接返回数据）
    console.log('响应拦截器 - 非标准格式，直接返回')
    return res
  },
  (error) => {
    console.error('响应拦截器 - 请求错误:', error)
    const { response } = error
    console.error('响应拦截器 - 错误响应:', response)
    
    if (response?.status === 401) {
      const userStore = useUserStore()
      userStore.logout()
      window.location.href = '/login'
      ElMessage.error('登录已过期，请重新登录')
    } else if (response?.data?.message) {
      ElMessage.error(response.data.message)
    } else if (response?.data?.detail) {
      ElMessage.error(response.data.detail)
    } else {
      ElMessage.error(error.message || '网络错误')
    }
    return Promise.reject(error)
  }
)

export default request
