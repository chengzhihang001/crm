<template>
  <div class="contract-list list-page-container">
    <!-- 筛选卡片 -->
    <el-card class="search-card" shadow="never">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input
            v-model="searchForm.keyword"
            placeholder="合同名称/编号/客户"
            clearable
            style="width: 200px"
            @keyup.enter="handleSearch"
          />
        </el-form-item>
        <el-form-item label="合同类型">
          <el-select v-model="searchForm.type" placeholder="全部类型" filterable clearable style="width: 170px">
            <el-option v-for="t in TYPE_OPTIONS" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="合同状态">
          <el-select v-model="searchForm.status" placeholder="全部状态" clearable style="width: 140px">
            <el-option v-for="opt in STATUS_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="审批状态">
          <el-select v-model="searchForm.approval_status" placeholder="全部状态" clearable style="width: 140px">
            <el-option v-for="opt in APPROVAL_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="签订日期">
          <el-date-picker
            v-model="signDateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 240px"
          />
        </el-form-item>
        <el-form-item label-width="0">
          <el-button type="primary" @click="handleSearch">
            <el-icon><Search /></el-icon>搜索
          </el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 表格卡片 -->
    <el-card class="table-card" shadow="never">
      <div class="table-header">
        <span class="table-header-title">合同列表</span>
        <el-button type="primary" @click="handleAdd">
          <el-icon><Plus /></el-icon>新建合同
        </el-button>
      </div>

      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="contract_no" label="合同编号" width="150" show-overflow-tooltip />
        <el-table-column prop="name" label="合同名称" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <el-button link type="primary" class="contract-name-btn" @click="handleEdit(row)">
              {{ row.name || '-' }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column label="客户" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.customer?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="type" label="类型" width="120" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.type || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="amount" label="合同金额" width="130" align="right">
          <template #default="{ row }">
            {{ formatMoney(row.amount) }}
          </template>
        </el-table-column>
        <el-table-column prop="paid_amount" label="已回款" width="130" align="right">
          <template #default="{ row }">
            {{ formatMoney(row.paid_amount) }}
          </template>
        </el-table-column>
        <el-table-column prop="sign_date" label="签订日期" width="110">
          <template #default="{ row }">
            {{ formatDate(row.sign_date) }}
          </template>
        </el-table-column>
        <el-table-column prop="end_date" label="合同截止日" width="120">
          <template #default="{ row }">
            <el-tooltip :content="`开始日期：${formatDate(row.start_date)}`" placement="top">
              <span>{{ formatDate(row.end_date) }}</span>
            </el-tooltip>
          </template>
        </el-table-column>
        <el-table-column prop="owner_name" label="负责人" width="100" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.owner_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="approval_status" label="审批状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getApprovalType(row.approval_status)" size="small">
              {{ getApprovalText(row.approval_status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="合同状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)" size="small">
              {{ getStatusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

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

    <!-- 新建/编辑合同对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="600px" destroy-on-close>
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="100px">
        <el-form-item label="客户" prop="customer_id">
          <el-select
            v-model="formData.customer_id"
            placeholder="输入客户名称搜索"
            filterable
            remote
            clearable
            :remote-method="searchCustomers"
            :loading="customerLoading"
            :disabled="!!formData.id"
            style="width: 100%"
          >
            <el-option v-for="c in customerOptions" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="合同名称" prop="name">
          <el-input v-model="formData.name" placeholder="留空自动生成：客户简称-第N份合同" clearable />
        </el-form-item>
        <el-form-item label="合同类型" prop="type">
          <el-select v-model="formData.type" filterable allow-create default-first-option placeholder="请选择合同类型" style="width: 100%">
            <el-option v-for="t in TYPE_OPTIONS" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="合同金额" prop="amount">
          <el-input-number
            v-model="formData.amount"
            :min="0"
            :precision="2"
            :step="1000"
            controls-position="right"
            placeholder="请输入合同金额"
            style="width: 100%"
          />
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="签订日期" prop="sign_date" label-width="80px">
              <el-date-picker
                v-model="formData.sign_date"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="选择签订日期"
                style="width: 100%"
                @change="handleSignDateChange"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="开始日期" prop="start_date" label-width="80px">
              <el-date-picker
                v-model="formData.start_date"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="选择开始日期"
                style="width: 100%"
                @change="handleStartDateChange"
              />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="截止日期" prop="end_date" label-width="80px">
              <el-date-picker
                v-model="formData.end_date"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="选择截止日期"
                style="width: 100%"
                @change="handleEndDateChange"
              />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="审批状态" prop="approval_status" label-width="80px">
              <el-select v-model="formData.approval_status" style="width: 100%">
                <el-option label="已通过" value="approved" />
                <el-option label="待审批" value="pending" />
                <el-option label="已驳回" value="rejected" />
                <el-option label="无需审批" value="none" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="合同状态" prop="status" label-width="80px">
              <el-select v-model="formData.status" style="width: 100%">
                <el-option v-for="opt in STATUS_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="备注" prop="description">
          <el-input v-model="formData.description" type="textarea" :rows="2" placeholder="请输入备注说明" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getContractList,
  createContract,
  updateContract,
  deleteContract
} from '@/api/contract'
import { getCustomerList } from '@/api/customer'

// 合同类型与状态字典
const TYPE_OPTIONS = ['服务合同', '年度法务咨询', '专项法律服务']
const STATUS_OPTIONS = [
  { label: '生效中', value: 'active' },
  { label: '草稿', value: 'draft' },
  { label: '已完成', value: 'completed' },
  { label: '已终止', value: 'terminated' }
]
const APPROVAL_OPTIONS = [
  { label: '已通过', value: 'approved' },
  { label: '待审批', value: 'pending' },
  { label: '已驳回', value: 'rejected' },
  { label: '无需审批', value: 'none' }
]

const STATUS_TEXT_MAP = Object.fromEntries(STATUS_OPTIONS.map(o => [o.value, o.label]))
const STATUS_TYPE_MAP = { active: 'success', draft: 'info', completed: 'primary', terminated: 'danger' }
const APPROVAL_TEXT_MAP = Object.fromEntries(APPROVAL_OPTIONS.map(o => [o.value, o.label]))
const APPROVAL_TYPE_MAP = { approved: 'success', pending: 'warning', rejected: 'danger', none: 'info' }

// 本地日期格式化（避免 toISOString 时区偏移导致日期差一天）
const formatLocalDate = (date) => {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}
const todayStr = () => formatLocalDate(new Date())
const yearEndOf = (dateStr) => `${String(dateStr || todayStr()).slice(0, 4)}-12-31`

// 搜索条件
const searchForm = reactive({
  keyword: '',
  type: '',
  status: '',
  approval_status: ''
})
const signDateRange = ref(null)

const tableData = ref([])
const loading = ref(false)
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0
})

// 新建/编辑弹窗
const dialogVisible = ref(false)
const dialogTitle = ref('新建合同')
const formRef = ref(null)
const submitLoading = ref(false)
const startDateManual = ref(false)
const endDateManual = ref(false)

const defaultForm = () => {
  const today = todayStr()
  return {
    id: null,
    customer_id: null,
    name: '',
    type: '服务合同',
    amount: 0,
    sign_date: today,
    start_date: today,
    end_date: yearEndOf(today),
    status: 'active',
    approval_status: 'approved',
    description: ''
  }
}
const formData = reactive(defaultForm())

const validateAmount = (rule, value, callback) => {
  if (value === null || value === undefined || value === '') {
    callback(new Error('请输入合同金额'))
  } else if (Number(value) < 0) {
    callback(new Error('合同金额不能小于 0'))
  } else {
    callback()
  }
}

const formRules = {
  customer_id: [{ required: true, message: '请选择客户', trigger: 'change' }],
  amount: [{ required: true, validator: validateAmount, trigger: 'blur' }]
}

// 客户远程搜索
const customerOptions = ref([])
const customerLoading = ref(false)

const searchCustomers = async (keyword = '') => {
  customerLoading.value = true
  try {
    const params = { page: 1, page_size: 20 }
    if (keyword && keyword.trim()) params.keyword = keyword.trim()
    const res = await getCustomerList(params)
    const items = Array.isArray(res?.items) ? [...res.items] : []
    // 保留当前已选客户，避免远程搜索结果刷新后下拉标签丢失
    const selected = customerOptions.value.find(c => c.id === formData.customer_id)
    if (selected && !items.some(i => i.id === selected.id)) {
      items.unshift(selected)
    }
    customerOptions.value = items
  } catch (error) {
    console.error(error)
  } finally {
    customerLoading.value = false
  }
}

// 日期联动：未手工改过开始/截止日期时随签订日期自动填充
const handleSignDateChange = (val) => {
  if (!val) return
  if (!startDateManual.value) formData.start_date = val
  if (!endDateManual.value) formData.end_date = yearEndOf(val)
}
const handleStartDateChange = () => {
  startDateManual.value = true
}
const handleEndDateChange = () => {
  endDateManual.value = true
}

// 获取合同列表
const fetchData = async () => {
  loading.value = true
  try {
    const params = {
      page: pagination.page,
      page_size: pagination.page_size
    }
    if (searchForm.keyword) params.keyword = searchForm.keyword
    if (searchForm.type) params.type = searchForm.type
    if (searchForm.status) params.status = searchForm.status
    if (searchForm.approval_status) params.approval_status = searchForm.approval_status
    if (signDateRange.value && signDateRange.value.length === 2) {
      params.sign_date_start = signDateRange.value[0]
      params.sign_date_end = signDateRange.value[1]
    }
    const res = await getContractList(params)
    tableData.value = res?.items || []
    pagination.total = res?.total || 0
  } catch (error) {
    console.error(error)
  } finally {
    loading.value = false
  }
}

const handleSearch = () => {
  pagination.page = 1
  fetchData()
}

const handleReset = () => {
  Object.assign(searchForm, { keyword: '', type: '', status: '', approval_status: '' })
  signDateRange.value = null
  handleSearch()
}

// 新建
const handleAdd = () => {
  dialogTitle.value = '新建合同'
  Object.assign(formData, defaultForm())
  startDateManual.value = false
  endDateManual.value = false
  customerOptions.value = []
  dialogVisible.value = true
  searchCustomers('')
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑合同'
  const signDate = row.sign_date ? String(row.sign_date).slice(0, 10) : todayStr()
  Object.assign(formData, {
    id: row.id,
    customer_id: row.customer?.id || row.customer_id || null,
    name: row.name || '',
    type: row.type || '服务合同',
    amount: Number(row.amount ?? 0),
    sign_date: signDate,
    start_date: row.start_date ? String(row.start_date).slice(0, 10) : signDate,
    end_date: row.end_date ? String(row.end_date).slice(0, 10) : yearEndOf(signDate),
    status: row.status || 'active',
    approval_status: row.approval_status || 'approved',
    description: row.description || ''
  })
  // 编辑已有合同时保持其原起止日期，除非用户显式修改
  startDateManual.value = true
  endDateManual.value = true
  customerOptions.value = row.customer?.id ? [{ id: row.customer.id, name: row.customer.name }] : []
  dialogVisible.value = true
}

// 提交保存
const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitLoading.value = true
  try {
    const payload = {
      customer_id: formData.customer_id,
      amount: Number(formData.amount ?? 0),
      status: formData.status,
      approval_status: formData.approval_status,
      description: formData.description || ''
    }
    const name = (formData.name || '').trim()
    if (name) payload.name = name
    if (formData.type) payload.type = formData.type
    if (formData.sign_date) payload.sign_date = formData.sign_date
    if (formData.start_date) payload.start_date = formData.start_date
    if (formData.end_date) payload.end_date = formData.end_date

    if (formData.id) {
      await updateContract(formData.id, payload)
      ElMessage.success('合同已更新')
    } else {
      await createContract(payload)
      ElMessage.success('合同已创建')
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
    await ElMessageBox.confirm(`确定要删除合同「${row.name || row.contract_no}」吗？`, '删除确认', { type: 'warning' })
    await deleteContract(row.id)
    ElMessage.success('删除成功')
    // 删除后若当前页无数据且非第一页，回退一页
    if (tableData.value.length === 1 && pagination.page > 1) pagination.page -= 1
    fetchData()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') {
      console.error(error)
    }
  }
}

const handleSizeChange = (size) => {
  pagination.page_size = size
  pagination.page = 1
  fetchData()
}

const handlePageChange = (page) => {
  pagination.page = page
  fetchData()
}

// 展示格式化工具
const formatMoney = (value) => {
  const n = Number(value || 0)
  const safe = Number.isFinite(n) ? n : 0
  return '¥' + safe.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
const formatDate = (value) => (value ? String(value).slice(0, 10) : '-')
const getStatusText = (s) => STATUS_TEXT_MAP[s] || s || '-'
const getStatusType = (s) => STATUS_TYPE_MAP[s] || 'info'
const getApprovalText = (s) => APPROVAL_TEXT_MAP[s] || s || '-'
const getApprovalType = (s) => APPROVAL_TYPE_MAP[s] || 'info'

onMounted(() => {
  fetchData()
})
</script>

<style scoped>
.contract-list {
  padding: 0;
}

.table-header {
  margin-bottom: 16px;
}

.contract-name-btn {
  padding: 0;
  height: auto;
  font-weight: 400;
  vertical-align: middle;
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
</style>
