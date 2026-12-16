import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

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
        meta: { title: '案件进度', icon: 'List' }
      },
      {
        path: 'cases/:id',
        name: 'CaseDetail',
        component: () => import('@/views/cases/CaseDetail.vue'),
        meta: { title: '案件详情', hidden: true }
      },
      {
        path: 'customers',
        name: 'CustomerList',
        component: () => import('@/views/customers/CustomerList.vue'),
        meta: { title: '客户管理', icon: 'UserFilled' }
      },
      {
        path: 'customers/:id',
        name: 'CustomerDetail',
        component: () => import('@/views/customers/CustomerDetail.vue'),
        meta: { title: '客户详情', hidden: true }
      },
      {
        path: 'customer-pool',
        name: 'CustomerPool',
        component: () => import('@/views/customers/CustomerPool.vue'),
        meta: { title: '客户公海池', icon: 'UserFilled' }
      },
      {
        path: 'pool-transfers',
        name: 'TransferList',
        component: () => import('@/views/customers/TransferList.vue'),
        meta: { title: '可划转名单', icon: 'Switch' }
      },
      {
        path: 'basedata',
        name: 'BaseData',
        component: () => import('@/views/basedata/BaseData.vue'),
        meta: { title: '基础数据', icon: 'Collection' }
      },
      {
        path: 'services',
        name: 'ServiceList',
        component: () => import('@/views/services/ServiceList.vue'),
        meta: { title: '服务管理', icon: 'Service' }
      },
      {
        path: 'services/:id',
        name: 'ServiceDetail',
        component: () => import('@/views/services/ServiceDetail.vue'),
        meta: { title: '服务单详情', hidden: true }
      },
      {
        path: 'opportunities',
        name: 'OpportunityList',
        component: () => import('@/views/opportunities/OpportunityList.vue'),
        meta: { title: '销售机会', icon: 'TrendCharts' }
      },
      {
        path: 'payments',
        name: 'PaymentList',
        component: () => import('@/views/payments/PaymentCenter.vue'),
        meta: { title: '收款管理', icon: 'Money' }
      },
      {
        path: 'finance',
        name: 'FinanceCenter',
        component: () => import('@/views/finance/FinanceCenter.vue'),
        meta: { title: '财务管理', icon: 'Wallet' }
      },
      {
        path: 'approvals',
        name: 'ApprovalCenter',
        component: () => import('@/views/approvals/ApprovalCenter.vue'),
        meta: { title: '审批中心', icon: 'Stamp' }
      },
      {
        path: 'referrals',
        name: 'ReferralCenter',
        component: () => import('@/views/referrals/ReferralCenter.vue'),
        meta: { title: '介绍人与提成', icon: 'Share' }
      },
      {
        path: 'imports',
        name: 'ImportCenter',
        component: () => import('@/views/imports/ImportCenter.vue'),
        meta: { title: '导入中心', icon: 'Upload' }
      },
      {
        path: 'notifications',
        name: 'NotificationCenter',
        component: () => import('@/views/notifications/NotificationCenter.vue'),
        meta: { title: '通知与待办', icon: 'Bell' }
      },
      {
        path: 'reports',
        name: 'ReportDashboard',
        component: () => import('@/views/reports/ReportDashboard.vue'),
        meta: { title: '报表统计', icon: 'DataLine' }
      },
      {
        path: 'sales/performance',
        name: 'PerformanceDashboard',
        component: () => import('@/views/sales/PerformanceDashboard.vue'),
        meta: { title: '业绩统计', icon: 'TrendCharts' }
      },
      {
        path: 'system/users',
        name: 'UserList',
        component: () => import('@/views/system/UserList.vue'),
        meta: { title: '用户管理', icon: 'User' }
      },
      {
        path: 'system/roles',
        name: 'RoleList',
        component: () => import('@/views/system/RoleList.vue'),
        meta: { title: '角色管理', icon: 'Key' }
      },
      {
        path: 'system/logs',
        name: 'OperationLog',
        component: () => import('@/views/system/OperationLog.vue'),
        meta: { title: '操作日志', icon: 'Document' }
      },
      {
        path: 'system/backups',
        name: 'BackupList',
        component: () => import('@/views/system/BackupList.vue'),
        meta: { title: '数据备份', icon: 'Download' }
      },
      {
        path: 'system/field-defs',
        name: 'FieldDefs',
        component: () => import('@/views/system/FieldDefs.vue'),
        meta: { title: '字段管理', icon: 'Grid' }
      }
    ]
  },
  {
    path: '/referral-portal',
    name: 'ReferralPortal',
    component: () => import('@/views/referrals/ReferralPortal.vue'),
    meta: { title: '介绍人门户' }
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

// 路由守卫
router.beforeEach((to, from, next) => {
  const userStore = useUserStore()
  
  if (to.meta.public) {
    next()
  } else if (!userStore.token) {
    next('/login')
  } else {
    next()
  }
})

export default router
