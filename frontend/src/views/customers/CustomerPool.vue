<template>
  <div class="customer-pool">
    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="客户名称/联系人/电话" clearable />
        </el-form-item>
        <el-form-item label="客户类型">
          <el-select v-model="searchForm.type" placeholder="请选择" clearable>
            <el-option label="企业" value="enterprise" />
            <el-option label="个人" value="individual" />
          </el-select>
        </el-form-item>
        <el-form-item label="客户等级">
          <el-select v-model="searchForm.level" placeholder="请选择" clearable>
            <el-option label="A级" value="A" />
            <el-option label="B级" value="B" />
            <el-option label="C级" value="C" />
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

    <!-- 统计信息 -->
    <el-row :gutter="20" class="statistics-row">
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ statistics.total }}</div>
          <div class="stat-label">公海客户总数</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ statistics.enterprise }}</div>
          <div class="stat-label">企业客户</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ statistics.individual }}</div>
          <div class="stat-label">个人客户</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card">
          <div class="stat-value">{{ statistics.today }}</div>
          <div class="stat-label">今日新增</div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 数据表格 -->
    <el-card class="table-card">
      <div class="table-header">
        <el-button type="primary" @click="handleBatchClaim" :disabled="selectedCustomers.length === 0">
          <el-icon><Check /></el-icon>批量领取
        </el-button>
      </div>

      <el-table 
        :data="tableData" 
        v-loading="loading" 
        stripe
        @selection-change="handleSelectionChange"
      >
        <el-table-column type="selection" width="55" />
        <el-table-column prop="customer_no" label="客户编号" width="140" />
        <el-table-column prop="name" label="客户名称" min-width="150" />
        <el-table-column prop="type" label="类型" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.type === 'enterprise'" type="primary">企业</el-tag>
            <el-tag v-else type="success">个人</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="level" label="等级" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.level" size="small" :type="getLevelType(row.level)">{{ row.level }}级</el-tag>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column prop="contact_name" label="联系人" width="120" />
        <el-table-column prop="contact_phone" label="联系电话" width="140" />
        <el-table-column prop="source" label="来源" width="120">
          <template #default="{ row }">{{ sourceText(row.source) }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="入池时间" width="160">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleClaim(row)">领取</el-button>
            <el-button type="primary" link @click="handleView(row)">查看</el-button>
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
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCustomerList, claimCustomer } from '@/api/customer'

const router = useRouter()

// 统计数据
const statistics = reactive({
  total: 0,
  enterprise: 0,
  individual: 0,
  today: 0
})

// 搜索表单
const searchForm = reactive({
  keyword: '',
  type: '',
  level: ''
})

// 表格数据
const tableData = ref([])
const loading = ref(false)
const selectedCustomers = ref([])
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0
})

// 获取公海客户列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getCustomerList({
      ...searchForm,
      is_in_pool: 1, // 只查询公海池客户
      page: pagination.page,
      page_size: pagination.page_size
    })
    tableData.value = res.items || []
    pagination.total = res.total || 0
    
    // 更新统计
    updateStatistics(res.items || [])
  } catch (error) {
    console.error(error)
    ElMessage.error('获取数据失败')
  } finally {
    loading.value = false
  }
}

// 更新统计
const updateStatistics = (items) => {
  statistics.total = items.length
  statistics.enterprise = items.filter(item => item.type === 'enterprise').length
  statistics.individual = items.filter(item => item.type === 'individual').length
  
  const today = new Date().toDateString()
  statistics.today = items.filter(item => {
    const itemDate = new Date(item.created_at).toDateString()
    return itemDate === today
  }).length
}

// 搜索
const handleSearch = () => {
  pagination.page = 1
  fetchData()
}

// 重置
const handleReset = () => {
  searchForm.keyword = ''
  searchForm.type = ''
  searchForm.level = ''
  handleSearch()
}

// 选择变化
const handleSelectionChange = (selection) => {
  selectedCustomers.value = selection
}

// 领取客户
const handleClaim = async (row) => {
  try {
    await ElMessageBox.confirm('确定要领取该客户吗？', '提示', { type: 'warning' })
    await claimCustomer(row.id)
    ElMessage.success('领取成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error.message || '领取失败')
    }
  }
}

// 批量领取
const handleBatchClaim = async () => {
  if (selectedCustomers.value.length === 0) {
    ElMessage.warning('请选择要领取的客户')
    return
  }
  
  try {
    await ElMessageBox.confirm(`确定要领取选中的 ${selectedCustomers.value.length} 个客户吗？`, '提示', { type: 'warning' })
    
    // 逐个领取
    for (const customer of selectedCustomers.value) {
      await claimCustomer(customer.id)
    }
    
    ElMessage.success('批量领取成功')
    selectedCustomers.value = []
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error.message || '领取失败')
    }
  }
}

// 查看客户
const handleView = (row) => {
  router.push(`/customers/${row.id}`)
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
const sourceText = (s) => ({ website: '官网', phone: '电话', referral: '转介绍', exhibition: '展会', other: '其他' }[s] || s || '—')

const getLevelType = (level) => {
  const map = { A: 'danger', B: 'warning', C: 'info' }
  return map[level] || 'info'
}

const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleString('zh-CN')
}

onMounted(() => {
  fetchData()
})
</script>

<style scoped>
.customer-pool {
  padding: 0;
}

.search-card {
  margin-bottom: 20px;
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
  color: #409EFF;
  margin-bottom: 10px;
}

.stat-label {
  font-size: 14px;
  color: #909399;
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
