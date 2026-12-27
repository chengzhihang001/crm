<template>
  <div class="opportunity-list">
    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="机会名称" clearable @keyup.enter="handleSearch" />
        </el-form-item>
        <el-form-item label="销售阶段">
          <el-select v-model="searchForm.stage" placeholder="请选择" clearable>
            <el-option v-for="opt in STAGE_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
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
        <el-table-column prop="customer" label="客户" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.customer?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="stage" label="阶段" width="120">
          <template #default="{ row }">
            <el-tag :type="getStageType(row.stage)">{{ getStageText(row.stage) }}</el-tag>
            <div v-if="row.stage === 'closed_lost' && row.lost_reason" class="lost-reason" :title="row.lost_reason">
              {{ row.lost_reason }}
            </div>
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
        <el-table-column label="操作" width="320" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="!isClosedStage(row.stage)"
              type="primary"
              size="small"
              @click="handleAdvance(row)"
            >推进</el-button>
            <el-button
              v-if="!isClosedStage(row.stage)"
              type="danger"
              link
              @click="handleQuickLost(row)"
            >输单</el-button>
            <el-button
              v-if="row.stage !== 'closed_lost'"
              type="primary"
              link
              :loading="convertingId === row.id"
              @click="handleConvertContract(row)"
            >转合同</el-button>
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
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
          <el-select v-model="formData.stage" placeholder="请选择" @change="handleFormStageChange">
            <el-option v-for="opt in STAGE_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="预计金额">
          <el-input-number v-model="formData.expected_amount" :min="0" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="预计成交">
          <el-date-picker
            v-model="formData.expected_close_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择日期"
            style="width: 100%"
          />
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

    <!-- 极简推进对话框 -->
    <el-dialog v-model="advanceVisible" title="推进商机" width="440px" destroy-on-close>
      <div class="advance-current">
        当前商机：<b>{{ advanceForm.name }}</b>
        <el-tag size="small" :type="getStageType(advanceCurrentStage)" style="margin-left: 6px">
          {{ getStageText(advanceCurrentStage) }}
        </el-tag>
      </div>
      <el-form ref="advanceFormRef" :model="advanceForm" :rules="advanceRules" label-width="90px">
        <el-form-item label="下一步" prop="target_stage">
          <el-radio-group v-model="advanceForm.target_stage" class="advance-radio-group">
            <el-radio v-for="opt in advanceOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="预计金额">
          <el-input-number
            v-model="advanceForm.expected_amount"
            :min="0"
            :precision="2"
            :step="1000"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item v-if="advanceForm.target_stage === 'closed_lost'" label="输单原因" prop="lost_reason">
          <el-input
            v-model="advanceForm.lost_reason"
            type="textarea"
            :rows="2"
            placeholder="请输入输单原因（必填）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="advanceVisible = false">取消</el-button>
        <el-button type="primary" @click="handleAdvanceSubmit" :loading="advanceLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 快捷输单对话框：原因一键点选，补充说明选填 -->
    <el-dialog v-model="lostVisible" title="关闭商机（输单）" width="480px" destroy-on-close>
      <div class="advance-current">
        商机：<b>{{ lostForm.name }}</b>
      </div>
      <div class="lost-label">请选择输单原因（点选一项即可）：</div>
      <el-radio-group v-model="lostForm.reason" class="lost-preset-group">
        <el-radio-button v-for="r in LOST_PRESETS" :key="r" :value="r">{{ r }}</el-radio-button>
      </el-radio-group>
      <el-input
        v-model="lostForm.extra"
        placeholder="补充说明（选填）"
        maxlength="200"
        clearable
        style="margin-top: 14px"
      />
      <template #footer>
        <el-button @click="lostVisible = false">取消</el-button>
        <el-button type="danger" :disabled="!lostForm.reason" :loading="lostLoading" @click="handleConfirmLost">
          确认输单
        </el-button>
      </template>
    </el-dialog>

    <!-- 销售漏斗对话框 -->
    <el-dialog v-model="showFunnel" title="销售漏斗" width="800px" destroy-on-close>
      <div ref="funnelChart" class="funnel-chart"></div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getOpportunityList,
  createOpportunity,
  updateOpportunity,
  deleteOpportunity,
  getSalesFunnel
} from '@/api/opportunity'
import { advanceOpportunity, convertOpportunityToContract } from '@/api/contract'
import { getCustomerList } from '@/api/customer'

const router = useRouter()

// 精简业务阶段选项（默认赢率：30 / 60 / 100 / 0）
const STAGE_OPTIONS = [
  { label: '需求发现', value: 'lead', probability: 30 },
  { label: '方案沟通', value: 'proposal', probability: 60 },
  { label: '赢单', value: 'closed_won', probability: 100 },
  { label: '输单', value: 'closed_lost', probability: 0 }
]
const STAGE_PROBABILITY_MAP = { lead: 30, proposal: 60, closed_won: 100, closed_lost: 0 }

// 阶段中文映射（兼容历史 qualified / negotiation 数据）
const STAGE_TEXT_MAP = {
  lead: '需求发现',
  proposal: '方案沟通',
  closed_won: '赢单',
  closed_lost: '输单',
  qualified: '需求跟进',
  negotiation: '方案沟通'
}
const STAGE_TYPE_MAP = {
  lead: 'info',
  proposal: 'primary',
  closed_won: 'success',
  closed_lost: 'danger',
  qualified: 'info',
  negotiation: 'primary'
}

const isClosedStage = (stage) => stage === 'closed_won' || stage === 'closed_lost'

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
  win_probability: 30,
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

// 推进弹窗状态
const advanceVisible = ref(false)
const advanceLoading = ref(false)
const advanceFormRef = ref(null)
const advanceCurrentStage = ref('lead')
const advanceForm = reactive({
  id: null,
  name: '',
  target_stage: '',
  expected_amount: 0,
  lost_reason: ''
})
const validateLostReason = (rule, value, callback) => {
  if (advanceForm.target_stage === 'closed_lost' && !String(value || '').trim()) {
    callback(new Error('请输入输单原因'))
  } else {
    callback()
  }
}
const advanceRules = {
  target_stage: [{ required: true, message: '请选择下一步动作', trigger: 'change' }],
  lost_reason: [{ validator: validateLostReason, trigger: 'blur' }]
}

// 根据当前阶段动态给出下一步选项
const advanceOptions = computed(() => {
  const s = advanceCurrentStage.value
  if (s === 'lead' || s === 'qualified') {
    return [
      { label: '进入方案沟通', value: 'proposal' },
      { label: '直接赢单', value: 'closed_won' },
      { label: '输单/关闭', value: 'closed_lost' }
    ]
  }
  // proposal 及历史 negotiation 阶段直接赢单或输单
  return [
    { label: '赢单', value: 'closed_won' },
    { label: '输单', value: 'closed_lost' }
  ]
})

// 转合同按钮 loading 行 ID
const convertingId = ref(null)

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
    tableData.value = res.items || []
    pagination.total = res.total || 0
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
    customerList.value = res.items || []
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
  searchForm.keyword = ''
  searchForm.stage = ''
  handleSearch()
}

// 新增
const handleAdd = () => {
  dialogTitle.value = '新增机会'
  Object.assign(formData, {
    id: null,
    name: '',
    customer_id: null,
    stage: 'lead',
    expected_amount: 0,
    expected_close_date: null,
    win_probability: STAGE_PROBABILITY_MAP.lead,
    description: ''
  })
  dialogVisible.value = true
  fetchCustomers()
}

// 编辑
const handleEdit = async (row) => {
  dialogTitle.value = '编辑机会'
  // 历史旧阶段归一映射到精简下拉选项，避免下拉框显示英文原值
  const stageMap = { qualified: 'lead', negotiation: 'proposal' }
  const stage = stageMap[row.stage] || row.stage || 'lead'
  Object.assign(formData, {
    id: row.id,
    name: row.name || '',
    customer_id: row.customer?.id || row.customer_id || null,
    stage,
    expected_amount: Number(row.expected_amount || 0),
    expected_close_date: row.expected_close_date ? String(row.expected_close_date).slice(0, 10) : null,
    win_probability: Number(row.win_probability ?? (STAGE_PROBABILITY_MAP[stage] ?? 30)),
    description: row.description || ''
  })
  dialogVisible.value = true
  await fetchCustomers()
  // 确保当前客户在下拉选项中可正常回显名称
  if (formData.customer_id && row.customer?.name && !customerList.value.some(c => c.id === formData.customer_id)) {
    customerList.value.push({ id: formData.customer_id, name: row.customer.name })
  }
}

// 新建/编辑切换阶段时同步默认赢单概率
const handleFormStageChange = (stage) => {
  if (STAGE_PROBABILITY_MAP[stage] !== undefined) {
    formData.win_probability = STAGE_PROBABILITY_MAP[stage]
  }
}

// 打开极简推进弹窗
const handleAdvance = (row) => {
  advanceCurrentStage.value = row.stage
  Object.assign(advanceForm, {
    id: row.id,
    name: row.name || '',
    target_stage: advanceOptions.value[0]?.value || '',
    expected_amount: Number(row.expected_amount || 0),
    lost_reason: ''
  })
  advanceVisible.value = true
}

// 提交推进
const handleAdvanceSubmit = async () => {
  try {
    await advanceFormRef.value.validate()
  } catch {
    return
  }
  advanceLoading.value = true
  try {
    const payload = {
      target_stage: advanceForm.target_stage || null,
      expected_amount: advanceForm.expected_amount ?? null
    }
    if (advanceForm.target_stage === 'closed_lost') {
      payload.lost_reason = advanceForm.lost_reason.trim()
    }
    await advanceOpportunity(advanceForm.id, payload)
    ElMessage.success(advanceForm.target_stage === 'closed_won' ? '已赢单' : advanceForm.target_stage === 'closed_lost' ? '已标记输单' : '推进成功')
    advanceVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    advanceLoading.value = false
  }
}

// 快捷输单：常用原因点选 + 可选补充说明，直接调用推进接口标记 closed_lost
const LOST_PRESETS = ['价格偏高', '无实际需求', '已选其他服务商', '客户失联', '重复/无效商机', '其他']
const lostVisible = ref(false)
const lostLoading = ref(false)
const lostForm = reactive({
  id: null,
  name: '',
  reason: '',
  extra: ''
})

const handleQuickLost = (row) => {
  Object.assign(lostForm, {
    id: row.id,
    name: row.name || '',
    reason: '',
    extra: ''
  })
  lostVisible.value = true
}

const handleConfirmLost = async () => {
  const baseReason = String(lostForm.reason || '').trim()
  if (!baseReason) {
    ElMessage.warning('请先选择输单原因')
    return
  }
  const extra = String(lostForm.extra || '').trim()
  const fullReason = extra ? `${baseReason}：${extra}` : baseReason
  lostLoading.value = true
  try {
    await advanceOpportunity(lostForm.id, {
      target_stage: 'closed_lost',
      lost_reason: fullReason
    })
    ElMessage.success('已标记输单，原因已记录')
    lostVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    lostLoading.value = false
  }
}

// 商机转合同：确认后自动生成合同并跳转合同订单页
const handleConvertContract = async (row) => {
  try {
    await ElMessageBox.confirm(
      `将按该商机的预计金额（${formatMoney(row.expected_amount)}）生成合同「${row.name}」，并将该商机标记为赢单。是否继续？`,
      '商机转合同',
      { type: 'warning', confirmButtonText: '确认转合同', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  convertingId.value = row.id
  try {
    const res = await convertOpportunityToContract(row.id, {})
    ElMessage.success(res?.name ? `合同已生成：${res.name}` : '合同已生成')
    router.push('/contracts')
  } catch (error) {
    console.error(error)
  } finally {
    convertingId.value = null
  }
}

// 提交
const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  submitLoading.value = true
  try {
    const payload = {
      name: formData.name,
      customer_id: formData.customer_id,
      stage: formData.stage,
      expected_amount: formData.expected_amount ?? 0,
      expected_close_date: formData.expected_close_date || null,
      win_probability: formData.win_probability,
      description: formData.description || ''
    }
    if (formData.id) {
      await updateOpportunity(formData.id, payload)
      ElMessage.success('更新成功')
    } else {
      await createOpportunity(payload)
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
    if (error !== 'cancel' && error !== 'close') {
      console.error(error)
    }
  }
}

// 分页
const handleSizeChange = (size) => {
  pagination.page_size = size
  pagination.page = 1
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

  if (funnelChartInstance) {
    funnelChartInstance.dispose()
  }
  funnelChartInstance = echarts.init(funnelChart.value)
  funnelChartInstance.setOption({
    tooltip: { trigger: 'item' },
    series: [{ type: 'funnel', left: '10%', top: 40, bottom: 40, width: '80%', data: [] }]
  })

  try {
    const res = await getSalesFunnel()
    const funnelData = (res?.funnel || []).map(item => ({
      name: STAGE_TEXT_MAP[item.stage] || item.name || STAGE_TEXT_MAP[item.name] || item.name,
      value: item.count
    }))

    funnelChartInstance?.setOption({
      tooltip: { trigger: 'item' },
      series: [{
        type: 'funnel',
        left: '10%',
        top: 40,
        bottom: 40,
        width: '80%',
        min: 0,
        max: Math.max(...funnelData.map(d => d.value), 0) || 100,
        minSize: '20%',
        maxSize: '100%',
        sort: 'descending',
        gap: 2,
        label: { show: true, position: 'inside', formatter: '{b}: {c}' },
        data: funnelData
      }]
    })
  } catch (error) {
    console.error(error)
  }
}

const disposeFunnelChart = () => {
  if (funnelChartInstance) {
    funnelChartInstance.dispose()
    funnelChartInstance = null
  }
}

// 工具函数
const getStageType = (stage) => STAGE_TYPE_MAP[stage] || 'info'
const getStageText = (stage) => STAGE_TEXT_MAP[stage] || stage || '-'

const formatMoney = (value) => {
  if (!value) return '¥0'
  return '¥' + parseFloat(value).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })
}

const formatDate = (date) => {
  if (!date) return '-'
  return String(date).slice(0, 10)
}

onMounted(() => {
  fetchData()
})

onUnmounted(() => {
  disposeFunnelChart()
})

// 监听漏斗对话框
watch(showFunnel, (val) => {
  if (val) {
    initFunnelChart()
  } else {
    disposeFunnelChart()
  }
})
</script>

<style scoped>
.opportunity-list {
  padding: 0;
}

.search-card {
  margin-bottom: 20px;
}

.table-card {
  margin-bottom: 20px;
}

.table-header {
  margin-bottom: 20px;
  justify-content: flex-start;
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}

.funnel-chart {
  height: 400px;
}

.advance-current {
  font-size: 13px;
  color: #606266;
  margin-bottom: 14px;
  padding: 8px 12px;
  background: #f5f7fa;
  border-radius: 4px;
}

.advance-radio-group {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.lost-reason {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
  max-width: 108px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lost-label {
  font-size: 13px;
  color: #606266;
  margin-bottom: 10px;
}

.lost-preset-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.lost-preset-group :deep(.el-radio-button__inner) {
  border-radius: 4px;
  border-left: 1px solid #dcdfe6;
}
</style>
