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
        <el-form-item label="公海分组">
          <el-select
            v-model="searchForm.pool_group"
            placeholder="请选择或输入分组"
            filterable
            allow-create
            clearable
            style="width: 200px"
          >
            <el-option label="银行资源" value="银行资源" />
            <el-option label="法律公海池" value="法律公海池" />
            <el-option label="一般公海池" value="一般公海池" />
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

    <!-- 超期未跟进回收规则（基于 last_follow_at，先预览后确认执行） -->
    <el-card class="recycle-rule-card" shadow="never">
      <div class="recycle-rule-inner">
        <div class="recycle-rule-info">
          <div class="recycle-rule-title">超期未跟进回收规则</div>
          <div class="recycle-rule-desc">
            按「最近跟进时间」（无跟进记录按创建时间）计算，超过设定天数未跟进的在库客户进入回收候选。
            已自动排除<strong>成交客户</strong>与<strong>认领保护期（{{ recycleProtectDays }} 天）内客户</strong>，预览确认后才会移入公海。
          </div>
        </div>
        <div class="recycle-rule-actions">
          <span class="days-label">超过</span>
          <el-input-number
            v-model="recycleDays"
            :min="7"
            :max="180"
            :step="5"
            style="width: 110px"
          />
          <span class="days-label">天未跟进</span>
          <el-button
            v-if="canEditRecycleRule"
            :loading="recycleRuleLoading"
            @click="handleSaveRecycleRule"
          >保存规则</el-button>
          <el-button type="primary" plain @click="openRecyclePreview">预览回收候选</el-button>
        </div>
      </div>
    </el-card>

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
        <el-table-column prop="type" label="类型" width="80">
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
        <el-table-column prop="pool_group" label="公海分组" width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.pool_group || row.extra_json?.pool_group || '-' }}</template>
        </el-table-column>
        <el-table-column prop="pool_reason" label="入池原因" width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ poolReasonText(row.pool_reason || row.extra_json?.pool_reason) }}</template>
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

    <!-- 回收候选预览弹窗 -->
    <el-dialog v-model="recycleDialogVisible" title="超期未跟进客户回收候选" width="960px" destroy-on-close>
      <div class="recycle-dialog-tip">
        共 <b>{{ recycleCandidateTotal }}</b> 个候选客户（超过 {{ recycleDays }} 天未跟进）。
        勾选后点击下方「回收选中客户」即可放入公海，原负责人将收到系统通知。
      </div>
      <el-table
        :data="recycleCandidates"
        v-loading="recyclePreviewLoading"
        max-height="420"
        stripe
        @selection-change="onRecycleSelectionChange"
      >
        <el-table-column type="selection" width="50" />
        <el-table-column prop="customer_no" label="客户编号" width="140" />
        <el-table-column prop="name" label="客户名称" min-width="170" show-overflow-tooltip />
        <el-table-column prop="owner_name" label="原负责人" width="110" />
        <el-table-column label="最近跟进时间" width="170">
          <template #default="{ row }">{{ row.last_follow_at ? formatDate(row.last_follow_at) : '从未跟进' }}</template>
        </el-table-column>
        <el-table-column prop="days_since_follow" label="未跟进天数" width="110" align="center">
          <template #default="{ row }">
            <span style="color: #b45309; font-weight: 600">{{ row.days_since_follow }} 天</span>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="recycleDialogVisible = false">取消</el-button>
        <el-button
          type="warning"
          :disabled="recycleSelected.length === 0"
          :loading="recycleExecuting"
          @click="handleExecuteRecycle(recycleSelected.map(item => item.id))"
        >
          回收选中客户（{{ recycleSelected.length }}）
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getCustomerList,
  claimCustomer,
  getPoolRecycleRule,
  savePoolRecycleRule,
  getPoolRecycleCandidates,
  executePoolRecycle
} from '@/api/customer'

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
  level: '',
  pool_group: ''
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
    const params = {
      ...searchForm,
      is_in_pool: 1, // 只查询公海池客户
      page: pagination.page,
      page_size: pagination.page_size
    }
    if (!params.pool_group) delete params.pool_group
    const res = await getCustomerList(params)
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

// 更新统计（总数取分页总数而非当前页条数）
const updateStatistics = (items) => {
  statistics.total = pagination.total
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
  searchForm.pool_group = ''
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

const poolReasonText = (reason) => {
  if (!reason) return '-'
  const map = {
    no_follow: '未跟进自动入池',
    manual: '手动退回',
    limit: '超保有量上限'
  }
  return map[reason] || reason
}

const getLevelType = (level) => {
  const map = { A: 'danger', B: 'warning', C: 'info' }
  return map[level] || 'info'
}

const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleString('zh-CN')
}

// 超期未跟进公海回收状态与交互
const recycleDays = ref(30)
const recycleProtectDays = ref(15)
const canEditRecycleRule = ref(false)
const recycleRuleLoading = ref(false)
const recycleDialogVisible = ref(false)
const recyclePreviewLoading = ref(false)
const recycleCandidates = ref([])
const recycleCandidateTotal = ref(0)
const recycleSelected = ref([])
const recycleExecuting = ref(false)

const fetchRecycleRule = async () => {
  try {
    const res = await getPoolRecycleRule()
    recycleDays.value = Number(res?.days || 30)
    recycleProtectDays.value = Number(res?.protect_days ?? 15)
    canEditRecycleRule.value = Boolean(res?.can_edit_rule)
  } catch (error) {
    console.error(error)
  }
}

const handleSaveRecycleRule = async () => {
  recycleRuleLoading.value = true
  try {
    await savePoolRecycleRule(recycleDays.value)
    ElMessage.success('回收规则已保存')
  } catch (error) {
    console.error(error)
  } finally {
    recycleRuleLoading.value = false
  }
}

const fetchRecycleCandidates = async () => {
  recyclePreviewLoading.value = true
  try {
    const res = await getPoolRecycleCandidates({ days: recycleDays.value })
    recycleCandidates.value = res?.items || []
    recycleCandidateTotal.value = Number(res?.total || 0)
    recycleSelected.value = []
  } catch (error) {
    console.error(error)
  } finally {
    recyclePreviewLoading.value = false
  }
}

const openRecyclePreview = () => {
  recycleDialogVisible.value = true
  fetchRecycleCandidates()
}

const onRecycleSelectionChange = (selection) => {
  recycleSelected.value = selection
}

const handleExecuteRecycle = async (ids) => {
  if (!ids || !ids.length) {
    ElMessage.warning('请先勾选要回收的客户')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确认将选中的 ${ids.length} 个客户回收到公海池吗？原负责人将被解除绑定并收到通知。`,
      '确认公海回收',
      { type: 'warning', confirmButtonText: '确认回收', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  recycleExecuting.value = true
  try {
    const res = await executePoolRecycle({ customer_ids: ids, days: recycleDays.value })
    const skippedTip = res?.skipped ? `（${res.skipped} 个因保护期/状态变化被跳过）` : ''
    ElMessage.success(`已回收 ${res?.recycled || 0} 个客户到公海${skippedTip}`)
    recycleDialogVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    recycleExecuting.value = false
  }
}

onMounted(() => {
  fetchData()
  fetchRecycleRule()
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
  color: #1f7a58;
  margin-bottom: 10px;
}

.stat-label {
  font-size: 14px;
  color: #6b7368;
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

.recycle-rule-card {
  margin-bottom: 20px;
  border: 1px solid #e4e8e0;
  background: #fafcfa;
}

.recycle-rule-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}

.recycle-rule-title {
  font-size: 15px;
  font-weight: 600;
  color: #1d2129;
  margin-bottom: 6px;
}

.recycle-rule-desc {
  font-size: 12px;
  color: #47524a;
  line-height: 1.6;
  max-width: 760px;
}

.recycle-rule-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.days-label {
  font-size: 13px;
  color: #47524a;
}

.recycle-dialog-tip {
  margin-bottom: 12px;
  font-size: 13px;
  color: #47524a;
  background: #fef3c7;
  padding: 10px 12px;
  border-radius: 4px;
}
</style>
