<template>
  <div class="dashboard">
    <!-- 页头信息 -->
    <el-card class="welcome-banner" shadow="never">
      <div class="banner-content">
        <div class="banner-text">
          <h2 class="welcome-title">欢迎回来，{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}</h2>
          <p class="welcome-date">{{ todayText }}</p>
        </div>
      </div>
    </el-card>

    <!-- 统计卡片：5 张统一结构、同高 -->
    <div class="statistics-grid">
      <el-card v-for="card in statCards" :key="card.key" class="stat-card" shadow="never">
        <div class="stat-card-inner">
          <div class="stat-card-header">
            <span class="stat-card-title" :title="card.titleTip || undefined">
              {{ card.title }}<span v-if="card.titleNote" class="stat-card-title-note">{{ card.titleNote }}</span>
            </span>
            <span class="stat-card-icon">
              <el-icon><component :is="card.icon" /></el-icon>
            </span>
          </div>
          <div class="stat-card-value">{{ card.value }}</div>
          <!-- 回款卡：主数值与台账回款各自带口径标签，避免误读为同一口径 -->
          <div v-if="card.ledger" class="stat-card-ledger">
            <span class="ledger-label">台账登记回款（案件表手填）</span>
            <span class="ledger-amount">
              {{ card.ledger.amount }}<span class="ledger-note">未生成收款单</span>
            </span>
            <span v-if="card.ledger.hint" class="ledger-hint">{{ card.ledger.hint }}</span>
          </div>
          <div v-else class="stat-card-sub">
            <span>{{ card.subLeft }}</span>
            <span class="sub-divider"></span>
            <span>{{ card.subRight }}</span>
          </div>
        </div>
      </el-card>
    </div>

    <!-- 图表区域 -->
    <el-row :gutter="16" class="chart-row">
      <el-col :span="16">
        <el-card class="chart-card" shadow="never">
          <template #header>
            <span class="header-title">客户新增趋势（近 7 天）</span>
          </template>
          <div ref="trendChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card class="chart-card" shadow="never">
          <template #header>
            <span class="header-title">客户等级分布</span>
          </template>
          <div ref="levelChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="chart-row">
      <el-col :span="12">
        <el-card class="chart-card" shadow="never">
          <template #header>
            <span class="header-title">客户状态分布</span>
          </template>
          <div ref="statusChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card class="chart-card" shadow="never">
          <template #header>
            <span class="header-title">服务单处理概况</span>
          </template>
          <div ref="serviceChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import * as echarts from 'echarts'
import { User, Service, TrendCharts, Money, Wallet } from '@element-plus/icons-vue'
import { getDashboardData } from '@/api/dashboard'
import { getPaymentList } from '@/api/payment'
import { useUserStore } from '@/stores/user'
import { getCustomerStatusLabel } from '@/constants/customer'

const userStore = useUserStore()

const statistics = ref({
  total_customers: 0,
  new_customers_today: 0,
  new_customers_month: 0,
  total_services: 0,
  processing_services: 0,
  completed_services_month: 0,
  total_opportunities: 0,
  opportunities_amount: 0,
  closed_amount_month: 0,
  case_ledger_received: 0
})

// 收款统计（仅有收款查看权限时加载，数据来自收款列表接口汇总字段）
const paymentStats = ref(null)

const todayText = computed(() => {
  return new Date().toLocaleDateString('zh-CN', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long'
  })
})

/**
 * 金额格式化：千分位，空值显示 —
 *
 * @param {number|string|null|undefined} value 原始金额
 * @param {number} [minDigits] 最少小数位，回款口径强制两位小数
 * @returns {string} 形如 ¥4,857,500.00 的展示文本
 */
const formatMoney = (value, minDigits = 0) => {
  if (value === null || value === undefined || value === '') return '—'
  const n = Number(value)
  if (!Number.isFinite(n)) return '—'
  return '¥' + n.toLocaleString('zh-CN', { minimumFractionDigits: minDigits, maximumFractionDigits: 2 })
}

const monthNewShare = computed(() => {
  const total = Number(statistics.value.total_customers || 0)
  if (!total) return '0.0'
  return (Number(statistics.value.new_customers_month || 0) / total * 100).toFixed(1)
})

const monthDailyAvg = computed(() => {
  const day = new Date().getDate() || 1
  return (Number(statistics.value.new_customers_month || 0) / day).toFixed(1)
})

// 5 张统计卡统一由同一模板渲染，保证同结构、同高、同字体层级
const statCards = computed(() => {
  const s = statistics.value
  const base = [
    {
      key: 'customers',
      title: '客户总数',
      icon: User,
      value: s.total_customers,
      subLeft: `本月新增 ${s.new_customers_month}`,
      subRight: `今日新增 ${s.new_customers_today}`
    },
    {
      key: 'processing',
      title: '进行中服务',
      icon: Service,
      value: s.processing_services,
      subLeft: `累计服务 ${s.total_services}`,
      subRight: `本月完结 ${s.completed_services_month}`
    },
    {
      key: 'newMonth',
      title: '本月新增客户',
      icon: TrendCharts,
      value: s.new_customers_month,
      subLeft: `占比 ${monthNewShare.value}%`,
      subRight: `日均 ${monthDailyAvg.value} 户`
    },
    {
      key: 'opportunity',
      title: '机会总金额',
      icon: Money,
      value: formatMoney(s.opportunities_amount),
      subLeft: `商机数 ${s.total_opportunities}`,
      subRight: `本月成交 ${formatMoney(s.closed_amount_month)}`
    }
  ]
  // 第 5 张卡：主数值为「财务实收（收款单已确认）」，
  // 副行口径为「台账登记回款（案件表手填，未生成收款单）」，二者不累计、不互相替代
  const confirmedAmount = Number(paymentStats.value?.confirmed_amount ?? 0)
  const ledgerReceived = Number(s.case_ledger_received ?? 0)
  base.push({
    key: 'payment',
    title: '财务实收',
    titleNote: '（收款单已确认）',
    icon: Wallet,
    titleTip: '主数值为财务已确认的收款单金额；台账登记回款为案件表手填回款，尚未生成收款单；待确认金额见收款列表',
    value: formatMoney(confirmedAmount, 2),
    ledger: {
      amount: formatMoney(ledgerReceived, 2),
      // 仅在「财务实收为 0 且台账回款大于 0」时提示，属中性说明而非告警
      hint: confirmedAmount === 0 && ledgerReceived > 0
        ? '当前暂无已确认收款单，回款以台账登记为准'
        : ''
    }
  })
  return base
})

const trendChart = ref(null)
const levelChart = ref(null)
const statusChart = ref(null)
const serviceChart = ref(null)
let trendChartInstance = null
let levelChartInstance = null
let statusChartInstance = null
let serviceChartInstance = null

const AXIS_COLOR = '#606266'
const SPLIT_LINE = { lineStyle: { color: '#ebeef5' } }

const initTrendChart = (data) => {
  if (!trendChart.value) return
  trendChartInstance = echarts.init(trendChart.value)
  const list = Array.isArray(data) ? data : []
  trendChartInstance.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 16, right: 24, bottom: 12, top: 24, containLabel: true },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: list.map(item => item.date),
      axisLine: { lineStyle: { color: '#dcdfe6' } },
      axisLabel: { color: AXIS_COLOR, formatter: (v) => String(v).slice(5) }
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitLine: SPLIT_LINE,
      axisLabel: { color: AXIS_COLOR }
    },
    series: [{
      name: '新增客户',
      data: list.map(item => item.count),
      type: 'line',
      smooth: true,
      symbol: 'circle',
      symbolSize: 6,
      itemStyle: { color: '#1f7a58' },
      lineStyle: { width: 2, color: '#1f7a58' },
      areaStyle: { color: 'rgba(31, 122, 88, 0.08)' }
    }]
  })
}

const initLevelChart = (data) => {
  if (!levelChart.value) return
  levelChartInstance = echarts.init(levelChart.value)
  const list = (Array.isArray(data) ? data : []).map(item => ({
    name: item.level ? `${item.level}级` : '未分级',
    value: item.count
  }))
  levelChartInstance.setOption({
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, left: 'center', textStyle: { color: AXIS_COLOR } },
    series: [{
      type: 'pie',
      radius: ['42%', '66%'],
      center: ['50%', '44%'],
      itemStyle: { borderColor: '#fff', borderWidth: 2 },
      label: { show: false },
      emphasis: { label: { show: true, fontSize: 14, fontWeight: 600, color: '#303133' } },
      data: list.map((item, index) => ({
        ...item,
        itemStyle: { color: ['#1f7a58', '#62a28a', '#d9a441', '#8fbdae', '#909399'][index % 5] }
      }))
    }]
  })
}

const initStatusChart = (data) => {
  if (!statusChart.value) return
  statusChartInstance = echarts.init(statusChart.value)
  // 合并同一中文名称（如历史 potential 与标准 lead 均归为线索）
  const merged = {}
  ;(Array.isArray(data) ? data : []).forEach(item => {
    const label = getCustomerStatusLabel(item.status)
    merged[label] = (merged[label] || 0) + Number(item.count || 0)
  })
  const names = Object.keys(merged)
  statusChartInstance.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 16, right: 24, bottom: 12, top: 24, containLabel: true },
    xAxis: {
      type: 'category',
      data: names,
      axisLine: { lineStyle: { color: '#dcdfe6' } },
      axisLabel: { color: AXIS_COLOR }
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitLine: SPLIT_LINE,
      axisLabel: { color: AXIS_COLOR }
    },
    series: [{
      name: '客户数',
      type: 'bar',
      barMaxWidth: 40,
      itemStyle: { color: '#1f7a58', borderRadius: [2, 2, 0, 0] },
      data: names.map(k => merged[k])
    }]
  })
}

const initServiceChart = () => {
  if (!serviceChart.value) return
  serviceChartInstance = echarts.init(serviceChart.value)
  const s = statistics.value
  serviceChartInstance.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 16, right: 24, bottom: 12, top: 24, containLabel: true },
    xAxis: {
      type: 'category',
      data: ['累计服务单', '进行中服务', '本月完结服务'],
      axisLine: { lineStyle: { color: '#dcdfe6' } },
      axisLabel: { color: AXIS_COLOR }
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitLine: SPLIT_LINE,
      axisLabel: { color: AXIS_COLOR }
    },
    series: [{
      name: '服务单数',
      type: 'bar',
      barMaxWidth: 56,
      itemStyle: { color: '#3f8f70', borderRadius: [2, 2, 0, 0] },
      data: [s.total_services, s.processing_services, s.completed_services_month]
    }]
  })
}

const loadData = async () => {
  const tasks = [getDashboardData()]
  if (userStore.can('payment:view')) {
    tasks.push(getPaymentList({ page: 1, page_size: 1 }).catch(() => null))
  }
  try {
    const [res, payRes] = await Promise.all(tasks)
    if (res) {
      statistics.value = { ...statistics.value, ...(res.statistics || {}) }
      initTrendChart(res.trends?.customer_trend || [])
      initLevelChart(res.distribution?.customer_level || [])
      initStatusChart(res.distribution?.customer_status || [])
    }
    if (payRes?.statistics) {
      paymentStats.value = payRes.statistics
    }
  } catch (error) {
    console.warn('加载首页统计数据失败:', error)
    initTrendChart([])
    initLevelChart([])
    initStatusChart([])
  } finally {
    initServiceChart()
  }
}

const handleResize = () => {
  trendChartInstance?.resize()
  levelChartInstance?.resize()
  statusChartInstance?.resize()
  serviceChartInstance?.resize()
}

onMounted(() => {
  loadData()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  trendChartInstance?.dispose()
  levelChartInstance?.dispose()
  statusChartInstance?.dispose()
  serviceChartInstance?.dispose()
})
</script>

<style scoped>
.dashboard {
  padding: 0;
}

.welcome-banner {
  margin-bottom: 16px;
  background: #ffffff;
  border: 1px solid #e4e7ed;
  border-radius: 4px;
  box-shadow: none;
}

.welcome-banner :deep(.el-card__body) {
  padding: 16px 20px;
}

.banner-content {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.welcome-title {
  font-size: 18px;
  font-weight: 600;
  color: #303133;
  margin: 0 0 4px 0;
}

.welcome-date {
  font-size: 13px;
  color: #606266;
  margin: 0;
}

/* 5 张统计卡等宽同高网格 */
.statistics-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

/* 回款卡需容纳两行口径说明，5 张卡统一高度避免高度参差 */
.stat-card {
  height: 152px;
  border: 1px solid #e4e7ed;
  border-radius: 4px;
  box-shadow: none;
  background: #ffffff;
}

.stat-card :deep(.el-card__body) {
  height: 100%;
  padding: 14px 16px;
}

.stat-card-inner {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}

.stat-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.stat-card-title {
  font-size: 13px;
  font-weight: 400;
  color: #606266;
}

/* 标题补充口径说明（如「（收款单已确认）」），换行显示为次要文字 */
.stat-card-title-note {
  display: block;
  font-size: 11px;
  line-height: 1.1;
  color: #909399;
}

.stat-card-icon {
  width: 32px;
  height: 32px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  color: #1f7a58;
  background: #eaf4ef;
}

.stat-card-value {
  font-size: 26px;
  font-weight: 600;
  color: #303133;
  line-height: 1.2;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.stat-card-sub {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #606266;
  white-space: nowrap;
  overflow: hidden;
}

.sub-divider {
  width: 1px;
  height: 11px;
  background: #dcdfe6;
  flex-shrink: 0;
}

/* 回款卡口径区：标签在上、金额在下，两行小字说明，保持与统计卡同高 */
.stat-card-ledger {
  display: flex;
  flex-direction: column;
  gap: 1px;
  line-height: 1.2;
  overflow: hidden;
}

.ledger-label {
  font-size: 11px;
  color: #606266;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ledger-amount {
  font-size: 13px;
  font-weight: 500;
  color: #303133;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ledger-note {
  margin-left: 6px;
  font-size: 10px;
  font-weight: 400;
  color: #909399;
}

.ledger-hint {
  margin-top: 2px;
  font-size: 10px;
  line-height: 1.15;
  color: #909399;
  /* 提示文案换行时上下行长度均衡，避免末行只剩一个字 */
  text-wrap: balance;
}

.chart-row {
  margin-bottom: 16px;
}

.chart-card {
  border: 1px solid #e4e7ed;
  border-radius: 4px;
  box-shadow: none;
}

.header-title {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}

.chart-container {
  height: 300px;
}

@media (max-width: 1400px) {
  .stat-card-sub {
    font-size: 11px;
    gap: 5px;
  }

  .stat-card-value {
    font-size: 22px;
  }
}

@media (max-width: 1100px) {
  .statistics-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
