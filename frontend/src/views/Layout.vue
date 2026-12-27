<template>
  <el-container class="layout-container">
    <!-- 移动端遮罩 -->
    <div v-if="sidebarShow && !isEmbed" class="sidebar-mask" @click="sidebarShow = false"></div>
    <!-- 侧边栏（内嵌工作台时隐藏，避免与工作台导航重复） -->
    <el-aside v-if="!isEmbed" width="208px" class="sidebar" :class="{ show: sidebarShow }">
      <div class="sidebar-header">
        <div class="logo-wrapper">
          <div class="logo-icon">
            <el-icon :size="20"><ScaleToOriginal /></el-icon>
          </div>
          <div class="logo-text">
            <h1>众普企服 CRM</h1>
          </div>
        </div>
      </div>

      <el-menu
        :default-active="activeMenu"
        router
        class="sidebar-menu"
        background-color="transparent"
        text-color="#b9d0c4"
        active-text-color="#ffffff"
        @select="sidebarShow = false"
      >
        <!-- 介绍人账号仅显示门户入口 -->
        <el-menu-item v-if="isReferrer" index="/referral-portal">
          <el-icon><Share /></el-icon>
          <span>介绍人门户</span>
        </el-menu-item>

        <!-- 内部员工一级平铺菜单 -->
        <template v-if="!isReferrer">
          <el-menu-item index="/dashboard">
            <el-icon><HomeFilled /></el-icon>
            <span>首页</span>
          </el-menu-item>
          <el-menu-item v-if="can('case:view')" index="/cases">
            <el-icon><List /></el-icon>
            <span>案件进度</span>
          </el-menu-item>
          <el-menu-item v-if="can('customer:view')" index="/customers">
            <el-icon><UserFilled /></el-icon>
            <span>客户管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('customer:view')" index="/follow-tasks">
            <el-icon><Calendar /></el-icon>
            <span>跟进任务</span>
          </el-menu-item>
          <el-menu-item v-if="can('customer:view')" index="/customer-pool">
            <el-icon><User /></el-icon>
            <span>客户公海池</span>
          </el-menu-item>
          <el-menu-item v-if="can('customer:view')" index="/pool-transfers">
            <el-icon><Switch /></el-icon>
            <span>可划转名单</span>
          </el-menu-item>
          <el-menu-item v-if="can('service:view')" index="/services">
            <el-icon><Service /></el-icon>
            <span>服务管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('opportunity:view')" index="/opportunities">
            <el-icon><TrendCharts /></el-icon>
            <span>销售机会</span>
          </el-menu-item>
          <el-menu-item v-if="can('opportunity:view')" index="/contracts">
            <el-icon><Tickets /></el-icon>
            <span>合同订单</span>
          </el-menu-item>
          <el-menu-item v-if="can('payment:view')" index="/payments">
            <el-icon><Money /></el-icon>
            <span>收款管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('finance:view')" index="/finance">
            <el-icon><Wallet /></el-icon>
            <span>财务管理</span>
          </el-menu-item>
          <el-menu-item v-if="can('approval:view')" index="/approvals">
            <el-icon><Stamp /></el-icon>
            <span>审批中心</span>
          </el-menu-item>
          <el-menu-item v-if="can('referral:view')" index="/referrals">
            <el-icon><Share /></el-icon>
            <span>介绍人与提成</span>
          </el-menu-item>
          <el-menu-item v-if="can('import:view')" index="/imports">
            <el-icon><Upload /></el-icon>
            <span>导入中心</span>
          </el-menu-item>
          <el-menu-item v-if="can('notification:view')" index="/notifications">
            <el-icon><Bell /></el-icon>
            <span>通知与待办</span>
          </el-menu-item>
          <el-menu-item v-if="can('report:view')" index="/reports">
            <el-icon><DataLine /></el-icon>
            <span>报表统计</span>
          </el-menu-item>
          <el-menu-item v-if="can('report:view')" index="/sales/performance">
            <el-icon><TrendCharts /></el-icon>
            <span>业绩统计</span>
          </el-menu-item>
          <el-menu-item v-if="showSystem" index="/system">
            <el-icon><Setting /></el-icon>
            <span>系统设置</span>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>

    <!-- 主内容区 -->
    <el-container class="main-container">
      <el-header class="header" :class="{ 'embed-header': isEmbed }" :height="isEmbed ? '38px' : '56px'">
        <div class="header-left">
          <el-button v-if="isEmbed && route.path !== '/dashboard'" size="small" link @click="router.back()">返回</el-button>
          <el-button v-if="!isEmbed" class="menu-toggle" circle :icon="Menu" @click="sidebarShow = !sidebarShow" />
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/dashboard' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-if="currentRouteName && route.path !== '/dashboard'">{{ currentRouteName }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div v-if="!isEmbed" class="header-right">
          <div class="header-actions">
            <el-tooltip content="通知与待办" placement="bottom">
              <el-badge :value="unreadCount" :hidden="!unreadCount" class="action-item">
                <el-button circle class="header-action-btn" aria-label="通知与待办" @click="$router.push('/notifications')">
                  <el-icon><Bell /></el-icon>
                </el-button>
              </el-badge>
            </el-tooltip>
            <el-tooltip content="搜索客户" placement="bottom">
              <el-button circle class="header-action-btn" aria-label="搜索客户" @click="router.push('/customers')">
                <el-icon><Search /></el-icon>
              </el-button>
            </el-tooltip>
            <el-tooltip v-if="showSystem && !isReferrer" content="系统设置" placement="bottom">
              <el-button circle class="header-action-btn" aria-label="系统设置" @click="router.push('/system')">
                <el-icon><Setting /></el-icon>
              </el-button>
            </el-tooltip>
          </div>
          <el-divider direction="vertical" />
          <el-dropdown @command="handleCommand">
            <div class="user-dropdown">
              <el-avatar :size="30" :icon="UserFilled" />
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
        <!-- 内嵌工作台精简模式：仅为有系统权限的管理员保留设置入口 -->
        <div v-else-if="showSystem && !isReferrer" class="header-right embed-header-right">
          <el-tooltip content="系统设置" placement="bottom">
            <el-button circle class="header-action-btn embed-gear-btn" aria-label="系统设置" @click="router.push('/system')">
              <el-icon><Setting /></el-icon>
            </el-button>
          </el-tooltip>
        </div>
      </el-header>

      <el-main class="main" :class="{ 'embed-main': isEmbed }">
        <router-view />
      </el-main>
    </el-container>
  </el-container>

  <!-- 个人中心 -->
  <el-dialog v-model="profileVisible" title="个人中心" width="460px">
    <el-descriptions :column="1" border>
      <el-descriptions-item label="用户名">{{ userStore.userInfo?.username }}</el-descriptions-item>
      <el-descriptions-item label="姓名">{{ userStore.userInfo?.real_name || '-' }}</el-descriptions-item>
      <el-descriptions-item label="邮箱">{{ userStore.userInfo?.email || '-' }}</el-descriptions-item>
      <el-descriptions-item label="手机">{{ userStore.userInfo?.phone || '-' }}</el-descriptions-item>
      <el-descriptions-item label="角色">{{ roleText }}</el-descriptions-item>
      <el-descriptions-item label="账号类型">{{ isReferrer ? '介绍人' : '员工' }}</el-descriptions-item>
    </el-descriptions>
    <template #footer>
      <el-button @click="profileVisible = false">关闭</el-button>
    </template>
  </el-dialog>

  <!-- 修改密码 -->
  <el-dialog v-model="pwdVisible" title="修改密码" width="420px">
    <el-form label-width="80px">
      <el-form-item label="旧密码">
        <el-input v-model="pwdForm.old_password" type="password" show-password placeholder="请输入旧密码" />
      </el-form-item>
      <el-form-item label="新密码">
        <el-input v-model="pwdForm.new_password" type="password" show-password placeholder="至少 8 位，含字母和数字" />
      </el-form-item>
      <el-form-item label="确认密码">
        <el-input v-model="pwdForm.confirm" type="password" show-password placeholder="再次输入新密码" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="pwdVisible = false">取消</el-button>
      <el-button type="primary" :loading="pwdLoading" @click="submitPassword">确定</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Menu, UserFilled, Tickets, Calendar } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { notifyApi } from '@/api/crud'
import { changePassword } from '@/api/auth'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const sidebarShow = ref(false)
const unreadCount = ref(0)
const isReferrer = computed(() => userStore.userInfo?.user_type === 'referrer')
const isEmbed = computed(() => route.query.embed === '1' || sessionStorage.getItem('crm_embed_mode') === '1')
const can = (code) => userStore.can(code)
const roleText = computed(() => {
  const names = (userStore.userInfo?.roles || []).map(r => r.name).filter(Boolean)
  if (names.length) return names.join(' / ')
  if (userStore.userInfo?.is_superuser) return '超级管理员'
  return isReferrer.value ? '介绍人' : '普通用户'
})
const showSystem = computed(() => can('system_user:view') || can('system_role:view') || can('system_log:view') ||
  can('system_backup:view') || can('system_field:view') || can('basedata:view'))

// 详情页或聚合页子路由高亮对应的顶级菜单
const activeMenu = computed(() => {
  const p = route.path
  if (p.startsWith('/customers/')) return '/customers'
  if (p.startsWith('/cases/')) return '/cases'
  if (p.startsWith('/services/')) return '/services'
  if (p === '/basedata' || p.startsWith('/system')) return '/system'
  return p
})

const profileVisible = ref(false)
const pwdVisible = ref(false)
const pwdLoading = ref(false)
const pwdForm = ref({ old_password: '', new_password: '', confirm: '' })

onMounted(async () => {
  if (!userStore.userInfo) {
    try { await userStore.fetchUserInfo() } catch (e) { /* 已由拦截器处理 */ }
  }
  if (!isReferrer.value && userStore.can('notification:view')) {
    try { const r = await notifyApi.unreadCount(); unreadCount.value = r.count || 0 } catch (e) { /* 忽略角标失败 */ }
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
      profileVisible.value = true
      break
    case 'password':
      pwdForm.value = { old_password: '', new_password: '', confirm: '' }
      pwdVisible.value = true
      break
  }
}

const submitPassword = async () => {
  const f = pwdForm.value
  if (!f.old_password) return ElMessage.warning('请输入旧密码')
  if (!f.new_password || f.new_password.length < 8) return ElMessage.warning('新密码至少 8 位')
  if (!/[A-Za-z]/.test(f.new_password) || !/\d/.test(f.new_password)) return ElMessage.warning('新密码必须同时包含字母和数字')
  if (f.new_password !== f.confirm) return ElMessage.warning('两次输入的新密码不一致')
  pwdLoading.value = true
  try {
    await changePassword({ old_password: f.old_password, new_password: f.new_password })
    ElMessage.success('密码修改成功，请重新登录')
    pwdVisible.value = false
    userStore.logout()
    router.push('/login')
  } catch (e) {
    ElMessage.error(e?.message || '修改失败')
  } finally {
    pwdLoading.value = false
  }
}
</script>

<style scoped>
.layout-container {
  height: 100vh;
  overflow: hidden;
}

/* 墨绿渐变侧边栏：与工作台顶部导航同一色系 */
.sidebar {
  background: var(--sidebar-bg);
  border-right: none;
  box-shadow: none;
  display: flex;
  flex-direction: column;
  z-index: 10;
}

.sidebar-header {
  height: 56px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  padding: 0 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.12);
}

.logo-wrapper {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}

.logo-icon {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  background: rgba(255, 255, 255, 0.16);
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
}

.logo-text h1 {
  margin: 0;
  font-size: 16.5px;
  font-weight: 600;
  color: #ffffff;
}

/* 菜单平铺：40px 行高，项内收圆角，超出才滚动 */
.sidebar-menu {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 8px 0;
  border-right: none;
}

.sidebar-menu :deep(.el-menu-item) {
  height: 40px;
  line-height: 40px;
  margin: 2px 8px;
  padding: 0 12px !important;
  border-radius: 6px;
  font-size: 13.5px;
  color: #b9d0c4;
}

.sidebar-menu :deep(.el-menu-item .el-icon) {
  font-size: 16px;
  margin-right: 10px;
  color: #b9d0c4;
}

.sidebar-menu :deep(.el-menu-item:hover) {
  background-color: rgba(255, 255, 255, 0.1) !important;
  color: #ffffff;
}

.sidebar-menu :deep(.el-menu-item:hover .el-icon) {
  color: #ffffff;
}

.sidebar-menu :deep(.el-menu-item.is-active) {
  background-color: rgba(255, 255, 255, 0.16) !important;
  color: #ffffff !important;
  font-weight: 600;
  box-shadow: inset 3px 0 0 #8fd3b4;
}

.sidebar-menu :deep(.el-menu-item.is-active .el-icon) {
  color: #ffffff;
}

/* 主容器 */
.main-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.header {
  height: 56px;
  background: var(--header-bg);
  border-bottom: 1px solid var(--border-color);
  box-shadow: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  z-index: 5;
}

.header-left {
  display: flex;
  align-items: center;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.action-item {
  display: inline-flex;
  cursor: pointer;
}

.header-action-btn {
  width: 32px;
  height: 32px;
  margin: 0 !important;
  color: var(--text-secondary);
  background: #ffffff;
}

.header-action-btn:hover {
  color: var(--primary-color);
  border-color: var(--primary-color);
  background: var(--primary-color-light);
}

.user-dropdown {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: var(--radius-sm);
}

.user-dropdown:hover {
  background: var(--hover-bg);
}

.user-name {
  font-size: 13.5px;
  color: var(--text-primary);
  font-weight: 500;
}

.arrow-icon {
  font-size: 12px;
  color: var(--text-muted);
}

.main {
  flex: 1;
  background: var(--bg-color);
  padding: 16px 20px;
  overflow-y: auto;
  overflow-x: hidden;
}

/* 内嵌工作台：顶栏融入页面底色，避免与工作台导航形成双层标题栏 */
.embed-header {
  padding: 0 16px !important;
  background: var(--bg-color);
  border-bottom: none;
}

.embed-header-right {
  display: flex;
  align-items: center;
}

.embed-header-right .header-action-btn {
  width: 28px;
  height: 28px;
  min-height: 28px;
}

/* 独立类名 + important 确保覆盖 .header-action-btn 的 32px 固定尺寸 */
.embed-gear-btn {
  width: 28px !important;
  height: 28px !important;
  min-height: 28px !important;
}

.embed-header .header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.embed-main {
  padding: 2px 16px 16px !important;
}

@media (max-width: 1200px) {
  .sidebar {
    width: 190px !important;
  }

  .logo-text h1 {
    font-size: 15px;
  }

  .main {
    padding: 14px 16px;
  }
}

.menu-toggle {
  display: none;
}

@media (max-width: 768px) {
  .sidebar {
    position: fixed;
    left: -200px;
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

  .header-actions {
    display: none;
  }

  .user-dropdown .user-name {
    display: none;
  }
}
</style>
