<template>
  <div class="payment-list">
    <!-- 统计卡片 -->
    <el-row :gutter="20" class="statistics-row">
      <el-col :span="8">
        <el-card class="stat-card">
          <div class="stat-value" style="color: #409EFF;">{{ formatMoney(statistics.total_amount) }}</div>
          <div class="stat-label">收款总额</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card class="stat-card">
          <div class="stat-value" style="color: #67C23A;">{{ formatMoney(statistics.confirmed_amount) }}</div>
          <div class="stat-label">已确认金额</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card class="stat-card">
          <div class="stat-value" style="color: #E6A23C;">{{ formatMoney(statistics.pending_amount) }}</div>
          <div class="stat-label">待确认金额</div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="收款单号/流水号" clearable />
        </el-form-item>
        <el-form-item label="客户">
          <el-select v-model="searchForm.customer_id" placeholder="请选择客户" clearable filterable>
            <el-option
              v-for="customer in customerList"
              :key="customer.id"
              :label="customer.name"
              :value="customer.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="收款类型">
          <el-select v-model="searchForm.payment_type" placeholder="请选择" clearable>
            <el-option label="定金" value="deposit" />
            <el-option label="预付款" value="advance" />
            <el-option label="进度款" value="progress" />
            <el-option label="尾款" value="final" />
            <el-option label="完成款" value="completion" />
            <el-option label="分成款" value="share" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="核对状态">
          <el-select v-model="searchForm.reconciliation_status" placeholder="请选择" clearable>
            <el-option label="待核对" value="pending" />
            <el-option label="已确认" value="confirmed" />
            <el-option label="已驳回" value="rejected" />
          </el-select>
        </el-form-item>
        <el-form-item label="日期范围">
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
          />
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
          <el-icon><Plus /></el-icon>新增收款
        </el-button>
        <el-button :loading="exporting" @click="handleExport">
          <el-icon><Download /></el-icon>导出
        </el-button>
      </div>

      <!-- 数据表格 -->
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="payment_no" label="收款单号" width="140" />
        <el-table-column prop="payment_date" label="收款日期" width="120">
          <template #default="{ row }">
            {{ formatDate(row.payment_date) }}
          </template>
        </el-table-column>
        <el-table-column prop="customer" label="客户" min-width="150">
          <template #default="{ row }">
            {{ row.customer?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="contract" label="合同" min-width="150">
          <template #default="{ row }">
            {{ row.contract?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="payment_type" label="类型" width="100">
          <template #default="{ row }">
            <el-tag>{{ getPaymentTypeText(row.payment_type) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="amount" label="金额" width="120">
          <template #default="{ row }">
            <strong style="color: #67C23A;">{{ formatMoney(row.amount) }}</strong>
          </template>
        </el-table-column>
        <el-table-column prop="payment_method" label="支付方式" width="100">
          <template #default="{ row }">
            {{ getPaymentMethodText(row.payment_method) }}
          </template>
        </el-table-column>
        <el-table-column prop="reconciliation_status" label="核对状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getReconcileStatusType(row.reconciliation_status)">
              {{ getReconcileStatusText(row.reconciliation_status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="reconciled_by" label="核对人" width="100">
          <template #default="{ row }">
            {{ row.reconciled_by?.real_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleView(row)">查看</el-button>
            <el-button type="primary" link @click="handleEdit(row)" :disabled="row.reconciliation_status === 'confirmed'">编辑</el-button>
            <el-button type="success" link @click="handleReconcile(row)" v-if="row.reconciliation_status === 'pending'">核对</el-button>
            <el-button type="danger" link @click="handleDelete(row)" :disabled="row.reconciliation_status === 'confirmed'">删除</el-button>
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
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="700px" destroy-on-close>
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="100px">
        <el-row :gutter="20">
          <el-col :span="12">
            <el-form-item label="客户" prop="customer_id">
              <el-select v-model="formData.customer_id" placeholder="请选择客户" filterable @change="handleCustomerChange">
                <el-option
                  v-for="customer in customerList"
                  :key="customer.id"
                  :label="customer.name"
                  :value="customer.id"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="合同" prop="contract_id">
              <el-select v-model="formData.contract_id" placeholder="请选择合同" filterable>
                <el-option
                  v-for="contract in contractList"
                  :key="contract.id"
                  :label="contract.name"
                  :value="contract.id"
                />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="20">
          <el-col :span="12">
            <el-form-item label="收款日期" prop="payment_date">
              <el-date-picker v-model="formData.payment_date" type="date" placeholder="选择日期" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="收款类型" prop="payment_type">
              <el-select v-model="formData.payment_type" placeholder="请选择">
                <el-option label="定金" value="deposit" />
                <el-option label="预付款" value="advance" />
                <el-option label="进度款" value="progress" />
                <el-option label="尾款" value="final" />
                <el-option label="完成款" value="completion" />
                <el-option label="分成款" value="share" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="20">
          <el-col :span="12">
            <el-form-item label="收款金额" prop="amount">
              <el-input-number v-model="formData.amount" :min="0" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="支付方式">
              <el-select v-model="formData.payment_method" placeholder="请选择" clearable>
                <el-option label="银行转账" value="bank_transfer" />
                <el-option label="支付宝" value="alipay" />
                <el-option label="微信" value="wechat" />
                <el-option label="现金" value="cash" />
                <el-option label="支票" value="check" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="20">
          <el-col :span="12">
            <el-form-item label="交易流水号">
              <el-input v-model="formData.transaction_no" placeholder="请输入交易流水号" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="发票号码">
              <el-input v-model="formData.invoice_no" placeholder="请输入发票号码" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" :rows="3" placeholder="请输入备注" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit" :loading="submitLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 核对对话框 -->
    <el-dialog v-model="reconcileVisible" title="收款核对" width="400px">
      <el-form label-width="100px">
        <el-form-item label="核对结果">
          <el-radio-group v-model="reconcileData.status">
            <el-radio label="confirmed">确认</el-radio>
            <el-radio label="rejected">驳回</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="核对备注">
          <el-input v-model="reconcileData.reconciliation_remark" type="textarea" placeholder="请输入核对备注" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reconcileVisible = false">取消</el-button>
        <el-button type="primary" @click="handleReconcileSubmit" :loading="reconcileLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getPaymentList, createPayment, updatePayment, deletePayment, reconcilePayment, exportPayments } from '@/api/payment'
import { downloadExcel } from '@/utils/download'
import { getCustomerList } from '@/api/customer'
import { getContractList } from '@/api/opportunity'

// 统计数据
const statistics = reactive({
  total_amount: 0,
  confirmed_amount: 0,
  pending_amount: 0
})

// 搜索表单
const searchForm = reactive({
  keyword: '',
  customer_id: null,
  payment_type: '',
  reconciliation_status: ''
})
const dateRange = ref([])

// 表格数据
const tableData = ref([])
const loading = ref(false)
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0
})

// 客户和合同列表
const customerList = ref([])
const contractList = ref([])

// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('新增收款')
const formRef = ref(null)
const formData = reactive({
  id: null,
  customer_id: null,
  contract_id: null,
  payment_date: new Date(),
  payment_type: '',
  amount: 0,
  payment_method: '',
  transaction_no: '',
  invoice_no: '',
  remark: ''
})
const formRules = {
  customer_id: [{ required: true, message: '请选择客户', trigger: 'change' }],
  contract_id: [{ required: true, message: '请选择合同', trigger: 'change' }],
  payment_date: [{ required: true, message: '请选择收款日期', trigger: 'change' }],
  payment_type: [{ required: true, message: '请选择收款类型', trigger: 'change' }],
  amount: [{ required: true, message: '请输入收款金额', trigger: 'blur' }]
}
const submitLoading = ref(false)

// 核对对话框
const reconcileVisible = ref(false)
const reconcileData = reactive({
  payment_id: null,
  status: 'confirmed',
  reconciliation_remark: ''
})
const reconcileLoading = ref(false)

// 获取收款列表
const fetchData = async () => {
  loading.value = true
  try {
    const params = {
      ...searchForm,
      page: pagination.page,
      page_size: pagination.page_size
    }
    if (dateRange.value && dateRange.value.length === 2) {
      params.start_date = dateRange.value[0]
      params.end_date = dateRange.value[1]
    }
    const res = await getPaymentList(params)
    tableData.value = res.items
    pagination.total = res.total
    if (res.statistics) {
      Object.assign(statistics, res.statistics)
    }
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

// 获取合同列表
const fetchContracts = async (customerId = null) => {
  try {
    const params = { page_size: 1000 }
    if (customerId) {
      params.customer_id = customerId
    }
    const res = await getContractList(params)
    contractList.value = res.items
  } catch (error) {
    console.error(error)
  }
}

// 客户变更时更新合同列表
const handleCustomerChange = (customerId) => {
  formData.contract_id = null
  fetchContracts(customerId)
}

// 搜索
const handleSearch = () => {
  pagination.page = 1
  fetchData()
}

// 重置
const handleReset = () => {
  Object.keys(searchForm).forEach(key => {
    searchForm[key] = key === 'customer_id' ? null : ''
  })
  dateRange.value = []
  handleSearch()
}

// 新增
const handleAdd = () => {
  dialogTitle.value = '新增收款'
  Object.keys(formData).forEach(key => {
    formData[key] = key === 'payment_date' ? new Date() : key === 'amount' ? 0 : null
  })
  formData.id = null
  dialogVisible.value = true
  fetchCustomers()
  fetchContracts()
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑收款'
  Object.assign(formData, row)
  dialogVisible.value = true
  fetchCustomers()
  fetchContracts(row.customer?.id)
}

// 查看
const handleView = (row) => {
  // TODO: 跳转到详情页或显示详情对话框
  ElMessage.info('查看功能开发中')
}

// 提交
const handleSubmit = async () => {
  const valid = await formRef.value.validate()
  if (!valid) return

  submitLoading.value = true
  try {
    if (formData.id) {
      await updatePayment(formData.id, formData)
      ElMessage.success('更新成功')
    } else {
      await createPayment(formData)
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

// 核对
const handleReconcile = (row) => {
  reconcileData.payment_id = row.id
  reconcileData.status = 'confirmed'
  reconcileData.reconciliation_remark = ''
  reconcileVisible.value = true
}

// 提交核对
const handleReconcileSubmit = async () => {
  reconcileLoading.value = true
  try {
    await reconcilePayment(reconcileData.payment_id, {
      status: reconcileData.status,
      reconciliation_remark: reconcileData.reconciliation_remark
    })
    ElMessage.success('核对成功')
    reconcileVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    reconcileLoading.value = false
  }
}

// 删除
const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该收款记录吗？', '提示', { type: 'warning' })
    await deletePayment(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

// 导出（沿用当前筛选与数据范围，后端生成 xlsx）
const exporting = ref(false)
const handleExport = async () => {
  if (exporting.value) return
  exporting.value = true
  try {
    await downloadExcel(exportPayments({ ...searchForm }), '收款列表')
  } finally {
    exporting.value = false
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

// 工具函数
const getPaymentTypeText = (type) => {
  const map = {
    deposit: '定金',
    advance: '预付款',
    progress: '进度款',
    final: '尾款',
    completion: '完成款',
    share: '分成款',
    other: '其他'
  }
  return map[type] || type
}

const getPaymentMethodText = (method) => {
  const map = {
    bank_transfer: '银行转账',
    alipay: '支付宝',
    wechat: '微信',
    cash: '现金',
    check: '支票'
  }
  return map[method] || method
}

const getReconcileStatusType = (status) => {
  const map = {
    pending: 'warning',
    confirmed: 'success',
    rejected: 'danger'
  }
  return map[status] || 'info'
}

const getReconcileStatusText = (status) => {
  const map = {
    pending: '待核对',
    confirmed: '已确认',
    rejected: '已驳回'
  }
  return map[status] || status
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
  fetchCustomers()
})
</script>

<style scoped>
.payment-list {
  padding: 20px;
}

.statistics-row {
  margin-bottom: 20px;
}

.stat-card {
  text-align: center;
  padding: 20px;
}

.stat-value {
  font-size: 28px;
  font-weight: bold;
  margin-bottom: 10px;
}

.stat-label {
  font-size: 14px;
  color: #909399;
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
</style>
