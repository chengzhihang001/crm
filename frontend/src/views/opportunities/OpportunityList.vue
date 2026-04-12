<template>
  <div class="opportunity-list">
    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="机会名称" clearable />
        </el-form-item>
        <el-form-item label="销售阶段">
          <el-select v-model="searchForm.stage" placeholder="请选择" clearable>
            <el-option label="线索" value="lead" />
            <el-option label="资质审核" value="qualified" />
            <el-option label="方案报价" value="proposal" />
            <el-option label="谈判" value="negotiation" />
            <el-option label="成交" value="closed_won" />
            <el-option label="流失" value="closed_lost" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleSearch">
            <el-icon><Search /></el-icon>搜索
          </el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 操作栏 -->
    <el-card class="table-card">
      <div class="table-header">
        <el-button type="primary" @click="handleAdd">
          <el-icon><Plus /></el-icon>新增机会
        </el-button>
        <el-button @click="showFunnel = true">
          <el-icon><TrendCharts /></el-icon>销售漏斗
        </el-button>
      </div>

      <!-- 数据表格 -->
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="opportunity_no" label="机会编号" width="120" />
        <el-table-column prop="name" label="机会名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="customer" label="客户" min-width="150">
          <template #default="{ row }">
            {{ row.customer?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="stage" label="阶段" width="100">
          <template #default="{ row }">
            <el-tag :type="getStageType(row.stage)">{{ getStageText(row.stage) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="expected_amount" label="预计金额" width="120">
          <template #default="{ row }">
            {{ formatMoney(row.expected_amount) }}
          </template>
        </el-table-column>
        <el-table-column prop="win_probability" label="赢单概率" width="100">
          <template #default="{ row }">
            {{ row.win_probability }}%
          </template>
        </el-table-column>
        <el-table-column prop="expected_close_date" label="预计成交" width="120">
          <template #default="{ row }">
            {{ formatDate(row.expected_close_date) }}
          </template>
        </el-table-column>
        <el-table-column prop="owner" label="负责人" width="100">
          <template #default="{ row }">
            {{ row.owner?.real_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handleUpdateStage(row)">更新阶段</el-button>
            <el-button type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.page_size"
          :page-sizes="[10, 20, 50, 100]"
          :total="pagination.total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>

    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="600px" destroy-on-close>
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="100px">
        <el-form-item label="机会名称" prop="name">
          <el-input v-model="formData.name" placeholder="请输入机会名称" />
        </el-form-item>
        <el-form-item label="客户" prop="customer_id">
          <el-select v-model="formData.customer_id" placeholder="请选择客户" filterable>
            <el-option
              v-for="customer in customerList"
              :key="customer.id"
              :label="customer.name"
              :value="customer.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="销售阶段" prop="stage">
          <el-select v-model="formData.stage" placeholder="请选择">
            <el-option label="线索" value="lead" />
            <el-option label="资质审核" value="qualified" />
            <el-option label="方案报价" value="proposal" />
            <el-option label="谈判" value="negotiation" />
            <el-option label="成交" value="closed_won" />
            <el-option label="流失" value="closed_lost" />
          </el-select>
        </el-form-item>
        <el-form-item label="预计金额">
          <el-input-number v-model="formData.expected_amount" :min="0" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="预计成交">
          <el-date-picker v-model="formData.expected_close_date" type="date" placeholder="选择日期" style="width: 100%" />
        </el-form-item>
        <el-form-item label="赢单概率">
          <el-slider v-model="formData.win_probability" :max="100" show-stops />
        </el-form-item>
        <el-form-item label="机会描述">
          <el-input v-model="formData.description" type="textarea" placeholder="请输入机会描述" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit" :loading="submitLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 更新阶段对话框 -->
    <el-dialog v-model="stageVisible" title="更新销售阶段" width="400px">
      <el-form label-width="100px">
        <el-form-item label="新阶段">
          <el-select v-model="stageData.stage" placeholder="请选择">
            <el-option label="线索" value="lead" />
            <el-option label="资质审核" value="qualified" />
            <el-option label="方案报价" value="proposal" />
            <el-option label="谈判" value="negotiation" />
            <el-option label="成交" value="closed_won" />
            <el-option label="流失" value="closed_lost" />
          </el-select>
        </el-form-item>
        <el-form-item label="流失原因" v-if="stageData.stage === 'closed_lost'">
          <el-input v-model="stageData.lost_reason" type="textarea" placeholder="请输入流失原因" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="stageVisible = false">取消</el-button>
        <el-button type="primary" @click="handleStageSubmit" :loading="stageLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 销售漏斗对话框 -->
    <el-dialog v-model="showFunnel" title="销售漏斗" width="800px">
      <div ref="funnelChart" class="funnel-chart"></div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getOpportunityList, createOpportunity, updateOpportunity, deleteOpportunity, updateOpportunityStage, getSalesFunnel } from '@/api/opportunity'
import { getCustomerList } from '@/api/customer'

// 搜索表单
const searchForm = reactive({
  keyword: '',
  stage: ''
})

// 表格数据
const tableData = ref([])
const loading = ref(false)
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0
})

// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('新增机会')
const formRef = ref(null)
const formData = reactive({
  id: null,
  name: '',
  customer_id: null,
  stage: 'lead',
  expected_amount: 0,
  expected_close_date: null,
  win_probability: 50,
  description: ''
})
const formRules = {
  name: [{ required: true, message: '请输入机会名称', trigger: 'blur' }],
  customer_id: [{ required: true, message: '请选择客户', trigger: 'change' }],
  stage: [{ required: true, message: '请选择销售阶段', trigger: 'change' }]
}
const submitLoading = ref(false)

// 客户列表
const customerList = ref([])

// 阶段更新
const stageVisible = ref(false)
const stageData = reactive({
  opportunity_id: null,
  stage: '',
  lost_reason: ''
})
const stageLoading = ref(false)

// 销售漏斗
const showFunnel = ref(false)
const funnelChart = ref(null)
let funnelChartInstance = null

// 获取机会列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getOpportunityList({
      ...searchForm,
      page: pagination.page,
      page_size: pagination.page_size
    })
    tableData.value = res.items
    pagination.total = res.total
  } catch (error) {
    console.error(error)
  } finally {
    loading.value = false
  }
}

// 获取客户列表
const fetchCustomers = async () => {
  try {
    const res = await getCustomerList({ page_size: 1000 })
    customerList.value = res.items
  } catch (error) {
    console.error(error)
  }
}

// 搜索
const handleSearch = () => {
  pagination.page = 1
  fetchData()
}

// 重置
const handleReset = () => {
  Object.keys(searchForm).forEach(key => {
    searchForm[key] = ''
  })
  handleSearch()
}

// 新增
const handleAdd = () => {
  dialogTitle.value = '新增机会'
  Object.keys(formData).forEach(key => {
    formData[key] = key === 'stage' ? 'lead' : key === 'win_probability' ? 50 : key === 'expected_amount' ? 0 : null
  })
  formData.id = null
  dialogVisible.value = true
  fetchCustomers()
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑机会'
  Object.assign(formData, row)
  dialogVisible.value = true
  fetchCustomers()
}

// 更新阶段
const handleUpdateStage = (row) => {
  stageData.opportunity_id = row.id
  stageData.stage = row.stage
  stageData.lost_reason = ''
  stageVisible.value = true
}

// 提交阶段更新
const handleStageSubmit = async () => {
  stageLoading.value = true
  try {
    await updateOpportunityStage(stageData.opportunity_id, {
      stage: stageData.stage,
      lost_reason: stageData.lost_reason
    })
    ElMessage.success('阶段更新成功')
    stageVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    stageLoading.value = false
  }
}

// 提交
const handleSubmit = async () => {
  const valid = await formRef.value.validate()
  if (!valid) return

  submitLoading.value = true
  try {
    if (formData.id) {
      await updateOpportunity(formData.id, formData)
      ElMessage.success('更新成功')
    } else {
      await createOpportunity(formData)
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    submitLoading.value = false
  }
}

// 删除
const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该销售机会吗？', '提示', { type: 'warning' })
    await deleteOpportunity(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

// 分页
const handleSizeChange = (size) => {
  pagination.page_size = size
  fetchData()
}

const handlePageChange = (page) => {
  pagination.page = page
  fetchData()
}

// 初始化漏斗图
const initFunnelChart = async () => {
  await nextTick()
  if (!funnelChart.value) return
  
  funnelChartInstance = echarts.init(funnelChart.value)
  
  try {
    const res = await getSalesFunnel()
    const funnelData = res.funnel.map(item => ({
      name: item.name,
      value: item.count
    }))
    
    funnelChartInstance.setOption({
      tooltip: { trigger: 'item' },
      series: [{
        type: 'funnel',
        left: '10%',
        top: 60,
        bottom: 60,
        width: '80%',
        min: 0,
        max: Math.max(...funnelData.map(d => d.value)) || 100,
        minSize: '0%',
        maxSize: '100%',
        sort: 'descending',
        gap: 2,
        label: {
          show: true,
          position: 'inside'
        },
        data: funnelData
      }]
    })
  } catch (error) {
    console.error(error)
  }
}

// 工具函数
const getStageType = (stage) => {
  const map = {
    lead: 'info',
    qualified: 'warning',
    proposal: 'primary',
    negotiation: 'warning',
    closed_won: 'success',
    closed_lost: 'danger'
  }
  return map[stage] || 'info'
}

const getStageText = (stage) => {
  const map = {
    lead: '线索',
    qualified: '资质审核',
    proposal: '方案报价',
    negotiation: '谈判',
    closed_won: '成交',
    closed_lost: '流失'
  }
  return map[stage] || stage
}

const formatMoney = (value) => {
  if (!value) return '¥0'
  return '¥' + parseFloat(value).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })
}

const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleDateString('zh-CN')
}

onMounted(() => {
  fetchData()
})

// 监听漏斗对话框
import { watch } from 'vue'
watch(showFunnel, (val) => {
  if (val) {
    initFunnelChart()
  }
})
</script>

<style scoped>
.opportunity-list {
  padding: 20px;
}

.search-card {
  margin-bottom: 20px;
}

.table-card {
  margin-bottom: 20px;
}

.table-header {
  margin-bottom: 20px;
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}

.funnel-chart {
  height: 400px;
}
</style>
