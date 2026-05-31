import axios from 'axios'
import type { CityValidationResponse, TripFormData, TripPlanResponse } from '@/types'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 1200000, // 20分钟超时，复杂行程生成可能耗时较长
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器
apiClient.interceptors.request.use(
  (config) => {
    console.log('发送请求:', config.method?.toUpperCase(), config.url)
    return config
  },
  (error) => {
    console.error('请求错误:', error)
    return Promise.reject(error)
  }
)

// 响应拦截器
apiClient.interceptors.response.use(
  (response) => {
    console.log('收到响应:', response.status, response.config.url)
    return response
  },
  (error) => {
    console.error('响应错误:', error.response?.status, error.message)
    return Promise.reject(error)
  }
)

/**
 * 生成旅行计划
 */
export async function generateTripPlan(formData: TripFormData, signal?: AbortSignal): Promise<TripPlanResponse> {
  try {
    const response = await apiClient.post<TripPlanResponse>('/api/trip/plan', formData, { signal })
    return response.data
  } catch (error: any) {
    if (axios.isCancel(error) || error.code === 'ERR_CANCELED') {
      throw error
    }
    console.error('生成旅行计划失败:', error)
    throw new Error(error.response?.data?.detail || error.message || '生成旅行计划失败')
  }
}

/**
 * 校验城市是否能被地图服务识别
 */
export async function validateCity(city: string, signal?: AbortSignal): Promise<CityValidationResponse> {
  try {
    const response = await apiClient.get<CityValidationResponse>('/api/map/city/validate', {
      params: { city },
      signal
    })
    return response.data
  } catch (error: any) {
    if (axios.isCancel(error) || error.code === 'ERR_CANCELED') {
      throw error
    }
    console.error('城市校验失败:', error)
    throw new Error(error.response?.data?.detail || error.message || '城市校验失败')
  }
}

/**
 * 健康检查
 */
export async function healthCheck(): Promise<any> {
  try {
    const response = await apiClient.get('/health')
    return response.data
  } catch (error: any) {
    console.error('健康检查失败:', error)
    throw new Error(error.message || '健康检查失败')
  }
}

export default apiClient

