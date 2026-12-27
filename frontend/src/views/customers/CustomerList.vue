<template>
  <div class="customer-list">
    <!-- 搜索栏 -->
    <el-card class="search-card" shadow="never">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="客户名称/联系人" clearable />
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
        <el-form-item label="客户状态">
          <el-select v-model="searchForm.status" placeholder="请选择" clearable>
            <el-option
              v-for="item in CUSTOMER_STATUS_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="业务标签">
          <el-select v-model="searchForm.tag_id" placeholder="请选择" clearable>
            <el-option
              v-for="tag in tagOptions"
              :key="tag.id"
              :label="tag.name"
              :value="tag.id"
            />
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

    <!-- 数据表格 -->
    <el-card class="table-card" shadow="never">
      <div class="table-header">
        <el-button type="primary" @click="handleAdd">
          <el-icon><Plus /></el-icon>新增客户
        </el-button>
        <el-button :loading="exporting" @click="handleExport">
          <el-icon><Download /></el-icon>导出
        </el-button>
      </div>

      <el-table :data="tableData" v-loading="loading" stripe style="width: 100%">
        <el-table-column type="selection" width="42" />
        <el-table-column prop="customer_no" label="客户编号" width="154" />
        <el-table-column prop="name" label="客户名称" min-width="115" show-overflow-tooltip />
        <el-table-column prop="contact_name" label="联系人" width="88" show-overflow-tooltip />
        <el-table-column prop="contact_phone" label="联系电话" width="118" />
        <el-table-column prop="type" label="类型" width="68">
          <template #default="{ row }">
            <el-tag size="small" :type="row.type === 'enterprise' ? 'primary' : 'success'">
              {{ row.type === 'enterprise' ? '企业' : '个人' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="业务标签" min-width="120">
          <template #default="{ row }">
            <template v-if="row.tags && row.tags.length">
              <el-tag
                v-for="t in row.tags"
                :key="t.id"
                size="small"
                style="margin: 2px 4px 2px 0"
              >{{ t.name }}</el-tag>
            </template>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="level" label="等级" width="66" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.level" size="small" :type="getLevelType(row.level)">{{ row.level }}级</el-tag>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="84">
          <template #default="{ row }">
            <el-tag size="small" :type="getStatusType(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="owner" label="负责人" min-width="96" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.owner?.real_name || row.owner_name || '—' }}
          </template>
        </el-table-column>
        <el-table-column prop="next_follow_at" label="下次跟进" width="110">
          <template #default="{ row }">
            <span :class="{ 'overdue-date': isNextFollowOverdue(row.next_follow_at) }">
              {{ formatNextFollowDate(row.next_follow_at) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="150">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="216" fixed="right">
          <template #default="{ row }">
            <el-button type="success" link @click="handleFollow(row)">跟进</el-button>
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handleView(row)">详情</el-button>
            <el-dropdown trigger="click" @command="(cmd) => handleCommand(cmd, row)">
              <el-button type="primary" link>更多<el-icon class="el-icon--right"><arrow-down /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="transfer">转移</el-dropdown-item>
                  <el-dropdown-item command="return">退回公海</el-dropdown-item>
                  <el-dropdown-item command="delete" divided>删除</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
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

    <!-- 新增/编辑对话框 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="600px"
      destroy-on-close
    >
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="96px">
        <el-form-item label="客户名称" prop="name">
          <el-input v-model="formData.name" placeholder="请输入客户名称" />
        </el-form-item>
        <el-form-item label="客户类型" prop="type">
          <el-radio-group v-model="formData.type">
            <el-radio value="enterprise">企业</el-radio>
            <el-radio value="individual">个人</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="联系人" prop="contact_name">
          <el-input v-model="formData.contact_name" placeholder="请输入联系人姓名" />
        </el-form-item>
        <el-form-item label="联系电话" prop="contact_phone">
          <el-input v-model="formData.contact_phone" placeholder="请输入联系电话" />
        </el-form-item>
        <el-form-item label="联系邮箱">
          <el-input v-model="formData.contact_email" placeholder="请输入联系邮箱" />
        </el-form-item>
        <el-form-item label="客户等级" prop="level">
          <el-select v-model="formData.level" placeholder="请选择" clearable>
            <el-option label="A级" value="A" />
            <el-option label="B级" value="B" />
            <el-option label="C级" value="C" />
          </el-select>
        </el-form-item>
        <el-form-item label="业务标签">
          <el-select v-model="formData.tag_ids" multiple filterable clearable placeholder="请选择业务标签" style="width: 100%">
            <el-option
              v-for="tag in tagOptions"
              :key="tag.id"
              :label="tag.name"
              :value="tag.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="客户状态" prop="status">
          <el-select v-model="formData.status" placeholder="请选择">
            <el-option
              v-for="item in CUSTOMER_STATUS_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="客户来源">
          <el-select v-model="formData.source" placeholder="请选择" clearable>
            <el-option label="官网" value="website" />
            <el-option label="电话" value="phone" />
            <el-option label="转介绍" value="referral" />
            <el-option label="展会" value="exhibition" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="所属行业">
          <el-input v-model="formData.industry" placeholder="请输入所属行业" />
        </el-form-item>
        <el-form-item label="企业规模">
          <el-select v-model="formData.scale" placeholder="请选择" clearable>
            <el-option label="1-50人" value="1-50" />
            <el-option label="51-200人" value="51-200" />
            <el-option label="201-500人" value="201-500" />
            <el-option label="500人以上" value="500+" />
          </el-select>
        </el-form-item>
        <el-form-item label="地址">
          <el-input v-model="formData.address" type="textarea" placeholder="请输入地址" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="formData.remark" type="textarea" placeholder="请输入备注" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit" :loading="submitLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 转移对话框 -->
    <el-dialog v-model="transferVisible" title="转移客户" width="400px">
      <el-form label-width="96px">
        <el-form-item label="新负责人">
          <el-select v-model="transferData.new_owner_id" placeholder="请选择">
            <el-option
              v-for="user in userList"
              :key="user.id"
              :label="user.real_name"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="transferVisible = false">取消</el-button>
        <el-button type="primary" @click="handleTransferSubmit" :loading="transferLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 快捷写跟进 -->
    <QuickFollowDialog v-model="followVisible" :customer="followCustomer" @success="fetchData" />
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCustomerList, createCustomer, updateCustomer, deleteCustomer, transferCustomer, returnToPool, exportCustomers, getCustomerTags } from '@/api/customer'
import { downloadExcel } from '@/utils/download'
import QuickFollowDialog from '@/components/QuickFollowDialog.vue'
import { basedataApi } from '@/api/crud'
import {
  CUSTOMER_STATUS_OPTIONS,
  getCustomerStatusLabel,
  getCustomerStatusType,
  normalizeCustomerStatus
} from '@/constants/customer'

const router = useRouter()

// 搜索表单
const searchForm = reactive({
  keyword: '',
  type: '',
  level: '',
  status: '',
  tag_id: ''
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
const dialogTitle = ref('新增客户')
const formRef = ref(null)
const formData = reactive({
  id: null,
  name: '',
  type: 'enterprise',
  contact_name: '',
  contact_phone: '',
  contact_email: '',
  level: 'C',
  status: 'lead',
  source: '',
  industry: '',
  scale: '',
  address: '',
  remark: '',
  tag_ids: []
})
const formRules = {
  name: [{ required: true, message: '请输入客户名称', trigger: 'blur' }],
  type: [{ required: true, message: '请选择客户类型', trigger: 'change' }],
  contact_name: [{ required: true, message: '请输入联系人姓名', trigger: 'blur' }],
  contact_phone: [{ required: true, message: '请输入联系电话', trigger: 'blur' }],
  status: [{ required: true, message: '请选择客户状态', trigger: 'change' }]
}
const submitLoading = ref(false)

// 转移对话框
const transferVisible = ref(false)
const transferData = reactive({
  customer_id: null,
  new_owner_id: null
})
const transferLoading = ref(false)
const userList = ref([])

// 业务标签选项与快捷跟进弹窗
const tagOptions = ref([])
const followVisible = ref(false)
const followCustomer = ref({ id: null, name: '' })

// 获取客户列表
const fetchData = async () => {
  loading.value = true
  try {
    const params = {
      page: pagination.page,
      page_size: pagination.page_size
    }
    if (searchForm.keyword) params.keyword = searchForm.keyword
    if (searchForm.type) params.type = searchForm.type
    if (searchForm.level) params.level = searchForm.level
    if (searchForm.status) params.status = searchForm.status
    if (searchForm.tag_id) params.tag_id = searchForm.tag_id
    const res = await getCustomerList(params)
    tableData.value = res.items || []
    pagination.total = res.total || 0
  } catch (error) {
    console.error(error)
  } finally {
    loading.value = false
  }
}

// 获取用户列表
const fetchUserList = async () => {
  try {
    const opt = await basedataApi.options()
    userList.value = opt.users || []
  } catch (error) {
    console.error(error)
  }
}

// 获取业务标签列表
const fetchTagOptions = async () => {
  try {
    const res = await getCustomerTags()
    if (Array.isArray(res)) {
      tagOptions.value = res
    } else if (Array.isArray(res?.items)) {
      tagOptions.value = res.items
    } else if (Array.isArray(res?.data)) {
      tagOptions.value = res.data
    } else {
      tagOptions.value = []
    }
  } catch (error) {
    console.error(error)
  }
}

const handleSearch = () => {
  pagination.page = 1
  fetchData()
}

const handleReset = () => {
  Object.keys(searchForm).forEach(key => {
    searchForm[key] = ''
  })
  handleSearch()
}

const handleAdd = () => {
  dialogTitle.value = '新增客户'
  Object.keys(formData).forEach(key => {
    formData[key] = key === 'tag_ids' ? [] : key === 'type' ? 'enterprise' : key === 'level' ? 'C' : key === 'status' ? 'lead' : ''
  })
  formData.id = null
  dialogVisible.value = true
}

const handleEdit = (row) => {
  dialogTitle.value = '编辑客户'
  Object.keys(formData).forEach(key => {
    formData[key] = row[key] ?? ''
  })
  formData.id = row.id
  formData.status = normalizeCustomerStatus(row.status)
  formData.tag_ids = Array.isArray(row.tags) ? row.tags.map(t => t.id) : []
  dialogVisible.value = true
}

const handleView = (row) => {
  router.push(`/customers/${row.id}`)
}

const handleFollow = (row) => {
  followCustomer.value = { id: row.id, name: row.name }
  followVisible.value = true
}

const handleSubmit = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitLoading.value = true
  try {
    if (formData.id) {
      await updateCustomer(formData.id, formData)
      ElMessage.success('更新成功')
    } else {
      await createCustomer(formData)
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

const handleCommand = (command, row) => {
  switch (command) {
    case 'transfer':
      transferData.customer_id = row.id
      transferData.new_owner_id = null
      transferVisible.value = true
      fetchUserList()
      break
    case 'return':
      handleReturn(row)
      break
    case 'delete':
      handleDelete(row)
      break
  }
}

const handleTransferSubmit = async () => {
  if (!transferData.new_owner_id) {
    ElMessage.warning('请选择新负责人')
    return
  }
  transferLoading.value = true
  try {
    await transferCustomer(transferData.customer_id, { new_owner_id: transferData.new_owner_id })
    ElMessage.success('转移成功')
    transferVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
  } finally {
    transferLoading.value = false
  }
}

const handleReturn = async (row) => {
  try {
    await ElMessageBox.confirm('确定要退回公海池吗？', '提示', { type: 'warning' })
    await returnToPool(row.id)
    ElMessage.success('退回成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该客户吗？', '提示', { type: 'warning' })
    await deleteCustomer(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

const exporting = ref(false)
const handleExport = async () => {
  if (exporting.value) return
  exporting.value = true
  try {
    await downloadExcel(exportCustomers({ ...searchForm }), '客户列表')
  } finally {
    exporting.value = false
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

const getLevelType = (level) => {
  const map = { A: 'danger', B: 'warning', C: 'info' }
  return map[level] || 'info'
}

const getStatusType = getCustomerStatusType
const getStatusText = getCustomerStatusLabel

const formatDate = (date) => {
  if (!date) return '—'
  const d = new Date(date)
  if (Number.isNaN(d.getTime())) return String(date).slice(0, 16).replace('T', ' ')
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// 下次跟进日期仅展示 YYYY-MM-DD，早于今天则标橙提示逾期
const formatNextFollowDate = (val) => {
  if (!val) return '-'
  return String(val).slice(0, 10) || '-'
}

const isNextFollowOverdue = (val) => {
  if (!val) return false
  const dateStr = String(val).slice(0, 10)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return false
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
  return dateStr < today
}

onMounted(() => {
  fetchData()
  fetchTagOptions()
})
</script>

<style scoped>
.customer-list {
  padding: 0;
}

.customer-list .search-card,
.customer-list .table-card {
  margin-bottom: 16px;
}

.table-header {
  margin-bottom: 16px;
}

.pagination-wrapper {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.overdue-date {
  color: #e6a23c;
  font-size: 12px;
}
</style>
