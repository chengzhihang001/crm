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
        path: 'services',
        name: 'ServiceList',
        component: () => import('@/views/services/ServiceList.vue'),
        meta: { title: '服务管理', icon: 'Service' }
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
        component: () => import('@/views/payments/PaymentList.vue'),
        meta: { title: '收款管理', icon: 'Money' }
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
