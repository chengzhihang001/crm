<template>
  <el-container class="layout-container">
    <!-- 移动端遮罩 -->
    <div v-if="sidebarShow" class="sidebar-mask" @click="sidebarShow = false"></div>
    <!-- 侧边栏 -->
    <el-aside width="220px" class="sidebar" :class="{ show: sidebarShow }">
      <div class="sidebar-header">
        <div class="logo-wrapper">
          <div class="logo-icon">
            <el-icon :size="32"><ScaleToOriginal /></el-icon>
          </div>
          <div class="logo-text">
            <h1>众普企服 CRM</h1>
          </div>
        </div>
      </div>
      
      <el-menu
        :default-active="$route.path"
        router
        class="sidebar-menu"
        background-color="transparent"
        text-color="#bfcbd9"
        active-text-color="#7fd1b0"
        @select="sidebarShow = false"
      >
        <div class="menu-section" v-if="isReferrer">
          <div class="menu-section-title">介绍人</div>
          <el-menu-item index="/referral-portal">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Share /></el-icon>
              <span>介绍人门户</span>
            </div>
          </el-menu-item>
        </div>

        <div class="menu-section" v-if="!isReferrer">
          <div class="menu-section-title">主菜单</div>
          <el-menu-item index="/dashboard">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><HomeFilled /></el-icon>
              <span>首页</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/cases">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><List /></el-icon>
              <span>案件进度</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/customers">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><UserFilled /></el-icon>
              <span>客户管理</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/customer-pool">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><User /></el-icon>
              <span>客户公海池</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/pool-transfers">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Switch /></el-icon>
              <span>可划转名单</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/services">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Service /></el-icon>
              <span>服务管理</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/opportunities">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><TrendCharts /></el-icon>
              <span>销售机会</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/payments">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Money /></el-icon>
              <span>收款管理</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/finance">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Wallet /></el-icon>
              <span>财务管理</span>
            </div>
          </el-menu-item>
        </div>

        <div class="menu-section" v-if="!isReferrer">
          <div class="menu-section-title">协作与流程</div>
          <el-menu-item index="/approvals">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Stamp /></el-icon>
              <span>审批中心</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/referrals">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Share /></el-icon>
              <span>介绍人与提成</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/imports">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Upload /></el-icon>
              <span>导入中心</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/notifications">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><Bell /></el-icon>
              <span>通知与待办</span>
            </div>
          </el-menu-item>
        </div>

        <div class="menu-section" v-if="!isReferrer">
          <div class="menu-section-title">统计报表</div>
          <el-menu-item index="/reports">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><DataLine /></el-icon>
              <span>报表统计</span>
            </div>
          </el-menu-item>
          <el-menu-item index="/sales/performance">
            <div class="menu-item-content">
              <el-icon class="menu-icon"><TrendCharts /></el-icon>
              <span>业绩统计</span>
            </div>
          </el-menu-item>
        </div>
        
        <div class="menu-section" v-if="!isReferrer">
          <div class="menu-section-title">系统设置</div>
          <el-sub-menu index="/system">
            <template #title>
              <div class="menu-item-content">
                <el-icon class="menu-icon"><Setting /></el-icon>
                <span>系统管理</span>
              </div>
            </template>
            <el-menu-item index="/system/users">
              <span>用户管理</span>
            </el-menu-item>
            <el-menu-item index="/system/roles">
              <span>角色管理</span>
            </el-menu-item>
            <el-menu-item index="/system/logs">
              <span>操作日志</span>
            </el-menu-item>
            <el-menu-item index="/system/backups">
              <span>数据备份</span>
            </el-menu-item>
            <el-menu-item index="/system/field-defs">
              <span>字段管理</span>
            </el-menu-item>
            <el-menu-item index="/basedata">
              <span>基础数据</span>
            </el-menu-item>
          </el-sub-menu>
        </div>
      </el-menu>
      
      <!-- 底部用户信息 -->
      <div class="sidebar-footer">
        <div class="user-profile">
          <div class="user-avatar">
            <el-avatar :size="36" :icon="UserFilled" />
          </div>
          <div class="user-info">
            <div class="user-name">{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}</div>
            <div class="user-role">系统管理员</div>
          </div>
        </div>
      </div>
    </el-aside>
    
    <!-- 主内容区 -->
    <el-container class="main-container">
      <el-header class="header">
        <div class="header-left">
          <el-button class="menu-toggle" circle :icon="Menu" @click="sidebarShow = !sidebarShow" />
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-if="currentRouteName">{{ currentRouteName }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <div class="header-actions">
            <el-badge :value="unreadCount" :hidden="!unreadCount" class="action-item">
              <el-button circle class="action-button" @click="$router.push('/notifications')">
                <el-icon><Bell /></el-icon>
              </el-button>
            </el-badge>
            <el-button circle class="action-button">
              <el-icon><Search /></el-icon>
            </el-button>
            <el-button circle class="action-button">
              <el-icon><Setting /></el-icon>
            </el-button>
          </div>
          <el-divider direction="vertical" />
          <el-dropdown @command="handleCommand">
            <div class="user-dropdown">
              <el-avatar :size="32" :icon="UserFilled" />
              <span class="user-name">{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}</span>
              <el-icon class="arrow-icon"><ArrowDown /></el-icon>
            </div>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">
                  <el-icon><User /></el-icon>
                  <span>个人中心</span>
                </el-dropdown-item>
                <el-dropdown-item command="password">
                  <el-icon><Lock /></el-icon>
                  <span>修改密码</span>
                </el-dropdown-item>
                <el-dropdown-item divided command="logout">
                  <el-icon><SwitchButton /></el-icon>
                  <span>退出登录</span>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      
      <el-main class="main">
        <transition name="fade-transform" mode="out-in">
          <router-view />
        </transition>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Menu } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { notifyApi } from '@/api/crud'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const sidebarShow = ref(false)
const unreadCount = ref(0)
const isReferrer = computed(() => userStore.userInfo?.user_type === 'referrer')

onMounted(async () => {
  if (!userStore.userInfo) {
    try { await userStore.fetchUserInfo() } catch (e) { /* ignore */ }
  }
  if (!isReferrer.value) {
    try { const r = await notifyApi.unreadCount(); unreadCount.value = r.count || 0 } catch (e) { /* ignore */ }
  }
})

const currentRouteName = computed(() => {
  return route.meta?.title || ''
})

const handleCommand = (command) => {
  switch (command) {
    case 'logout':
      userStore.logout()
      ElMessage.success('已退出登录')
      router.push('/login')
      break
    case 'profile':
      ElMessage.info('个人中心功能开发中')
      break
    case 'password':
      ElMessage.info('修改密码功能开发中')
      break
  }
}
</script>

<style scoped>
/* 整体布局 */
.layout-container {
  height: 100vh;
  overflow: hidden;
}

/* 侧边栏样式 */
.sidebar {
  background: var(--sidebar-bg);
  display: flex;
  flex-direction: column;
  box-shadow: 4px 0 24px rgba(0, 0, 0, 0.15);
  z-index: 10;
}

.sidebar-header {
  height: 70px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 20px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.1);
}

.logo-wrapper {
  display: flex;
  align-items: center;
  gap: 12px;
}

.logo-icon {
  width: 48px;
  height: 48px;
  background: linear-gradient(135deg, #1f7a58 0%, #186048 100%);
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  box-shadow: 0 4px 12px rgba(31, 122, 88, 0.3);
}

.logo-text h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: #fff;
  letter-spacing: 1px;
}

/* 菜单样式 */
.sidebar-menu {
  flex: 1;
  overflow-y: auto;
  padding: 16px 0;
}

.menu-section {
  margin-bottom: 24px;
}

.menu-section-title {
  padding: 8px 24px;
  font-size: 12px;
  color: rgba(191, 203, 217, 0.6);
  text-transform: uppercase;
  letter-spacing: 1px;
  font-weight: 600;
}

.menu-item-content {
  display: flex;
  align-items: center;
  gap: 12px;
}

.menu-icon {
  font-size: 18px;
  width: 20px;
  text-align: center;
}

.el-menu-item {
  border-radius: 8px !important;
  margin: 4px 12px !important;
  padding: 12px 16px !important;
  transition: all 0.2s ease;
}

.el-menu-item:hover {
  background-color: rgba(255, 255, 255, 0.05) !important;
}

.el-menu-item.is-active {
  background: linear-gradient(90deg, rgba(31, 122, 88, 0.22) 0%, transparent 100%) !important;
  color: #7fd1b0 !important;
}

.el-sub-menu {
  border-radius: 8px !important;
  margin: 4px 12px !important;
}

.el-sub-menu .el-menu-item {
  padding-left: 48px !important;
}

/* 侧边栏底部用户信息 */
.sidebar-footer {
  padding: 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(0, 0, 0, 0.2);
}

.user-profile {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.05);
  transition: all 0.2s ease;
  cursor: pointer;
}

.user-profile:hover {
  background: rgba(255, 255, 255, 0.1);
}

.user-avatar {
  flex-shrink: 0;
}

.user-info {
  flex: 1;
  overflow: hidden;
}

.user-name {
  font-size: 14px;
  font-weight: 600;
  color: #fff;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.user-role {
  font-size: 12px;
  color: rgba(191, 203, 217, 0.8);
  margin-top: 2px;
}

/* 主容器 */
.main-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* 头部样式 */
.header {
  height: 60px;
  background: var(--header-bg);
  box-shadow: var(--header-shadow);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  z-index: 5;
}

.header-left {
  display: flex;
  align-items: center;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.action-item {
  cursor: pointer;
}

.action-button {
  width: 40px;
  height: 40px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  transition: all 0.2s ease;
}

.action-button:hover {
  background: var(--bg-color-dark);
  color: var(--primary-color);
  transform: translateY(-2px);
}

.user-dropdown {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  padding: 6px 12px;
  border-radius: 20px;
  transition: all 0.2s ease;
}

.user-dropdown:hover {
  background: var(--bg-color-dark);
}

.user-name {
  font-size: 14px;
  color: var(--text-primary);
  font-weight: 500;
}

.arrow-icon {
  font-size: 14px;
  color: var(--text-secondary);
}

/* 主内容区 */
.main {
  flex: 1;
  background: var(--bg-color);
  padding: 24px;
  overflow-y: auto;
}

/* 页面过渡动画 */
.fade-transform-enter-active,
.fade-transform-leave-active {
  transition: all 0.3s ease;
}

.fade-transform-enter-from {
  opacity: 0;
  transform: translateX(10px);
}

.fade-transform-leave-to {
  opacity: 0;
  transform: translateX(-10px);
}

/* 滚动条美化 */
.sidebar-menu::-webkit-scrollbar {
  width: 4px;
}

.sidebar-menu::-webkit-scrollbar-track {
  background: transparent;
}

.sidebar-menu::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.2);
  border-radius: 2px;
}

.sidebar-menu::-webkit-scrollbar-thumb:hover {
  background: rgba(255, 255, 255, 0.3);
}

/* 响应式设计 */
@media (max-width: 1200px) {
  .sidebar {
    width: 200px !important;
  }
  
  .logo-text h1 {
    font-size: 18px;
  }
  
  .header {
    padding: 0 16px;
  }
  
  .main {
    padding: 16px;
  }
}

.menu-toggle {
  display: none;
}

@media (max-width: 768px) {
  .sidebar {
    position: fixed;
    left: -220px;
    top: 0;
    bottom: 0;
    transition: left 0.3s ease;
    z-index: 2001;
  }
  
  .sidebar.show {
    left: 0;
  }

  .sidebar-mask {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.35);
    z-index: 2000;
  }

  .menu-toggle {
    display: inline-flex;
    margin-right: 8px;
  }
  
  .header {
    padding: 0 16px;
  }
  
  .header-actions {
    display: none;
  }
  
  .user-name {
    display: none;
  }
}
</style>
