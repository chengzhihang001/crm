import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { isEmbedMode, setEmbedMode, parseEmbedHashToken, initEmbedModeFromUrl } from '@/utils/embed'

// 整页加载时按本次 URL 重新判定内嵌模式：
// 工作台 iframe 首次加载带 embed=1 或 hash 令牌 → 内嵌；
// 浏览器直接打开（无内嵌特征）→ 清除标记，修复「访问过内嵌页后同标签页一直精简模式」的残留问题。
initEmbedModeFromUrl()

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true }
  },
  {
    path: '/',
    component: () => import('@/views/Layout.vue'),
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/Dashboard.vue'),
        meta: { title: '首页', icon: 'HomeFilled' }
      },
      {
        path: 'cases',
        name: 'CaseList',
        component: () => import('@/views/cases/CaseList.vue'),
        meta: { title: '案件进度', perm: 'case:view', icon: 'List' }
      },
      {
        path: 'cases/:id',
        name: 'CaseDetail',
        component: () => import('@/views/cases/CaseDetail.vue'),
        meta: { title: '案件详情', perm: 'case:view', hidden: true }
      },
      {
        path: 'ledger',
        name: 'LedgerList',
        component: () => import('@/views/ledger/LedgerList.vue'),
        meta: { title: '办案台账', perm: 'case:view', icon: 'Tickets' }
      },
      {
        path: 'customers',
        name: 'CustomerList',
        component: () => import('@/views/customers/CustomerList.vue'),
        meta: { title: '客户管理', perm: 'customer:view', icon: 'UserFilled' }
      },
      {
        path: 'customers/:id',
        name: 'CustomerDetail',
        component: () => import('@/views/customers/CustomerDetail.vue'),
        meta: { title: '客户详情', perm: 'customer:view', hidden: true }
      },
      {
        path: 'customer-pool',
        name: 'CustomerPool',
        component: () => import('@/views/customers/CustomerPool.vue'),
        meta: { title: '客户公海池', perm: 'customer:view', icon: 'UserFilled' }
      },
      {
        path: 'follow-tasks',
        name: 'FollowTasks',
        component: () => import('@/views/follows/FollowTaskCalendar.vue'),
        meta: { title: '跟进任务', perm: 'customer:view', icon: 'Calendar' }
      },
      {
        path: 'pool-transfers',
        name: 'TransferList',
        component: () => import('@/views/customers/TransferList.vue'),
        meta: { title: '可划转名单', perm: 'customer:view', icon: 'Switch' }
      },
      {
        path: 'basedata',
        name: 'BaseData',
        component: () => import('@/views/basedata/BaseData.vue'),
        meta: { title: '基础数据', perm: 'basedata:view', icon: 'Collection' }
      },
      {
        path: 'services',
        name: 'ServiceList',
        component: () => import('@/views/services/ServiceList.vue'),
        meta: { title: '服务管理', perm: 'service:view', icon: 'Service' }
      },
      {
        path: 'services/:id',
        name: 'ServiceDetail',
        component: () => import('@/views/services/ServiceDetail.vue'),
        meta: { title: '服务单详情', perm: 'service:view', hidden: true }
      },
      {
        path: 'opportunities',
        name: 'OpportunityList',
        component: () => import('@/views/opportunities/OpportunityList.vue'),
        meta: { title: '销售机会', perm: 'opportunity:view', icon: 'TrendCharts' }
      },
      {
        path: 'contracts',
        name: 'ContractList',
        component: () => import('@/views/contracts/ContractList.vue'),
        meta: { title: '合同订单', perm: 'opportunity:view', icon: 'Tickets' }
      },
      {
        path: 'payments',
        name: 'PaymentList',
        component: () => import('@/views/payments/PaymentCenter.vue'),
        meta: { title: '收款管理', perm: 'payment:view', icon: 'Money' }
      },
      {
        path: 'finance',
        name: 'FinanceCenter',
        component: () => import('@/views/finance/FinanceCenter.vue'),
        meta: { title: '财务管理', perm: 'finance:view', icon: 'Wallet' }
      },
      {
        path: 'approvals',
        name: 'ApprovalCenter',
        component: () => import('@/views/approvals/ApprovalCenter.vue'),
        meta: { title: '审批中心', perm: 'approval:view', icon: 'Stamp' }
      },
      {
        path: 'referrals',
        name: 'ReferralCenter',
        component: () => import('@/views/referrals/ReferralCenter.vue'),
        meta: { title: '介绍人与提成', perm: 'referral:view', icon: 'Share' }
      },
      {
        path: 'imports',
        name: 'ImportCenter',
        component: () => import('@/views/imports/ImportCenter.vue'),
        meta: { title: '导入中心', perm: 'import:view', icon: 'Upload' }
      },
      {
        path: 'notifications',
        name: 'NotificationCenter',
        component: () => import('@/views/notifications/NotificationCenter.vue'),
        meta: { title: '通知与待办', perm: 'notification:view', icon: 'Bell' }
      },
      {
        path: 'reports',
        name: 'ReportDashboard',
        component: () => import('@/views/reports/ReportDashboard.vue'),
        meta: { title: '报表统计', perm: 'report:view', icon: 'DataLine' }
      },
      {
        path: 'sales/performance',
        name: 'PerformanceDashboard',
        component: () => import('@/views/sales/PerformanceDashboard.vue'),
        meta: { title: '业绩统计', perm: 'report:view', icon: 'TrendCharts' }
      },
      {
        path: 'system',
        name: 'SystemHub',
        component: () => import('@/views/system/SystemHub.vue'),
        meta: { title: '系统设置', icon: 'Setting' }
      },
      {
        path: 'system/users',
        name: 'UserList',
        component: () => import('@/views/system/UserList.vue'),
        meta: { title: '用户管理', perm: 'system_user:view', icon: 'User' }
      },
      {
        path: 'system/roles',
        name: 'RoleList',
        component: () => import('@/views/system/RoleList.vue'),
        meta: { title: '角色管理', perm: 'system_role:view', icon: 'Key' }
      },
      {
        path: 'system/logs',
        name: 'OperationLog',
        component: () => import('@/views/system/OperationLog.vue'),
        meta: { title: '操作日志', perm: 'system_log:view', icon: 'Document' }
      },
      {
        path: 'system/backups',
        name: 'BackupList',
        component: () => import('@/views/system/BackupList.vue'),
        meta: { title: '数据备份', perm: 'system_backup:view', icon: 'Download' }
      },
      {
        path: 'system/field-defs',
        name: 'FieldDefs',
        component: () => import('@/views/system/FieldDefs.vue'),
        meta: { title: '字段管理', perm: 'system_field:view', icon: 'Grid' }
      }
    ]
  },
  {
    path: '/referral-portal',
    name: 'ReferralPortal',
    component: () => import('@/views/referrals/ReferralPortal.vue'),
    meta: { title: '介绍人门户', perm: 'referral:view' }
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('@/views/NotFound.vue')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

// 路由守卫：登录校验 + 权限校验 + 介绍人账号分流 + 工作台内嵌免登
router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()

  if (to.query.embed === '1') setEmbedMode(true)
  const embed = isEmbedMode()

  // 工作台内嵌免登：仅从当前路由 to.hash 读取令牌（不回退 window.location.hash，避免守卫重入死循环）
  const embedTokens = parseEmbedHashToken(to.hash)
  if (embedTokens) {
    userStore.setToken(embedTokens.token, embedTokens.refreshToken)
    userStore.userInfo = null
    // 立即用原生 replaceState 抹掉浏览器地址栏 hash，确保下一次守卫执行前旧令牌已清除
    const cleanUrl = window.location.pathname + window.location.search
    window.history.replaceState(window.history.state, '', cleanUrl)
    return next({ path: to.path, query: { ...to.query, embed: '1' }, hash: '', replace: true })
  }

  if (to.meta.public) {
    if (embed && to.path === '/login' && userStore.token) {
      return next({ path: '/dashboard', query: { embed: '1' } })
    }
    return next()
  }
  if (!userStore.token) {
    if (embed) return next({ path: '/login', query: { embed: '1' } })
    return next('/login')
  }
  // 刷新后先拉取当前用户（含角色与权限点）
  if (!userStore.userInfo) {
    try {
      await userStore.fetchUserInfo()
    } catch (e) {
      userStore.clearToken()
      if (embed) return next({ path: '/login', query: { embed: '1' } })
      return next('/login')
    }
  }
  const info = userStore.userInfo || {}

  // 介绍人账号只能进入介绍人门户
  if (info.user_type === 'referrer') {
    if (to.path === '/referral-portal') return next()
    return next('/referral-portal')
  }

  // 内嵌模式下内部跳转自动携带 embed=1，保持隐藏 CRM 侧边栏的精简界面
  if (embed && to.query.embed !== '1') {
    return next({ path: to.path, query: { ...to.query, embed: '1' }, replace: true })
  }

  const need = to.meta?.perm
  if (need && !userStore.can(need)) {
    if (to.path !== '/dashboard') {
      ElMessage.warning('无权限访问该页面')
      return next({ path: '/dashboard', query: embed ? { embed: '1' } : {} })
    }
    return next()
  }
  next()
})

// 内嵌模式下向工作台父页面同步当前路由，供工具条“刷新/重登”后还原到同一页面
router.afterEach((to) => {
  if (isEmbedMode() && window.parent !== window) {
    window.parent.postMessage({ type: 'crm-embed-route', path: to.fullPath }, '*')
  }
})

// 接收工作台行联动跳转指令：仅响应本机工作台来源，跳转后回执供工作台确认
window.addEventListener('message', (event) => {
  const origin = event.origin || ''
  if (!origin.startsWith('http://127.0.0.1:') && !origin.startsWith('http://localhost:')) return
  const data = event.data || {}
  if (data.type !== 'crm-embed-navigate' || typeof data.path !== 'string') return
  const target = data.path.startsWith('/') && !data.path.startsWith('//') ? data.path : '/dashboard'
  router.push(target).then(() => {
    window.parent.postMessage({ type: 'crm-embed-nav-ack', path: target }, '*')
  }).catch(() => {})
})

export default router
