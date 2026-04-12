<template>
  <div class="service-list">
    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="服务名称" clearable />
        </el-form-item>
        <el-form-item label="服务类型">
          <el-select v-model="searchForm.type" placeholder="请选择" clearable>
            <el-option label="咨询服务" value="consulting" />
            <el-option label="实施服务" value="implementation" />
            <el-option label="培训服务" value="training" />
            <el-option label="运维服务" value="maintenance" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="searchForm.status" placeholder="请选择" clearable>
            <el-option label="待开始" value="pending" />
            <el-option label="进行中" value="processing" />
            <el-option label="已完成" value="completed" />
            <el-option label="已取消" value="cancelled" />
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
          <el-icon><Plus /></el-icon>新增服务
        </el-button>
      </div>

      <!-- 数据表格 -->
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="service_no" label="服务编号" width="120" />
        <el-table-column prop="name" label="服务名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="type" label="类型" width="100">
          <template #default="{ row }">
            <el-tag>{{ getTypeText(row.type) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="customer" label="客户" min-width="150">
          <template #default="{ row }">
            {{ row.customer?.name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" width="120">
          <template #default="{ row }">
            <el-progress :percentage="row.progress" :status="row.progress === 100 ? 'success' : ''" />
          </template>
        </el-table-column>
        <el-table-column prop="cost" label="费用" width="120">
          <template #default="{ row }">
            {{ formatMoney(row.cost) }}
          </template>
        </el-table-column>
        <el-table-column prop="paid_amount" label="已支付" width="120">
          <template #default="{ row }">
            {{ formatMoney(row.paid_amount) }}
          </template>
        </el-table-column>
        <el-table-column prop="owner" label="负责人" width="100">
          <template #default="{ row }">
            {{ row.owner?.real_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handleProgress(row)">进度</el-button>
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
        <el-form-item label="服务名称" prop="name">
          <el-input v-model="formData.name" placeholder="请输入服务名称" />
        </el-form-item>
        <el-form-item label="服务类型" prop="type">
          <el-select v-model="formData.type" placeholder="请选择">
            <el-option label="咨询服务" value="consulting" />
            <el-option label="实施服务" value="implementation" />
            <el-option label="培训服务" value="training" />
            <el-option label="运维服务" value="maintenance" />
          </el-select>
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
        <el-form-item label="服务费用">
          <el-input-number v-model="formData.cost" :min="0" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="开始日期">
          <el-date-picker v-model="formData.start_date" type="date" placeholder="选择日期" style="width: 100%" />
        </el-form-item>
        <el-form-item label="结束日期">
          <el-date-picker v-model="formData.end_date" type="date" placeholder="选择日期" style="width: 100%" />
        </el-form-item>
        <el-form-item label="服务描述">
          <el-input v-model="formData.description" type="textarea" placeholder="请输入服务描述" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit" :loading="submitLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 进度对话框 -->
    <el-dialog v-model="progressVisible" title="服务进度" width="700px">
      <div v-if="progressData" class="progress-content">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="服务编号">{{ progressData.service_no }}</el-descriptions-item>
          <el-descriptions-item label="服务名称">{{ progressData.service_name }}</el-descriptions-item>
          <el-descriptions-item label="客户">{{ progressData.customer?.name }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="getStatusType(progressData.status)">{{ getStatusText(progressData.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="整体进度" :span="2">
            <el-progress :percentage="progressData.overall_progress" />
          </el-descriptions-item>
        </el-descriptions>

        <h4 style="margin-top: 20px;">节点进度</h4>
        <el-timeline>
          <el-timeline-item
            v-for="(stage, index) in progressData.stages"
            :key="index"
            :type="stage.status === 'completed' ? 'success' : stage.status === 'processing' ? 'primary' : 'info'"
          >
            <div class="stage-item">
              <span class="stage-name">{{ stage.name }}</span>
              <el-tag :type="getStageStatusType(stage.status)" size="small">
                {{ getStageStatusText(stage.status) }}
              </el-tag>
            </div>
          </el-timeline-item>
        </el-timeline>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getServiceList, createService, updateService, deleteService, getServiceProgress } from '@/api/service'
import { getCustomerList } from '@/api/customer'

// 搜索表单
const searchForm = reactive({
  keyword: '',
  type: '',
  status: ''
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
const dialogTitle = ref('新增服务')
const formRef = ref(null)
const formData = reactive({
  id: null,
  name: '',
  type: '',
  customer_id: null,
  cost: 0,
  start_date: null,
  end_date: null,
  description: ''
})
const formRules = {
  name: [{ required: true, message: '请输入服务名称', trigger: 'blur' }],
  type: [{ required: true, message: '请选择服务类型', trigger: 'change' }],
  customer_id: [{ required: true, message: '请选择客户', trigger: 'change' }]
}
const submitLoading = ref(false)

// 客户列表
const customerList = ref([])

// 进度对话框
const progressVisible = ref(false)
const progressData = ref(null)

// 获取服务列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getServiceList({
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
  dialogTitle.value = '新增服务'
  Object.keys(formData).forEach(key => {
    formData[key] = key === 'cost' ? 0 : null
  })
  formData.id = null
  dialogVisible.value = true
  fetchCustomers()
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑服务'
  Object.assign(formData, row)
  dialogVisible.value = true
  fetchCustomers()
}

// 查看进度
const handleProgress = async (row) => {
  try {
    const res = await getServiceProgress(row.id)
    progressData.value = res.data
    progressVisible.value = true
  } catch (error) {
    console.error(error)
  }
}

// 提交
const handleSubmit = async () => {
  const valid = await formRef.value.validate()
  if (!valid) return

  submitLoading.value = true
  try {
    if (formData.id) {
      await updateService(formData.id, formData)
      ElMessage.success('更新成功')
    } else {
      await createService(formData)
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
    await ElMessageBox.confirm('确定要删除该服务吗？', '提示', { type: 'warning' })
    await deleteService(row.id)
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

// 工具函数
const getTypeText = (type) => {
  const map = {
    consulting: '咨询服务',
    implementation: '实施服务',
    training: '培训服务',
    maintenance: '运维服务'
  }
  return map[type] || type
}

const getStatusType = (status) => {
  const map = {
    pending: 'info',
    processing: 'warning',
    completed: 'success',
    cancelled: 'danger'
  }
  return map[status] || 'info'
}

const getStatusText = (status) => {
  const map = {
    pending: '待开始',
    processing: '进行中',
    completed: '已完成',
    cancelled: '已取消'
  }
  return map[status] || status
}

const getStageStatusType = (status) => {
  const map = {
    pending: 'info',
    processing: 'warning',
    completed: 'success'
  }
  return map[status] || 'info'
}

const getStageStatusText = (status) => {
  const map = {
    pending: '待开始',
    processing: '进行中',
    completed: '已完成'
  }
  return map[status] || status
}

const formatMoney = (value) => {
  if (!value) return '¥0'
  return '¥' + parseFloat(value).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })
}

onMounted(() => {
  fetchData()
})
</script>

<style scoped>
.service-list {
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

.progress-content {
  padding: 10px;
}

.stage-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.stage-name {
  font-weight: 500;
}
</style>
