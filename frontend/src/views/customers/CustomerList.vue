<template>
  <div class="customer-list">
    <!-- 搜索栏 -->
    <el-card class="search-card">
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
            <el-option label="潜在客户" value="potential" />
            <el-option label="跟进中" value="following" />
            <el-option label="合作中" value="cooperating" />
            <el-option label="已流失" value="lost" />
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
          <el-icon><Plus /></el-icon>新增客户
        </el-button>
        <el-button :loading="exporting" @click="handleExport">
          <el-icon><Download /></el-icon>导出
        </el-button>
      </div>

      <!-- 数据表格 -->
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column type="selection" width="55" />
        <el-table-column prop="customer_no" label="客户编号" width="120" />
        <el-table-column prop="name" label="客户名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="contact_name" label="联系人" width="100" />
        <el-table-column prop="contact_phone" label="联系电话" width="120" />
        <el-table-column prop="type" label="类型" width="80">
          <template #default="{ row }">
            <el-tag v-if="row.type === 'enterprise'" type="primary">企业</el-tag>
            <el-tag v-else type="success">个人</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="level" label="等级" width="80">
          <template #default="{ row }">
            <el-tag :type="getLevelType(row.level)">{{ row.level }}级</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">{{ getStatusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="owner" label="负责人" width="100">
          <template #default="{ row }">
            {{ row.owner?.real_name || '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="160">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handleView(row)">详情</el-button>
            <el-dropdown @command="(cmd) => handleCommand(cmd, row)">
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
    <el-dialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="600px"
      destroy-on-close
    >
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="100px">
        <el-form-item label="客户名称" prop="name">
          <el-input v-model="formData.name" placeholder="请输入客户名称" />
        </el-form-item>
        <el-form-item label="客户类型" prop="type">
          <el-radio-group v-model="formData.type">
            <el-radio label="enterprise">企业</el-radio>
            <el-radio label="individual">个人</el-radio>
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
          <el-select v-model="formData.level" placeholder="请选择">
            <el-option label="A级" value="A" />
            <el-option label="B级" value="B" />
            <el-option label="C级" value="C" />
          </el-select>
        </el-form-item>
        <el-form-item label="客户状态" prop="status">
          <el-select v-model="formData.status" placeholder="请选择">
            <el-option label="潜在客户" value="potential" />
            <el-option label="跟进中" value="following" />
            <el-option label="合作中" value="cooperating" />
            <el-option label="已流失" value="lost" />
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
      <el-form label-width="100px">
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
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCustomerList, createCustomer, updateCustomer, deleteCustomer, transferCustomer, returnToPool, exportCustomers } from '@/api/customer'
import { downloadExcel } from '@/utils/download'
import { basedataApi } from '@/api/crud'

// 搜索表单
const searchForm = reactive({
  keyword: '',
  type: '',
  level: '',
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
  status: 'potential',
  source: '',
  industry: '',
  scale: '',
  address: '',
  remark: ''
})
const formRules = {
  name: [{ required: true, message: '请输入客户名称', trigger: 'blur' }],
  type: [{ required: true, message: '请选择客户类型', trigger: 'change' }],
  contact_name: [{ required: true, message: '请输入联系人姓名', trigger: 'blur' }],
  contact_phone: [{ required: true, message: '请输入联系电话', trigger: 'blur' }],
  level: [{ required: true, message: '请选择客户等级', trigger: 'change' }],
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

// 获取客户列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getCustomerList({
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

// 获取用户列表
const fetchUserList = async () => {
  try {
    const opt = await basedataApi.options()
    userList.value = opt.users || []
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
  dialogTitle.value = '新增客户'
  Object.keys(formData).forEach(key => {
    formData[key] = key === 'type' ? 'enterprise' : key === 'level' ? 'C' : key === 'status' ? 'potential' : ''
  })
  formData.id = null
  dialogVisible.value = true
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑客户'
  Object.assign(formData, row)
  dialogVisible.value = true
}

// 查看详情
const handleView = (row) => {
  router.push(`/customers/${row.id}`)
}

// 提交
const handleSubmit = async () => {
  const valid = await formRef.value.validate()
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

// 更多操作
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

// 转移提交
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

// 退回公海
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

// 删除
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

// 导出（沿用当前筛选与数据范围，后端生成 xlsx）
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
const getLevelType = (level) => {
  const map = { A: 'danger', B: 'warning', C: 'info' }
  return map[level] || 'info'
}

const getStatusType = (status) => {
  const map = {
    potential: 'info',
    following: 'warning',
    cooperating: 'success',
    lost: 'danger'
  }
  return map[status] || 'info'
}

const getStatusText = (status) => {
  const map = {
    potential: '潜在客户',
    following: '跟进中',
    cooperating: '合作中',
    lost: '已流失'
  }
  return map[status] || status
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
.customer-list {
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
</style>
