<template>
  <div class="report-dashboard">
    <!-- 统计卡片 -->
    <el-row :gutter="20" class="statistics-row">
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #1f7a58;">
            <el-icon><User /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ statistics.total_customers }}</div>
            <div class="stat-label">客户总数</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #15803d;">
            <el-icon><Service /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ statistics.processing_services }}</div>
            <div class="stat-label">进行中服务</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #b45309;">
            <el-icon><TrendCharts /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ formatMoney(statistics.closed_amount_month) }}</div>
            <div class="stat-label">本月成交</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #d6362b;">
            <el-icon><Money /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ formatMoney(statistics.opportunities_amount) }}</div>
            <div class="stat-label">机会金额</div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="20" class="chart-row">
      <el-col :span="12">
        <el-card>
          <template #header>
            <span>客户增长趋势</span>
          </template>
          <div ref="trendChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card>
          <template #header>
            <span>客户等级分布</span>
          </template>
          <div ref="levelChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 更多统计 -->
    <el-row :gutter="20" class="chart-row">
      <el-col :span="12">
        <el-card>
          <template #header>
            <span>客户状态分布</span>
          </template>
          <div ref="statusChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card>
          <template #header>
            <span>服务状态统计</span>
          </template>
          <div ref="serviceChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import * as echarts from 'echarts'
import { getDashboardData } from '@/api/report'
import { getCustomerStatusLabel } from '@/constants/customer'

const statistics = ref({
  total_customers: 0,
  processing_services: 0,
  closed_amount_month: 0,
  opportunities_amount: 0
})

const trendChart = ref(null)
const levelChart = ref(null)
const statusChart = ref(null)
const serviceChart = ref(null)

let trendChartInstance = null
let levelChartInstance = null
let statusChartInstance = null
let serviceChartInstance = null

const formatMoney = (value) => {
  if (!value) return '¥0'
  return '¥' + parseFloat(value).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })
}

const initTrendChart = (data) => {
  if (!trendChart.value) return
  trendChartInstance = echarts.init(trendChart.value)
  trendChartInstance.setOption({
    tooltip: { trigger: 'axis' },
    xAxis: { 
      type: 'category', 
      data: data.map(item => item.date)
    },
    yAxis: { type: 'value' },
    series: [{
      data: data.map(item => item.count),
      type: 'line',
      smooth: true,
      areaStyle: {
        color: {
          type: 'linear',
          x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [
            { offset: 0, color: 'rgba(64, 158, 255, 0.3)' },
            { offset: 1, color: 'rgba(64, 158, 255, 0.05)' }
          ]
        }
      },
      itemStyle: { color: '#1f7a58' }
    }]
  })
}

const initLevelChart = (data) => {
  if (!levelChart.value) return
  levelChartInstance = echarts.init(levelChart.value)
  levelChartInstance.setOption({
    tooltip: { trigger: 'item' },
    legend: { bottom: '5%' },
    series: [{
      type: 'pie',
      radius: ['40%', '70%'],
      avoidLabelOverlap: false,
      itemStyle: {
        borderRadius: 10,
        borderColor: '#fff',
        borderWidth: 2
      },
      label: { show: false },
      emphasis: {
        label: { show: true, fontSize: 20, fontWeight: 'bold' }
      },
      data: data.map(item => ({
        name: item.level + '级客户',
        value: item.count
      }))
    }]
  })
}

const initStatusChart = (data) => {
  if (!statusChart.value) return
  statusChartInstance = echarts.init(statusChart.value)
  statusChartInstance.setOption({
    tooltip: { trigger: 'item' },
    series: [{
      type: 'pie',
      radius: '60%',
      data: data.map(item => ({
        name: getStatusText(item.status),
        value: item.count
      }))
    }]
  })
}

const initServiceChart = (data) => {
  if (!serviceChart.value) return
  serviceChartInstance = echarts.init(serviceChart.value)
  serviceChartInstance.setOption({
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: data.map(item => item.name) },
    yAxis: { type: 'value' },
    series: [{
      data: data.map(item => item.count),
      type: 'bar',
      itemStyle: { color: '#15803d' }
    }]
  })
}

const getStatusText = (status) => getCustomerStatusLabel(status)

const loadData = async () => {
  try {
    const res = await getDashboardData()
    statistics.value = res.statistics
    
    initTrendChart(res.trends?.customer_trend || [])
    initLevelChart(res.distribution?.customer_level || [])
    initStatusChart(res.distribution?.customer_status || [])
    initServiceChart([
      { name: '待开始', count: 10 },
      { name: '进行中', count: statistics.value.processing_services },
      { name: '已完成', count: statistics.value.completed_services_month }
    ])
  } catch (error) {
    console.error(error)
  }
}

// 窗口缩放时自适应图表（命名函数以便组件卸载时移除监听，避免内存泄漏）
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
.report-dashboard {
  padding: 0;
}

.statistics-row {
  margin-bottom: 20px;
}

.stat-card {
  display: flex;
  align-items: center;
  padding: 20px;
}

.stat-icon {
  width: 60px;
  height: 60px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-right: 15px;
}

.stat-icon .el-icon {
  font-size: 30px;
  color: #fff;
}

.stat-info {
  flex: 1;
}

.stat-value {
  font-size: 24px;
  font-weight: bold;
  color: #1d2129;
  margin-bottom: 5px;
}

.stat-label {
  font-size: 14px;
  color: #6b7368;
}

.chart-row {
  margin-top: 20px;
}

.chart-container {
  height: 300px;
}
</style>
