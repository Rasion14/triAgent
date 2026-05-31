<template>
  <div class="home-container">
    <DynamicBackground variant="home" />

    <main class="home-shell">
      <!-- 页面标题 -->
      <div class="page-header">
        <div class="icon-wrapper">
          <span class="icon">✈️</span>
        </div>
        <div class="title-kicker">AI TRIP ATELIER</div>
        <h1 class="page-title">智能旅行助手</h1>
        <p class="page-subtitle">基于AI的个性化旅行规划,让每一次出行都完美无忧</p>

        <div class="inspiration-panel">
          <div class="inspiration-card wide">
            <span class="inspiration-label">今日灵感</span>
            <strong>山海、街巷、市集与夜色</strong>
          </div>
          <div class="inspiration-card">
            <span class="inspiration-label">路线密度</span>
            <strong>舒展</strong>
          </div>
          <div class="inspiration-card">
            <span class="inspiration-label">体验节奏</span>
            <strong>鲜活</strong>
          </div>
        </div>

        <div class="journey-ribbon">
          <span>城市</span>
          <i />
          <span>天气</span>
          <i />
          <span>景点</span>
          <i />
          <span>预算</span>
        </div>
      </div>

      <a-card class="form-card" :bordered="false">
      <a-form
        :model="formData"
        layout="vertical"
        @finish="handleSubmit"
      >
        <!-- 第一步:目的地和日期 -->
        <div class="form-section">
          <div class="section-header">
            <span class="section-icon">📍</span>
            <span class="section-title">目的地与日期</span>
          </div>

          <a-row :gutter="24">
            <a-col :xs="24" :lg="8">
              <a-form-item
                name="city"
                :rules="[{ required: true, message: '请输入目的地城市' }]"
                :validate-status="cityValidateStatus"
                :help="cityHelpText"
              >
                <template #label>
                  <span class="form-label">目的地城市</span>
                </template>
                <a-input
                  v-model:value="formData.city"
                  placeholder="例如: 北京"
                  size="large"
                  class="custom-input"
                  :disabled="loading"
                  @blur="validateCityField(false)"
                  @input="clearCityValidation"
                >
                  <template #prefix>
                    <span style="color: #1890ff;">🏙️</span>
                  </template>
                </a-input>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :md="8" :lg="6">
              <a-form-item name="start_date" :rules="[{ required: true, message: '请选择开始日期' }]">
                <template #label>
                  <span class="form-label">开始日期</span>
                </template>
                <a-date-picker
                  v-model:value="formData.start_date"
                  style="width: 100%"
                  size="large"
                  class="custom-input"
                  placeholder="选择日期"
                />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :md="8" :lg="6">
              <a-form-item name="end_date" :rules="[{ required: true, message: '请选择结束日期' }]">
                <template #label>
                  <span class="form-label">结束日期</span>
                </template>
                <a-date-picker
                  v-model:value="formData.end_date"
                  style="width: 100%"
                  size="large"
                  class="custom-input"
                  placeholder="选择日期"
                />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :md="8" :lg="4">
              <a-form-item>
                <template #label>
                  <span class="form-label">旅行天数</span>
                </template>
                <div class="days-display-compact">
                  <span class="days-value">{{ formData.travel_days }}</span>
                  <span class="days-unit">天</span>
                </div>
              </a-form-item>
            </a-col>
          </a-row>
        </div>

        <!-- 第二步:偏好设置 -->
        <div class="form-section">
          <div class="section-header">
            <span class="section-icon">⚙️</span>
            <span class="section-title">偏好设置</span>
          </div>

          <a-row :gutter="24">
            <a-col :xs="24" :lg="8">
              <a-form-item name="transportation">
                <template #label>
                  <span class="form-label">交通方式</span>
                </template>
                <a-select v-model:value="formData.transportation" size="large" class="custom-select">
                  <a-select-option value="公共交通">🚇 公共交通</a-select-option>
                  <a-select-option value="自驾">🚗 自驾</a-select-option>
                  <a-select-option value="步行">🚶 步行</a-select-option>
                  <a-select-option value="混合">🔀 混合</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :lg="8">
              <a-form-item name="accommodation">
                <template #label>
                  <span class="form-label">住宿偏好</span>
                </template>
                <a-select v-model:value="formData.accommodation" size="large" class="custom-select">
                  <a-select-option value="经济型酒店">💰 经济型酒店</a-select-option>
                  <a-select-option value="舒适型酒店">🏨 舒适型酒店</a-select-option>
                  <a-select-option value="豪华酒店">⭐ 豪华酒店</a-select-option>
                  <a-select-option value="民宿">🏡 民宿</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :lg="8">
              <a-form-item name="preferences">
                <template #label>
                  <span class="form-label">旅行偏好</span>
                </template>
                <div class="preference-tags">
                  <a-checkbox-group v-model:value="formData.preferences" class="custom-checkbox-group">
                    <a-checkbox value="历史文化" class="preference-tag">🏛️ 历史文化</a-checkbox>
                    <a-checkbox value="自然风光" class="preference-tag">🏞️ 自然风光</a-checkbox>
                    <a-checkbox value="美食" class="preference-tag">🍜 美食</a-checkbox>
                    <a-checkbox value="购物" class="preference-tag">🛍️ 购物</a-checkbox>
                    <a-checkbox value="艺术" class="preference-tag">🎨 艺术</a-checkbox>
                    <a-checkbox value="休闲" class="preference-tag">☕ 休闲</a-checkbox>
                  </a-checkbox-group>
                </div>
              </a-form-item>
            </a-col>
          </a-row>
        </div>

        <!-- 第三步:额外要求 -->
        <div class="form-section">
          <div class="section-header">
            <span class="section-icon">💬</span>
            <span class="section-title">额外要求</span>
          </div>

          <a-form-item name="free_text_input">
            <a-textarea
              v-model:value="formData.free_text_input"
              placeholder="请输入您的额外要求,例如:想去看升旗、需要无障碍设施、对海鲜过敏等..."
              :rows="3"
              size="large"
              class="custom-textarea"
            />
          </a-form-item>
        </div>

        <!-- 提交按钮 -->
        <a-form-item>
          <div class="submit-actions" :class="{ active: loading }">
            <a-button
              type="primary"
              html-type="submit"
              :loading="loading"
              size="large"
              :block="!loading"
              class="submit-button"
            >
              <template v-if="!loading">
                <span class="button-icon">🚀</span>
                <span>开始规划我的旅行</span>
              </template>
              <template v-else>
                <span>正在生成中...</span>
              </template>
            </a-button>
            <a-button
              v-if="loading"
              danger
              size="large"
              html-type="button"
              class="cancel-button"
              @click="cancelGeneration"
            >
              取消生成
            </a-button>
          </div>
        </a-form-item>

        <!-- 加载进度条 -->
        <a-form-item v-if="loading">
          <div class="loading-container">
            <a-progress
              :percent="loadingProgress"
              status="active"
              :stroke-color="{
                '0%': '#10b981',
                '100%': '#2f80ed',
              }"
              :stroke-width="10"
            />
            <p class="loading-status">
              {{ loadingStatus }}
            </p>
          </div>
        </a-form-item>
      </a-form>
      </a-card>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, reactive, watch } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import axios from 'axios'
import DynamicBackground from '@/components/DynamicBackground.vue'
import { generateTripPlan, validateCity } from '@/services/api'
import type { CityValidationResult, TripFormData } from '@/types'
import type { Dayjs } from 'dayjs'

const router = useRouter()
const loading = ref(false)
const loadingProgress = ref(0)
const loadingStatus = ref('')
const cityChecking = ref(false)
const cityValidation = ref<CityValidationResult | null>(null)
const cityCheckController = ref<AbortController | null>(null)
const planController = ref<AbortController | null>(null)
const progressTimer = ref<number | null>(null)
const cancelledByUser = ref(false)
const requestToken = ref(0)

type HomeFormData = Omit<TripFormData, 'start_date' | 'end_date'> & {
  start_date: Dayjs | null
  end_date: Dayjs | null
}

const formData = reactive<HomeFormData>({
  city: '',
  start_date: null,
  end_date: null,
  travel_days: 1,
  transportation: '公共交通',
  accommodation: '经济型酒店',
  preferences: [],
  free_text_input: ''
})

const cityValidateStatus = computed(() => {
  if (cityChecking.value) return 'validating'
  if (!cityValidation.value) return undefined
  return cityValidation.value.valid ? 'success' : 'error'
})

const cityHelpText = computed(() => {
  if (cityChecking.value) return '正在校验城市...'
  if (!cityValidation.value) return undefined
  if (cityValidation.value.valid) return cityValidation.value.message
  const suggestions = cityValidation.value.suggestions.filter(Boolean)
  return suggestions.length
    ? `${cityValidation.value.message}，可选：${suggestions.join('、')}`
    : cityValidation.value.message
})

const normalizeCity = (city: string) => city.replace(/\s+/g, '').trim()

const clearProgressTimer = () => {
  if (progressTimer.value !== null) {
    window.clearInterval(progressTimer.value)
    progressTimer.value = null
  }
}

const clearCityValidation = () => {
  cityCheckController.value?.abort()
  cityCheckController.value = null
  cityChecking.value = false
  cityValidation.value = null
}

const validateCityField = async (showError = true): Promise<CityValidationResult | null> => {
  const city = normalizeCity(formData.city)
  if (!city) {
    cityValidation.value = {
      valid: false,
      input_city: '',
      message: '请输入目的地城市',
      suggestions: []
    }
    if (showError) message.error('请输入目的地城市')
    return null
  }

  cityCheckController.value?.abort()
  const controller = new AbortController()
  cityCheckController.value = controller
  cityChecking.value = true

  try {
    const response = await validateCity(city, controller.signal)
    if (controller.signal.aborted) return null

    cityValidation.value = response.data
    if (!response.data.valid && showError) {
      message.warning(response.data.message || '城市名称可能不准确')
    }
    return response.data
  } catch (error: any) {
    if (axios.isCancel(error) || error.code === 'ERR_CANCELED') {
      return null
    }
    cityValidation.value = {
      valid: false,
      input_city: city,
      message: error.message || '城市校验失败，请稍后重试',
      suggestions: []
    }
    if (showError) message.error(cityValidation.value.message)
    return null
  } finally {
    if (cityCheckController.value === controller) {
      cityCheckController.value = null
      cityChecking.value = false
    }
  }
}

// 监听日期变化,自动计算旅行天数
watch([() => formData.start_date, () => formData.end_date], ([start, end]) => {
  if (start && end) {
    const days = end.diff(start, 'day') + 1
    if (days > 0 && days <= 30) {
      formData.travel_days = days
    } else if (days > 30) {
      message.warning('旅行天数不能超过30天')
      formData.end_date = null
    } else {
      message.warning('结束日期不能早于开始日期')
      formData.end_date = null
    }
  }
})

const handleSubmit = async () => {
  if (loading.value) return

  if (!formData.start_date || !formData.end_date) {
    message.error('请选择日期')
    return
  }

  const cityResult = await validateCityField(true)
  if (!cityResult?.valid) {
    return
  }

  loading.value = true
  loadingProgress.value = 0
  loadingStatus.value = '正在初始化...'
  cancelledByUser.value = false
  const currentToken = requestToken.value + 1
  requestToken.value = currentToken
  const controller = new AbortController()
  planController.value = controller

  // 模拟进度更新
  progressTimer.value = window.setInterval(() => {
    if (loadingProgress.value < 90) {
      loadingProgress.value += 10

      // 更新状态文本
      if (loadingProgress.value <= 30) {
        loadingStatus.value = '🔍 正在搜索景点...'
      } else if (loadingProgress.value <= 50) {
        loadingStatus.value = '🌤️ 正在查询天气...'
      } else if (loadingProgress.value <= 70) {
        loadingStatus.value = '🏨 正在推荐酒店...'
      } else {
        loadingStatus.value = '📋 正在生成行程计划...'
      }
    }
  }, 500)

  try {
    const requestData: TripFormData = {
      city: cityResult.canonical_city || normalizeCity(formData.city),
      start_date: formData.start_date.format('YYYY-MM-DD'),
      end_date: formData.end_date.format('YYYY-MM-DD'),
      travel_days: formData.travel_days,
      transportation: formData.transportation,
      accommodation: formData.accommodation,
      preferences: formData.preferences,
      free_text_input: formData.free_text_input
    }

    const response = await generateTripPlan(requestData, controller.signal)

    clearProgressTimer()
    loadingProgress.value = 100
    loadingStatus.value = '✅ 完成!'

    if (response.success && response.data) {
      // 保存到sessionStorage
      sessionStorage.setItem('tripPlan', JSON.stringify(response.data))

      message.success('旅行计划生成成功!')

      // 短暂延迟后跳转
      setTimeout(() => {
        router.push('/result')
      }, 500)
    } else {
      message.error(response.message || '生成失败')
    }
  } catch (error: any) {
    clearProgressTimer()
    if (axios.isCancel(error) || error.code === 'ERR_CANCELED') {
      loadingStatus.value = '已取消本次生成'
      if (!cancelledByUser.value) {
        message.info('已取消本次旅行计划生成')
      }
      return
    }
    message.error(error.message || '生成旅行计划失败,请稍后重试')
  } finally {
    planController.value = null
    const resetDelay = cancelledByUser.value ? 0 : 1000
    window.setTimeout(() => {
      if (requestToken.value !== currentToken) return
      loading.value = false
      loadingProgress.value = 0
      loadingStatus.value = ''
      cancelledByUser.value = false
    }, resetDelay)
  }
}

const cancelGeneration = () => {
  if (!loading.value) return
  cancelledByUser.value = true
  loadingStatus.value = '正在取消本次生成...'
  clearProgressTimer()
  planController.value?.abort()
  message.info('已取消本次生成，你可以修改城市后重新规划')
}

onBeforeUnmount(() => {
  clearProgressTimer()
  cityCheckController.value?.abort()
  planController.value?.abort()
})
</script>

<style scoped>
.home-container {
  min-height: 100vh;
  background: #102018;
  padding: 56px 20px;
  position: relative;
  overflow: hidden auto;
  isolation: isolate;
}

.home-shell {
  width: min(1440px, 100%);
  min-height: calc(100vh - 112px);
  margin: 0 auto;
  display: grid;
  grid-template-columns: minmax(300px, 0.82fr) minmax(640px, 1.18fr);
  gap: 28px;
  align-items: center;
  position: relative;
  z-index: 1;
}

/* 页面标题 */
.page-header {
  text-align: left;
  max-width: 560px;
  margin: 0;
  animation: fadeInDown 0.8s ease-out;
  position: relative;
  z-index: 1;
}

.icon-wrapper {
  margin-bottom: 16px;
}

.icon {
  font-size: 64px;
  display: inline-block;
  animation: bounce 2s infinite;
  filter: drop-shadow(0 12px 22px rgba(0, 0, 0, 0.32));
}

@keyframes bounce {
  0%, 100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-20px);
  }
}

.page-title {
  font-size: clamp(38px, 6vw, 68px);
  font-weight: 800;
  color: #ffffff;
  margin-bottom: 16px;
  text-shadow: 0 16px 40px rgba(0, 0, 0, 0.35);
  letter-spacing: 0;
}

.title-kicker {
  width: fit-content;
  margin-bottom: 12px;
  padding: 6px 10px;
  border-radius: 999px;
  color: #0f5132;
  background: rgba(255, 255, 255, 0.82);
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0;
}

.page-subtitle {
  font-size: 20px;
  color: rgba(255, 255, 255, 0.9);
  margin: 0;
  font-weight: 300;
  line-height: 1.7;
}

.inspiration-panel {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 28px;
}

.inspiration-card {
  min-height: 92px;
  padding: 16px;
  border-radius: 8px;
  color: white;
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid rgba(255, 255, 255, 0.32);
  backdrop-filter: blur(14px);
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.18);
  transition: transform 0.28s ease, background 0.28s ease;
}

.inspiration-card:hover {
  transform: translateY(-4px);
  background: rgba(255, 255, 255, 0.22);
}

.inspiration-card.wide {
  grid-column: 1 / -1;
  background:
    linear-gradient(135deg, rgba(249, 115, 22, 0.38), rgba(16, 185, 129, 0.26)),
    rgba(255, 255, 255, 0.16);
}

.inspiration-label {
  display: block;
  margin-bottom: 8px;
  color: rgba(255, 255, 255, 0.76);
  font-size: 12px;
}

.inspiration-card strong {
  display: block;
  font-size: 20px;
  line-height: 1.35;
}

.journey-ribbon {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 22px;
  color: rgba(255, 255, 255, 0.88);
  font-weight: 700;
}

.journey-ribbon span {
  padding: 7px 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid rgba(255, 255, 255, 0.24);
}

.journey-ribbon i {
  width: 28px;
  height: 2px;
  border-radius: 999px;
  background: linear-gradient(90deg, #fbbf24, #34d399, #60a5fa);
}

/* 表单卡片 */
.form-card {
  width: 100%;
  margin: 0;
  border-radius: 8px;
  box-shadow: 0 30px 80px rgba(0, 0, 0, 0.28);
  animation: fadeInUp 0.8s ease-out;
  position: relative;
  z-index: 1;
  backdrop-filter: blur(18px);
  background: rgba(255, 255, 255, 0.88) !important;
  border: 1px solid rgba(255, 255, 255, 0.54);
}

/* 表单分区 */
.form-section {
  margin-bottom: 32px;
  padding: 24px;
  background:
    linear-gradient(135deg, rgba(255, 255, 255, 0.92), rgba(240, 253, 244, 0.78)),
    linear-gradient(90deg, rgba(16, 185, 129, 0.08), rgba(47, 128, 237, 0.08));
  border-radius: 8px;
  border: 1px solid rgba(34, 139, 100, 0.16);
  transition: all 0.3s ease;
}

.form-section:hover {
  box-shadow: 0 14px 30px rgba(16, 185, 129, 0.14);
  transform: translateY(-2px);
}

.section-header {
  display: flex;
  align-items: center;
  margin-bottom: 20px;
  padding-bottom: 12px;
  border-bottom: 2px solid rgba(16, 185, 129, 0.36);
}

.section-icon {
  font-size: 24px;
  margin-right: 12px;
}

.section-title {
  font-size: 18px;
  font-weight: 600;
  color: #173f31;
}

/* 表单标签 */
.form-label {
  font-size: 15px;
  font-weight: 500;
  color: #555;
}

/* 自定义输入框 */
.custom-input :deep(.ant-input),
.custom-input :deep(.ant-picker) {
  border-radius: 12px;
  border: 2px solid #e8e8e8;
  transition: all 0.3s ease;
}

.custom-input :deep(.ant-input:hover),
.custom-input :deep(.ant-picker:hover) {
  border-color: #10b981;
}

.custom-input :deep(.ant-input:focus),
.custom-input :deep(.ant-picker-focused) {
  border-color: #10b981;
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.12);
}

/* 自定义选择框 */
.custom-select :deep(.ant-select-selector) {
  border-radius: 12px !important;
  border: 2px solid #e8e8e8 !important;
  transition: all 0.3s ease;
}

.custom-select:hover :deep(.ant-select-selector) {
  border-color: #10b981 !important;
}

.custom-select :deep(.ant-select-focused .ant-select-selector) {
  border-color: #10b981 !important;
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.12) !important;
}

/* 天数显示 - 紧凑版 */
.days-display-compact {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 40px;
  padding: 8px 16px;
  background: linear-gradient(135deg, #10b981 0%, #2f80ed 100%);
  border-radius: 8px;
  color: white;
}

.days-display-compact .days-value {
  font-size: 24px;
  font-weight: 700;
  margin-right: 4px;
}

.days-display-compact .days-unit {
  font-size: 14px;
}

/* 偏好标签 */
.preference-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.custom-checkbox-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

.preference-tag :deep(.ant-checkbox-wrapper) {
  margin: 0 !important;
  padding: 8px 16px;
  border: 2px solid #e8e8e8;
  border-radius: 8px;
  transition: all 0.3s ease;
  background: white;
  font-size: 14px;
}

.preference-tag :deep(.ant-checkbox-wrapper:hover) {
  border-color: #10b981;
  background: #ecfdf5;
}

.preference-tag :deep(.ant-checkbox-wrapper-checked) {
  border-color: #10b981;
  background: linear-gradient(135deg, #10b981 0%, #2f80ed 100%);
  color: white;
}

/* 自定义文本域 */
.custom-textarea :deep(.ant-input) {
  border-radius: 12px;
  border: 2px solid #e8e8e8;
  transition: all 0.3s ease;
}

.custom-textarea :deep(.ant-input:hover) {
  border-color: #10b981;
}

.custom-textarea :deep(.ant-input:focus) {
  border-color: #10b981;
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.12);
}

/* 提交按钮 */
.submit-actions {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}

.submit-actions.active {
  grid-template-columns: minmax(0, 1fr) 150px;
}

.submit-button {
  height: 56px;
  border-radius: 8px;
  font-size: 18px;
  font-weight: 600;
  background: linear-gradient(135deg, #f97316 0%, #10b981 48%, #2f80ed 100%);
  border: none;
  box-shadow: 0 12px 28px rgba(16, 185, 129, 0.32);
  transition: all 0.3s ease;
}

.submit-button:hover {
  transform: translateY(-2px);
  box-shadow: 0 18px 38px rgba(47, 128, 237, 0.34);
}

.submit-button:active {
  transform: translateY(0);
}

.cancel-button {
  height: 56px;
  border-radius: 8px;
  font-weight: 700;
  background: rgba(255, 255, 255, 0.88);
  box-shadow: 0 12px 28px rgba(220, 38, 38, 0.16);
}

.button-icon {
  margin-right: 8px;
  font-size: 20px;
}

/* 加载容器 */
.loading-container {
  text-align: center;
  padding: 24px;
  background: linear-gradient(135deg, #f0fdf4 0%, #eff6ff 100%);
  border-radius: 8px;
  border: 2px dashed #10b981;
}

.loading-status {
  margin-top: 16px;
  color: #0f8a61;
  font-size: 18px;
  font-weight: 500;
}

@media (max-width: 768px) {
  .home-container {
    padding: 32px 12px;
  }

  .home-shell {
    min-height: auto;
    grid-template-columns: 1fr;
  }

  .page-header {
    text-align: center;
    max-width: none;
  }

  .title-kicker {
    margin-left: auto;
    margin-right: auto;
  }

  .inspiration-panel {
    grid-template-columns: 1fr;
  }

  .journey-ribbon {
    justify-content: center;
  }

  .form-section {
    padding: 18px;
  }

  .submit-actions.active {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 1180px) {
  .home-shell {
    grid-template-columns: 1fr;
    align-items: start;
  }

  .page-header {
    max-width: 900px;
    margin: 0 auto;
    text-align: center;
  }

  .title-kicker {
    margin-left: auto;
    margin-right: auto;
  }
}

/* 动画 */
@keyframes fadeInDown {
  from {
    opacity: 0;
    transform: translateY(-30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>

