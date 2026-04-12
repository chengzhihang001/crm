<template>
  <div class="dashboard">
    <!-- 欢迎横幅 -->
    <div class="welcome-banner">
      <div class="banner-content">
        <div class="banner-text">
          <h1 class="welcome-title">欢迎回来，{{ userStore.userInfo?.real_name || userStore.userInfo?.username }}</h1>
          <p class="welcome-subtitle">今天是个好日子，祝您工作愉快！</p>
        </div>
        <div class="banner-stats">
          <div class="mini-stat">
            <div class="mini-stat-value">{{ statistics.total_customers }}</div>
            <div class="mini-stat-label">总客户数</div>
          </div>
          <div class="mini-stat-divider"></div>
          <div class="mini-stat">
            <div class="mini-stat-value">{{ statistics.processing_services }}</div>
            <div class="mini-stat-label">进行中服务</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 统计卡片 -->
    <el-row :gutter="20" class="statistics-row">
      <el-col :span="6">
        <el-card class="stat-card stat-card-blue">
          <div class="stat-card-header">
            <div class="stat-card-title">客户总数</div>
            <div class="stat-card-icon">
              <el-icon><User /></el-icon>
            </div>
          </div>
          <div class="stat-card-body">
            <div class="stat-card-value">{{ statistics.total_customers }}</div>
            <div class="stat-card-trend">
              <span class="trend-up">
                <el-icon><Top /></el-icon>
                12.5%
              </span>
              <span class="trend-label">较上月</span>
            </div>
          </div>
          <div class="stat-card-footer">
            <div class="stat-card-progress">
              <el-progress :percentage="78" :show-text="false" :stroke-width="4" color="#667eea" />
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card stat-card-green">
          <div class="stat-card-header">
            <div class="stat-card-title">进行中服务</div>
            <div class="stat-card-icon">
              <el-icon><Service /></el-icon>
            </div>
          </div>
          <div class="stat-card-body">
            <div class="stat-card-value">{{ statistics.processing_services }}</div>
            <div class="stat-card-trend">
              <span class="trend-up">
                <el-icon><Top /></el-icon>
                8.2%
              </span>
              <span class="trend-label">较上周</span>
            </div>
          </div>
          <div class="stat-card-footer">
            <div class="stat-card-progress">
              <el-progress :percentage="65" :show-text="false" :stroke-width="4" color="#10b981" />
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card stat-card-orange">
          <div class="stat-card-header">
            <div class="stat-card-title">本月成交</div>
            <div class="stat-card-icon">
              <el-icon><TrendCharts /></el-icon>
            </div>
          </div>
          <div class="stat-card-body">
            <div class="stat-card-value">{{ formatMoney(statistics.closed_amount_month) }}</div>
            <div class="stat-card-trend">
              <span class="trend-up">
                <el-icon><Top /></el-icon>
                23.8%
              </span>
              <span class="trend-label">较上月</span>
            </div>
          </div>
          <div class="stat-card-footer">
            <div class="stat-card-progress">
              <el-progress :percentage="82" :show-text="false" :stroke-width="4" color="#f59e0b" />
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card stat-card-red">
          <div class="stat-card-header">
            <div class="stat-card-title">机会金额</div>
            <div class="stat-card-icon">
              <el-icon><Money /></el-icon>
            </div>
          </div>
          <div class="stat-card-body">
            <div class="stat-card-value">{{ formatMoney(statistics.opportunities_amount) }}</div>
            <div class="stat-card-trend">
              <span class="trend-down">
                <el-icon><Bottom /></el-icon>
                5.1%
              </span>
              <span class="trend-label">较上月</span>
            </div>
          </div>
          <div class="stat-card-footer">
            <div class="stat-card-progress">
              <el-progress :percentage="45" :show-text="false" :stroke-width="4" color="#ef4444" />
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="20" class="chart-row">
      <el-col :span="16">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <div class="header-left">
                <el-icon class="header-icon"><TrendCharts /></el-icon>
                <span class="header-title">客户增长趋势</span>
              </div>
              <el-radio-group v-model="trendPeriod" size="small">
                <el-radio-button label="7 天" />
                <el-radio-button label="30 天" />
                <el-radio-button label="90 天" />
              </el-radio-group>
            </div>
          </template>
          <div ref="trendChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <div class="header-left">
                <el-icon class="header-icon"><PieChart /></el-icon>
                <span class="header-title">客户等级分布</span>
              </div>
            </div>
          </template>
          <div ref="levelChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 底部图表行 -->
    <el-row :gutter="20" class="chart-row">
      <el-col :span="12">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <div class="header-left">
                <el-icon class="header-icon"><DataLine /></el-icon>
                <span class="header-title">业绩完成情况</span>
              </div>
            </div>
          </template>
          <div ref="performanceChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <div class="header-left">
                <el-icon class="header-icon"><MapLocation /></el-icon>
                <span class="header-title">客户地域分布</span>
              </div>
            </div>
          </template>
          <div ref="mapChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed } from 'vue'
import * as echarts from 'echarts'
import { getDashboardData } from '@/api/dashboard'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

const statistics = ref({
  total_customers: 0,
  processing_services: 0,
  closed_amount_month: 0,
  opportunities_amount: 0
})

const trendPeriod = ref('7 天')

const trendChart = ref(null)
const levelChart = ref(null)
const performanceChart = ref(null)
const mapChart = ref(null)
let trendChartInstance = null
let levelChartInstance = null
let performanceChartInstance = null
let mapChartInstance = null

const formatMoney = (value) => {
  if (!value) return '¥0'
  return '¥' + parseFloat(value).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })
}

const initTrendChart = (data) => {
  if (!trendChart.value) return
  trendChartInstance = echarts.init(trendChart.value)
  
  const defaultData = [
    { date: '2024-01', count: 120 },
    { date: '2024-02', count: 200 },
    { date: '2024-03', count: 150 },
    { date: '2024-04', count: 80 },
    { date: '2024-05', count: 70 },
    { date: '2024-06', count: 110 },
    { date: '2024-07', count: 130 }
  ]
  
  const chartData = data && data.length > 0 ? data : defaultData
  
  trendChartInstance.setOption({
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(255, 255, 255, 0.95)',
      borderColor: '#e2e8f0',
      textStyle: { color: '#1e293b' },
      extraCssText: 'box-shadow: 0 4px 12px rgba(0,0,0,0.1); border-radius: 8px;'
    },
    grid: { left: '3%', right: '4%', bottom: '3%', top: '10%', containLabel: true },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: chartData.map(item => item.date),
      axisLine: { lineStyle: { color: '#e2e8f0' } },
      axisLabel: { color: '#64748b' }
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
      axisLabel: { color: '#64748b' }
    },
    series: [{
      data: chartData.map(item => item.count),
      type: 'line',
      smooth: true,
      symbol: 'circle',
      symbolSize: 8,
      itemStyle: {
        color: '#667eea',
        borderColor: '#fff',
        borderWidth: 2
      },
      areaStyle: {
        color: {
          type: 'linear',
          x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [
            { offset: 0, color: 'rgba(102, 126, 234, 0.3)' },
            { offset: 1, color: 'rgba(102, 126, 234, 0.02)' }
          ]
        }
      },
      lineStyle: { width: 3 }
    }]
  })
}

const initLevelChart = (data) => {
  if (!levelChart.value) return
  levelChartInstance = echarts.init(levelChart.value)
  
  const defaultData = [
    { name: 'A 级客户', value: 120 },
    { name: 'B 级客户', value: 200 },
    { name: 'C 级客户', value: 150 },
    { name: 'D 级客户', value: 80 }
  ]
  
  const chartData = data && data.length > 0 
    ? data.map(item => ({ name: item.level + '级客户', value: item.count }))
    : defaultData
  
  levelChartInstance.setOption({
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(255, 255, 255, 0.95)',
      borderColor: '#e2e8f0',
      textStyle: { color: '#1e293b' },
      extraCssText: 'box-shadow: 0 4px 12px rgba(0,0,0,0.1); border-radius: 8px;'
    },
    legend: {
      bottom: '0%',
      left: 'center',
      textStyle: { color: '#64748b' }
    },
    series: [{
      type: 'pie',
      radius: ['45%', '70%'],
      center: ['50%', '45%'],
      avoidLabelOverlap: false,
      itemStyle: {
        borderRadius: 12,
        borderColor: '#fff',
        borderWidth: 3
      },
      label: { show: false },
      emphasis: {
        label: { 
          show: true, 
          fontSize: 16, 
          fontWeight: 'bold',
          color: '#1e293b'
        },
        itemStyle: {
          shadowBlur: 10,
          shadowOffsetX: 0,
          shadowColor: 'rgba(0, 0, 0, 0.2)'
        }
      },
      data: chartData.map((item, index) => ({
        ...item,
        itemStyle: {
          color: ['#667eea', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6'][index % 5]
        }
      }))
    }]
  })
}

const initPerformanceChart = () => {
  if (!performanceChart.value) return
  performanceChartInstance = echarts.init(performanceChart.value)
  
  performanceChartInstance.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: 'rgba(255, 255, 255, 0.95)',
      borderColor: '#e2e8f0',
      textStyle: { color: '#1e293b' }
    },
    grid: { left: '3%', right: '4%', bottom: '3%', top: '10%', containLabel: true },
    xAxis: {
      type: 'category',
      data: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'],
      axisLine: { lineStyle: { color: '#e2e8f0' } },
      axisLabel: { color: '#64748b' }
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
      axisLabel: { color: '#64748b' }
    },
    series: [
      {
        name: '目标业绩',
        type: 'bar',
        data: [100, 120, 100, 140, 130, 110, 150],
        itemStyle: {
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(102, 126, 234, 0.8)' },
              { offset: 1, color: 'rgba(102, 126, 234, 0.3)' }
            ]
          }
        },
        barWidth: 20,
        borderRadius: [8, 8, 0, 0]
      },
      {
        name: '实际业绩',
        type: 'bar',
        data: [80, 110, 90, 130, 120, 100, 140],
        itemStyle: {
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(16, 185, 129, 0.8)' },
              { offset: 1, color: 'rgba(16, 185, 129, 0.3)' }
            ]
          }
        },
        barWidth: 20,
        borderRadius: [8, 8, 0, 0]
      }
    ]
  })
}

const initMapChart = () => {
  if (!mapChart.value) return
  mapChartInstance = echarts.init(mapChart.value)
  
  mapChartInstance.setOption({
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(255, 255, 255, 0.95)',
      borderColor: '#e2e8f0',
      textStyle: { color: '#1e293b' }
    },
    visualMap: {
      min: 0,
      max: 1000,
      left: 'left',
      bottom: '0',
      text: ['高', '低'],
      textStyle: { color: '#64748b' },
      inRange: {
        color: ['#e0f2fe', '#7dd3fc', '#0ea5e9', '#0284c7', '#0369a1']
      }
    },
    series: [{
      type: 'map',
      mapType: 'china',
      roam: false,
      label: {
        show: false,
        color: '#64748b'
      },
      itemStyle: {
        borderColor: '#fff',
        borderWidth: 1,
        areaColor: '#f1f5f9'
      },
      emphasis: {
        itemStyle: {
          areaColor: '#667eea',
          shadowBlur: 10,
          shadowColor: 'rgba(0, 0, 0, 0.2)'
        },
        label: {
          show: true,
          color: '#fff'
        }
      },
      data: [
        { name: '北京', value: 500 },
        { name: '上海', value: 600 },
        { name: '广东', value: 800 },
        { name: '浙江', value: 400 },
        { name: '江苏', value: 450 }
      ]
    }]
  })
}

const loadData = async () => {
  try {
    const res = await getDashboardData()
    if (res) {
      statistics.value = res.statistics || statistics.value
      initTrendChart(res.trends?.customer_trend || [])
      initLevelChart(res.distribution?.customer_level || [])
      initPerformanceChart()
      initMapChart()
    }
  } catch (error) {
    console.error('加载 Dashboard 数据失败:', error)
    // 加载失败时显示默认数据
    initTrendChart([])
    initLevelChart([])
    initPerformanceChart()
    initMapChart()
  }
}

onMounted(() => {
  loadData()
  window.addEventListener('resize', () => {
    trendChartInstance?.resize()
    levelChartInstance?.resize()
    performanceChartInstance?.resize()
    mapChartInstance?.resize()
  })
})

onUnmounted(() => {
  trendChartInstance?.dispose()
  levelChartInstance?.dispose()
  performanceChartInstance?.dispose()
  mapChartInstance?.dispose()
})
</script>

<style scoped>
.dashboard {
  padding: 0;
}

/* 欢迎横幅 */
.welcome-banner {
  margin-bottom: 24px;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  border-radius: 16px;
  padding: 24px 32px;
  box-shadow: 0 10px 30px rgba(102, 126, 234, 0.3);
  position: relative;
  overflow: hidden;
}

.welcome-banner::before {
  content: '';
  position: absolute;
  top: -50%;
  right: -10%;
  width: 300px;
  height: 300px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 50%;
}

.welcome-banner::after {
  content: '';
  position: absolute;
  bottom: -30%;
  left: 5%;
  width: 200px;
  height: 200px;
  background: rgba(255, 255, 255, 0.08);
  border-radius: 50%;
}

.banner-content {
  display: flex;
  justify-content: space-between;
  align-items: center;
  position: relative;
  z-index: 1;
}

.banner-text {
  flex: 1;
}

.welcome-title {
  font-size: 28px;
  font-weight: 700;
  color: #fff;
  margin: 0 0 8px 0;
  letter-spacing: 0.5px;
}

.welcome-subtitle {
  font-size: 14px;
  color: rgba(255, 255, 255, 0.9);
  margin: 0;
}

.banner-stats {
  display: flex;
  align-items: center;
  gap: 24px;
  background: rgba(255, 255, 255, 0.15);
  padding: 16px 24px;
  border-radius: 12px;
  backdrop-filter: blur(10px);
}

.mini-stat {
  text-align: center;
}

.mini-stat-value {
  font-size: 32px;
  font-weight: 700;
  color: #fff;
  line-height: 1;
  margin-bottom: 4px;
}

.mini-stat-label {
  font-size: 12px;
  color: rgba(255, 255, 255, 0.8);
}

.mini-stat-divider {
  width: 1px;
  height: 40px;
  background: rgba(255, 255, 255, 0.3);
}

/* 统计卡片行 */
.statistics-row {
  margin-bottom: 24px;
}

/* 统计卡片 */
.stat-card {
  border: none;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  transition: all 0.3s ease;
  overflow: hidden;
  height: 180px;
}

.stat-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.stat-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid rgba(0, 0, 0, 0.05);
}

.stat-card-title {
  font-size: 14px;
  font-weight: 600;
  color: #64748b;
  margin: 0;
}

.stat-card-icon {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  color: #fff;
}

.stat-card-blue .stat-card-icon {
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  box-shadow: 0 4px 12px rgba(102, 126, 234, 0.3);
}

.stat-card-green .stat-card-icon {
  background: linear-gradient(135deg, #10b981 0%, #059669 100%);
  box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
}

.stat-card-orange .stat-card-icon {
  background: linear-gradient(135deg, #f59e0b 0%, #d97706 100%);
  box-shadow: 0 4px 12px rgba(245, 158, 11, 0.3);
}

.stat-card-red .stat-card-icon {
  background: linear-gradient(135deg, #ef4444 0%, #dc2626 100%);
  box-shadow: 0 4px 12px rgba(239, 68, 68, 0.3);
}

.stat-card-body {
  padding: 16px 20px;
}

.stat-card-value {
  font-size: 32px;
  font-weight: 700;
  color: #1e293b;
  line-height: 1;
  margin-bottom: 12px;
}

.stat-card-trend {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.trend-up {
  display: flex;
  align-items: center;
  gap: 4px;
  color: #10b981;
  font-weight: 600;
}

.trend-down {
  display: flex;
  align-items: center;
  gap: 4px;
  color: #ef4444;
  font-weight: 600;
}

.trend-label {
  color: #94a3b8;
}

.stat-card-footer {
  padding: 0 20px 16px 20px;
}

.stat-card-progress {
  height: 4px;
}

/* 图表卡片行 */
.chart-row {
  margin-bottom: 24px;
}

.chart-card {
  border: none;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  transition: all 0.3s ease;
}

.chart-card:hover {
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
}

.chart-card :deep(.el-card__header) {
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  border-bottom: 1px solid #e2e8f0;
  padding: 16px 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.header-icon {
  font-size: 18px;
  color: #667eea;
}

.header-title {
  font-size: 16px;
  font-weight: 600;
  color: #1e293b;
}

.chart-container {
  height: 320px;
  padding: 16px;
}

/* 响应式设计 */
@media (max-width: 1200px) {
  .welcome-banner {
    padding: 20px 24px;
  }
  
  .welcome-title {
    font-size: 24px;
  }
  
  .banner-stats {
    display: none;
  }
  
  .stat-card {
    height: auto;
  }
  
  .chart-container {
    height: 280px;
  }
}

@media (max-width: 768px) {
  .welcome-banner {
    padding: 16px 20px;
  }
  
  .welcome-title {
    font-size: 20px;
  }
  
  .welcome-subtitle {
    font-size: 13px;
  }
  
  .statistics-row {
    margin-bottom: 16px;
  }
  
  .chart-row {
    margin-bottom: 16px;
  }
  
  .chart-container {
    height: 240px;
  }
}
</style>
