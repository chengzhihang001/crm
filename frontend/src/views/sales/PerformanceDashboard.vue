<template>
  <div class="performance-dashboard">
    <!-- 统计卡片 -->
    <el-row :gutter="20" class="statistics-row">
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #409EFF;">
            <el-icon><TrendCharts /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ formatMoney(summary.total_won_amount) }}</div>
            <div class="stat-label">成交总额</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #67C23A;">
            <el-icon><CircleCheck /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ summary.total_won_count }}</div>
            <div class="stat-label">成交数量</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #E6A23C;">
            <el-icon><Document /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ formatMoney(summary.total_contract_amount) }}</div>
            <div class="stat-label">合同总额</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-icon" style="background: #F56C6C;">
            <el-icon><Trophy /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ rankingList.length > 0 ? rankingList[0].user?.real_name : '-' }}</div>
            <div class="stat-label">销售冠军</div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="20" class="chart-row">
      <el-col :span="12">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>销售排名</span>
              <el-radio-group v-model="rankingPeriod" size="small" @change="fetchRanking">
                <el-radio-button label="month">本月</el-radio-button>
                <el-radio-button label="year">本年</el-radio-button>
              </el-radio-group>
            </div>
          </template>
          <div ref="rankingChart" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card>
          <template #header>
            <div class="card-header">
              <span>业绩趋势</span>
              <el-select v-model="trendUserId" size="small" placeholder="选择人员" @change="fetchTrend">
                <el-option
                  v-for="user in userList"
                  :key="user.id"
                  :label="user.real_name"
                  :value="user.id"
                />
              </el-select>
            </div>
          </template>
          <div ref="trendChart" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 销售目标 -->
    <el-card class="target-card">
      <template #header>
        <div class="card-header">
          <span>销售目标</span>
          <el-button type="primary" size="small" @click="handleAddTarget">
            <el-icon><Plus /></el-icon>新增目标
          </el-button>
        </div>
      </template>
      <el-table :data="targetList" v-loading="targetLoading" stripe>
        <el-table-column prop="user" label="销售人员" width="120">
          <template #default="{ row }">
            {{ row.user?.real_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="target_type" label="目标类型" width="100">
          <template #default="{ row }">
            {{ getTargetTypeText(row.target_type) }}
          </template>
        </el-table-column>
        <el-table-column prop="target_period" label="目标周期" width="150">
          <template #default="{ row }">
            {{ formatTargetPeriod(row) }}
          </template>
        </el-table-column>
        <el-table-column prop="target_amount" label="目标金额" width="150">
          <template #default="{ row }">
            {{ formatMoney(row.target_amount) }}
          </template>
        </el-table-column>
        <el-table-column prop="actual_amount" label="完成金额" width="150">
          <template #default="{ row }">
            {{ formatMoney(row.actual_amount) }}
          </template>
        </el-table-column>
        <el-table-column prop="completion_rate" label="完成率" width="120">
          <template #default="{ row }">
            <el-progress :percentage="parseFloat(row.completion_rate)" :status="getProgressStatus(row.completion_rate)" />
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEditTarget(row)">编辑</el-button>
            <el-button type="danger" link @click="handleDeleteTarget(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 新增/编辑目标对话框 -->
    <el-dialog v-model="targetDialogVisible" :title="targetDialogTitle" width="500px" destroy-on-close>
      <el-form ref="targetFormRef" :model="targetForm" :rules="targetRules" label-width="100px">
        <el-form-item label="销售人员" prop="user_id">
          <el-select v-model="targetForm.user_id" placeholder="请选择" filterable>
            <el-option
              v-for="user in userList"
              :key="user.id"
              :label="user.real_name"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="目标类型" prop="target_type">
          <el-radio-group v-model="targetForm.target_type">
            <el-radio label="monthly">月度</el-radio>
            <el-radio label="quarterly">季度</el-radio>
            <el-radio label="yearly">年度</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="目标年份" prop="target_year">
          <el-input-number v-model="targetForm.target_year" :min="2020" :max="2100" style="width: 100%" />
        </el-form-item>
        <el-form-item label="目标月份" v-if="targetForm.target_type === 'monthly'">
          <el-select v-model="targetForm.target_month" placeholder="请选择">
            <el-option v-for="m in 12" :key="m" :label="m + '月'" :value="m" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标季度" v-if="targetForm.target_type === 'quarterly'">
          <el-select v-model="targetForm.target_quarter" placeholder="请选择">
            <el-option label="第一季度" :value="1" />
            <el-option label="第二季度" :value="2" />
            <el-option label="第三季度" :value="3" />
            <el-option label="第四季度" :value="4" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标金额" prop="target_amount">
          <el-input-number v-model="targetForm.target_amount" :min="0" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="目标数量">
          <el-input-number v-model="targetForm.target_count" :min="0" style="width: 100%" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="targetForm.remark" type="textarea" placeholder="请输入备注" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="targetDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleTargetSubmit" :loading="targetSubmitLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getSalesTargets, createSalesTarget, updateSalesTarget, deleteSalesTarget, getSalesRanking, getPerformanceTrend } from '@/api/salesTarget'
import { basedataApi } from '@/api/crud'

// 统计数据
const summary = reactive({
  total_won_amount: 0,
  total_won_count: 0,
  total_contract_amount: 0
})

// 排名
const rankingList = ref([])
const rankingPeriod = ref('month')
const rankingChart = ref(null)
let rankingChartInstance = null

// 趋势
const trendUserId = ref(null)
const trendChart = ref(null)
let trendChartInstance = null

// 用户列表
const userList = ref([])

// 销售目标
const targetList = ref([])
const targetLoading = ref(false)

// 目标对话框
const targetDialogVisible = ref(false)
const targetDialogTitle = ref('新增目标')
const targetFormRef = ref(null)
const targetForm = reactive({
  id: null,
  user_id: null,
  target_year: new Date().getFullYear(),
  target_month: null,
  target_quarter: null,
  target_type: 'monthly',
  target_amount: 0,
  target_count: null,
  remark: ''
})
const targetRules = {
  user_id: [{ required: true, message: '请选择销售人员', trigger: 'change' }],
  target_type: [{ required: true, message: '请选择目标类型', trigger: 'change' }],
  target_year: [{ required: true, message: '请输入目标年份', trigger: 'blur' }],
  target_amount: [{ required: true, message: '请输入目标金额', trigger: 'blur' }]
}
const targetSubmitLoading = ref(false)

// 获取销售排名
const fetchRanking = async () => {
  try {
    const params = {}
    const now = new Date()
    if (rankingPeriod.value === 'month') {
      params.year = now.getFullYear()
      params.month = now.getMonth() + 1
    } else {
      params.year = now.getFullYear()
    }
    const res = await getSalesRanking(params)
    rankingList.value = res.items
    initRankingChart(res.items)
  } catch (error) {
    console.error(error)
  }
}

// 获取业绩趋势
const fetchTrend = async () => {
  if (!trendUserId.value) return
  try {
    const res = await getPerformanceTrend(trendUserId.value, { year: new Date().getFullYear() })
    initTrendChart(res.items)
  } catch (error) {
    console.error(error)
  }
}

// 获取销售目标
const fetchTargets = async () => {
  targetLoading.value = true
  try {
    const res = await getSalesTargets({ page_size: 100 })
    targetList.value = res.items
    if (res.summary) {
      Object.assign(summary, res.summary)
    }
  } catch (error) {
    console.error(error)
  } finally {
    targetLoading.value = false
  }
}

// 获取用户列表
const fetchUsers = async () => {
  try {
    const opt = await basedataApi.options()
    const list = opt.users || []
    userList.value = list
    if (list.length > 0 && !trendUserId.value) {
      trendUserId.value = list[0].id
      fetchTrend()
    }
  } catch (error) {
    console.error(error)
  }
}

// 初始化排名图表
const initRankingChart = (data) => {
  if (!rankingChart.value) return
  if (rankingChartInstance) {
    rankingChartInstance.dispose()
  }
  rankingChartInstance = echarts.init(rankingChart.value)
  
  const top10 = data.slice(0, 10)
  
  rankingChartInstance.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
    xAxis: { type: 'value', axisLabel: { formatter: (value) => '¥' + (value / 10000).toFixed(0) + '万' } },
    yAxis: { type: 'category', data: top10.map(item => item.user?.real_name).reverse() },
    series: [{
      type: 'bar',
      data: top10.map(item => item.won_amount).reverse(),
      itemStyle: { color: '#409EFF' },
      label: { show: true, position: 'right', formatter: (params) => '¥' + (params.value / 10000).toFixed(1) + '万' }
    }]
  })
}

// 初始化趋势图表
const initTrendChart = (data) => {
  if (!trendChart.value) return
  if (trendChartInstance) {
    trendChartInstance.dispose()
  }
  trendChartInstance = echarts.init(trendChart.value)
  
  trendChartInstance.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['成交金额', '成交数量'] },
    grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
    xAxis: { type: 'category', data: data.map(item => item.period) },
    yAxis: [
      { type: 'value', name: '金额', axisLabel: { formatter: (value) => '¥' + (value / 10000).toFixed(0) + '万' } },
      { type: 'value', name: '数量', minInterval: 1 }
    ],
    series: [
      {
        name: '成交金额',
        type: 'line',
        data: data.map(item => item.won_amount),
        smooth: true,
        itemStyle: { color: '#409EFF' },
        areaStyle: { color: 'rgba(64, 158, 255, 0.1)' }
      },
      {
        name: '成交数量',
        type: 'bar',
        yAxisIndex: 1,
        data: data.map(item => item.won_count),
        itemStyle: { color: '#67C23A' }
      }
    ]
  })
}

// 新增目标
const handleAddTarget = () => {
  targetDialogTitle.value = '新增目标'
  Object.keys(targetForm).forEach(key => {
    targetForm[key] = key === 'target_year' ? new Date().getFullYear() : key === 'target_type' ? 'monthly' : key === 'target_amount' ? 0 : null
  })
  targetForm.id = null
  targetDialogVisible.value = true
}

// 编辑目标
const handleEditTarget = (row) => {
  targetDialogTitle.value = '编辑目标'
  Object.assign(targetForm, row)
  targetDialogVisible.value = true
}

// 提交目标
const handleTargetSubmit = async () => {
  const valid = await targetFormRef.value.validate()
  if (!valid) return

  targetSubmitLoading.value = true
  try {
    if (targetForm.id) {
      await updateSalesTarget(targetForm.id, targetForm)
      ElMessage.success('更新成功')
    } else {
      await createSalesTarget(targetForm)
      ElMessage.success('创建成功')
    }
    targetDialogVisible.value = false
    fetchTargets()
  } catch (error) {
    console.error(error)
  } finally {
    targetSubmitLoading.value = false
  }
}

// 删除目标
const handleDeleteTarget = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该销售目标吗？', '提示', { type: 'warning' })
    await deleteSalesTarget(row.id)
    ElMessage.success('删除成功')
    fetchTargets()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

// 工具函数
const getTargetTypeText = (type) => {
  const map = { monthly: '月度', quarterly: '季度', yearly: '年度' }
  return map[type] || type
}

const formatTargetPeriod = (row) => {
  if (row.target_type === 'monthly' && row.target_month) {
    return `${row.target_year}年${row.target_month}月`
  } else if (row.target_type === 'quarterly' && row.target_quarter) {
    return `${row.target_year}年Q${row.target_quarter}`
  } else {
    return `${row.target_year}年`
  }
}

const getProgressStatus = (rate) => {
  const value = parseFloat(rate)
  if (value >= 100) return 'success'
  if (value >= 60) return ''
  return 'exception'
}

const getStatusType = (status) => {
  const map = { active: 'primary', completed: 'success', cancelled: 'danger' }
  return map[status] || 'info'
}

const getStatusText = (status) => {
  const map = { active: '进行中', completed: '已完成', cancelled: '已取消' }
  return map[status] || status
}

const formatMoney = (value) => {
  if (!value) return '¥0'
  return '¥' + parseFloat(value).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })
}

// 窗口缩放时自适应图表（命名函数以便组件卸载时移除监听，避免内存泄漏）
const handleResize = () => {
  rankingChartInstance?.resize()
  trendChartInstance?.resize()
}

onMounted(() => {
  fetchRanking()
  fetchTargets()
  fetchUsers()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  rankingChartInstance?.dispose()
  trendChartInstance?.dispose()
})
</script>

<style scoped>
.performance-dashboard {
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
  color: #303133;
  margin-bottom: 5px;
}

.stat-label {
  font-size: 14px;
  color: #909399;
}

.chart-row {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.chart-container {
  height: 300px;
}

.target-card {
  margin-bottom: 20px;
}
</style>
