<template>
  <div class="login-container">
    <!-- 背景装饰 -->
    <div class="bg-decoration">
      <div class="gradient-orb orb-1"></div>
      <div class="gradient-orb orb-2"></div>
      <div class="gradient-orb orb-3"></div>
      <div class="grid-pattern"></div>
    </div>
    
    <div class="login-wrapper">
      <!-- 左侧品牌区域 -->
      <div class="login-left">
        <div class="brand-content">
          <div class="logo-wrapper">
            <div class="logo-icon">
              <el-icon :size="48"><ScaleToOriginal /></el-icon>
            </div>
          </div>
          <h1 class="brand-title">众普企服 CRM</h1>
          <p class="brand-subtitle">专业 · 高效 · 智能</p>
          
          <div class="brand-description">
            <p>一站式客户关系管理系统，助力企业数字化转型</p>
          </div>
          
          <div class="features">
            <div class="feature-item">
              <div class="feature-icon">
                <el-icon><User /></el-icon>
              </div>
              <div class="feature-text">
                <div class="feature-title">客户管理</div>
                <div class="feature-desc">全生命周期管理</div>
              </div>
            </div>
            <div class="feature-item">
              <div class="feature-icon">
                <el-icon><TrendCharts /></el-icon>
              </div>
              <div class="feature-text">
                <div class="feature-title">销售追踪</div>
                <div class="feature-desc">实时数据分析</div>
              </div>
            </div>
            <div class="feature-item">
              <div class="feature-icon">
                <el-icon><DataLine /></el-icon>
              </div>
              <div class="feature-text">
                <div class="feature-title">智能报表</div>
                <div class="feature-desc">多维度数据展示</div>
              </div>
            </div>
          </div>
        </div>
      </div>
      
      <!-- 右侧登录表单 -->
      <div class="login-right">
        <div class="login-box">
          <div class="login-header">
            <h2 class="login-title">欢迎回来</h2>
          </div>
          
          <el-form
            ref="formRef"
            :model="form"
            :rules="rules"
            class="login-form"
            @keyup.enter="handleLogin"
          >
            <el-form-item prop="username">
              <div class="input-wrapper">
                <el-icon class="input-icon"><User /></el-icon>
                <el-input
                  v-model="form.username"
                  placeholder="请输入用户名"
                  size="large"
                  class="login-input"
                />
              </div>
            </el-form-item>
            
            <el-form-item prop="password">
              <div class="input-wrapper">
                <el-icon class="input-icon"><Lock /></el-icon>
                <el-input
                  v-model="form.password"
                  type="password"
                  placeholder="请输入密码"
                  size="large"
                  show-password
                  class="login-input"
                />
              </div>
            </el-form-item>
            
            <div class="form-options">
              <el-checkbox v-model="rememberMe" size="large">记住我</el-checkbox>
            </div>
            
            <el-form-item>
              <el-button
                type="primary"
                size="large"
                :loading="loading"
                class="login-button"
                @click="handleLogin"
              >
                <span class="button-content">
                  <span v-if="!loading">立即登录</span>
                  <span v-else>登录中...</span>
                </span>
              </el-button>
            </el-form-item>
          </el-form>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock, Check, ScaleToOriginal, TrendCharts, DataLine } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()
const formRef = ref()
const loading = ref(false)
const rememberMe = ref(false)

const form = reactive({
  username: '',
  password: ''
})

const rules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 20, message: '用户名长度在 3-20 个字符', trigger: 'blur' }
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 8, message: '密码长度不能少于 8 位', trigger: 'blur' }
  ]
}

const handleLogin = async () => {
  try {
    const valid = await formRef.value.validate().catch(() => false)
    if (!valid) {
      ElMessage.error('请填写用户名和密码')
      return
    }
    
    loading.value = true
    
    await userStore.login({
      username: form.username,
      password: form.password
    })
    
    await userStore.fetchUserInfo()
    
    ElMessage.success('登录成功')
    if (userStore.userInfo?.user_type === 'referrer') {
      await router.replace('/referral-portal')
    } else {
      await router.replace('/')
    }
  } catch (error) {
    ElMessage.error(error.message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-container {
  width: 100%;
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f1f3ef;
  position: relative;
  overflow: hidden;
}

.bg-decoration {
  display: none;
}

.login-wrapper {
  display: flex;
  width: 860px;
  max-width: 92vw;
  background: #ffffff;
  border: 1px solid #e4e8e0;
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
  overflow: hidden;
  position: relative;
  z-index: 1;
}

.login-left {
  flex: 1;
  background: linear-gradient(160deg, #163024 0%, #1e4535 55%, #1f7a58 100%);
  padding: 48px 40px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  color: #fff;
}

.brand-content {
  position: relative;
}

.logo-wrapper {
  margin-bottom: 20px;
}

.logo-icon {
  width: 56px;
  height: 56px;
  background: rgba(255, 255, 255, 0.16);
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.brand-title {
  font-size: 26px;
  font-weight: 600;
  margin: 0 0 10px 0;
}

.brand-subtitle {
  font-size: 14px;
  opacity: 0.9;
  margin: 0 0 28px 0;
}

.brand-description {
  margin-bottom: 28px;
}

.brand-description p {
  font-size: 14px;
  opacity: 0.9;
  margin: 0;
}

.features {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.feature-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 4px;
}

.feature-icon {
  width: 36px;
  height: 36px;
  background: rgba(255, 255, 255, 0.16);
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  flex-shrink: 0;
}

.feature-title {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 2px;
}

.feature-desc {
  font-size: 12px;
  opacity: 0.88;
}

.login-right {
  width: 420px;
  padding: 48px 44px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  background: #ffffff;
}

.login-box {
  width: 100%;
}

.login-header {
  text-align: left;
  margin-bottom: 24px;
}

.login-title {
  font-size: 22px;
  font-weight: 600;
  color: #1d2129;
  margin: 0;
}

.login-form {
  margin-top: 16px;
}

.input-wrapper {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
}

.input-icon {
  position: absolute;
  left: 12px;
  font-size: 16px;
  color: #6b7368;
  z-index: 1;
  pointer-events: none;
}

.login-input {
  width: 100%;
}

.login-input :deep(.el-input__wrapper) {
  border-radius: 4px;
  box-shadow: 0 0 0 1px #cfd6ca inset;
  padding: 4px 12px 4px 36px;
  background: #ffffff;
}

.login-input :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #1f7a58 inset;
}

.login-input :deep(.el-input__inner) {
  height: 32px;
  font-size: 14px;
  color: #1d2129;
}

.form-options {
  display: flex;
  align-items: center;
  margin: 8px 0 20px 0;
}

.login-button {
  width: 100%;
  height: 40px;
  border-radius: 4px;
  font-size: 15px;
  background: #1f7a58;
  border: 1px solid #1f7a58;
  box-shadow: none;
}

.login-button:hover {
  background: #186048;
  border-color: #186048;
}

.button-content {
  display: flex;
  align-items: center;
  justify-content: center;
}

@media (max-width: 768px) {
  .login-left {
    display: none;
  }

  .login-wrapper {
    width: 420px;
  }

  .login-right {
    width: 100%;
    padding: 36px 28px;
  }
}
</style>
