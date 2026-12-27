<template>
  <div class="user-list">
    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="用户名/姓名/邮箱" clearable />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="searchForm.status" placeholder="请选择" clearable>
            <el-option label="启用" :value="1" />
            <el-option label="禁用" :value="0" />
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
          <el-icon><Plus /></el-icon>新增用户
        </el-button>
      </div>

      <!-- 数据表格 -->
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="username" label="用户名" width="120" />
        <el-table-column prop="real_name" label="真实姓名" width="100" />
        <el-table-column prop="email" label="邮箱" min-width="180" />
        <el-table-column prop="phone" label="手机号" width="120" />
        <el-table-column label="角色" min-width="140">
          <template #default="{ row }">
            <el-tag v-for="r in (row.roles || [])" :key="r.id" size="small" style="margin-right: 4px">{{ r.name }}</el-tag>
            <span v-if="!(row.roles || []).length">-</span>
          </template>
        </el-table-column>
        <el-table-column label="账号类型" width="90">
          <template #default="{ row }">
            <el-tag :type="row.user_type === 'referrer' ? 'success' : 'info'" size="small">
              {{ row.user_type === 'referrer' ? '介绍人' : '员工' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="department" label="部门" width="120" />
        <el-table-column prop="position" label="职位" width="120" />
        <el-table-column prop="status" label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'">
              {{ row.status === 1 ? '启用' : '禁用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="is_superuser" label="超级管理员" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.is_superuser === 1" type="warning">是</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="last_login_at" label="最后登录" width="160">
          <template #default="{ row }">
            {{ formatDate(row.last_login_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handleResetPwd(row)">重置密码</el-button>
            <el-button 
              :type="row.status === 1 ? 'danger' : 'success'" 
              link 
              @click="handleToggleStatus(row)"
            >
              {{ row.status === 1 ? '禁用' : '启用' }}
            </el-button>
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
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="600px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="100px">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="formData.username" placeholder="请输入用户名" :disabled="!!formData.id" />
        </el-form-item>
        <el-form-item label="密码" prop="password" v-if="!formData.id">
          <el-input v-model="formData.password" type="password" placeholder="至少 8 位，含字母和数字" />
        </el-form-item>
        <el-form-item label="真实姓名" prop="real_name">
          <el-input v-model="formData.real_name" placeholder="请输入真实姓名" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="formData.email" placeholder="请输入邮箱" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="formData.phone" placeholder="请输入手机号" />
        </el-form-item>
        <el-form-item label="部门">
          <el-input v-model="formData.department" placeholder="请输入部门" />
        </el-form-item>
        <el-form-item label="职位">
          <el-input v-model="formData.position" placeholder="请输入职位" />
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="formData.role_ids" multiple placeholder="选择角色（决定菜单与操作权限）" style="width: 100%">
            <el-option v-for="r in roleOptions" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="所属部门">
          <el-select v-model="formData.dept_id" clearable placeholder="选择部门（用于数据范围）" style="width: 100%">
            <el-option v-for="d in deptOptions" :key="d.id" :label="d.name" :value="d.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="账号类型">
          <el-radio-group v-model="formData.user_type">
            <el-radio label="staff">员工</el-radio>
            <el-radio label="referrer">介绍人</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="formData.user_type === 'referrer'" label="关联介绍人">
          <el-select v-model="formData.partner_id" clearable filterable placeholder="选择合作方" style="width: 100%">
            <el-option v-for="p in partnerOptions" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="企业微信账号">
          <el-input v-model="formData.wecom_userid" placeholder="企业微信 UserID（可选）" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="formData.status">
            <el-radio :label="1">启用</el-radio>
            <el-radio :label="0">禁用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="超级管理员">
          <el-radio-group v-model="formData.is_superuser">
            <el-radio :label="1">是</el-radio>
            <el-radio :label="0">否</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit" :loading="submitLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 重置密码对话框 -->
    <el-dialog v-model="pwdVisible" title="重置密码" width="400px">
      <el-form label-width="100px">
        <el-form-item label="新密码">
          <el-input v-model="pwdData.new_password" type="password" placeholder="至少 8 位，含字母和数字" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdVisible = false">取消</el-button>
        <el-button type="primary" @click="handlePwdSubmit" :loading="pwdLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getUserList, createUser, updateUser, deleteUser, resetPassword, updateUserStatus } from '@/api/user'
import { getRoleList } from '@/api/role'
import { basedataApi } from '@/api/crud'

const roleOptions = ref([])
const deptOptions = ref([])
const partnerOptions = ref([])

// 搜索表单
const searchForm = reactive({
  keyword: '',
  status: null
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
const dialogTitle = ref('新增用户')
const formRef = ref(null)
const formData = reactive({
  id: null,
  username: '',
  password: '',
  real_name: '',
  email: '',
  phone: '',
  department: '',
  position: '',
  status: 1,
  is_superuser: 0,
  role_ids: [],
  dept_id: null,
  user_type: 'staff',
  partner_id: null,
  wecom_userid: ''
})
// 密码强度校验：至少 8 位，且同时包含字母和数字
const validatePassword = (rule, value, callback) => {
  if (!value) return callback(new Error('请输入密码'))
  if (value.length < 8) return callback(new Error('密码长度至少 8 位'))
  if (!/[A-Za-z]/.test(value) || !/\d/.test(value)) return callback(new Error('密码必须同时包含字母和数字'))
  callback()
}
const formRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, validator: validatePassword, trigger: 'blur' }],
  real_name: [{ required: true, message: '请输入真实姓名', trigger: 'blur' }],
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' }
  ]
}
const submitLoading = ref(false)

// 重置密码
const pwdVisible = ref(false)
const pwdData = reactive({
  user_id: null,
  new_password: ''
})
const pwdLoading = ref(false)

// 获取用户列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getUserList({
      ...searchForm,
      page: pagination.page,
      page_size: pagination.page_size
    })
    tableData.value = res.items
    pagination.total = res.total
  } catch (error) {
    // 错误提示已由请求拦截器统一处理
  } finally {
    loading.value = false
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
    searchForm[key] = key === 'status' ? null : ''
  })
  handleSearch()
}

// 新增
const handleAdd = () => {
  dialogTitle.value = '新增用户'
  // 重置表单数据
  formData.id = null
  formData.username = ''
  formData.password = ''
  formData.real_name = ''
  formData.email = ''
  formData.phone = ''
  formData.department = ''
  formData.position = ''
  formData.status = 1
  formData.is_superuser = 0
  formData.role_ids = []
  formData.dept_id = null
  formData.user_type = 'staff'
  formData.partner_id = null
  formData.wecom_userid = ''
  dialogVisible.value = true
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑用户'
  Object.assign(formData, row)
  formData.role_ids = (row.roles || []).map(r => r.id)
  formData.user_type = row.user_type || 'staff'
  dialogVisible.value = true
}

// 提交
const handleSubmit = async () => {
  try {
    await formRef.value.validate()
  } catch {
    // 表单校验未通过（Element Plus 会 reject 字段错误列表），由表单内联红字提示，不抛未处理异常
    return
  }

  submitLoading.value = true
  try {
    if (formData.id) {
      const { password, ...updateData } = formData
      await updateUser(formData.id, updateData)
      ElMessage.success('更新成功')
    } else {
      await createUser(formData)
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
    fetchData()
  } catch (error) {
    ElMessage.error(error.message || '操作失败')
  } finally {
    submitLoading.value = false
  }
}

// 重置密码
const handleResetPwd = (row) => {
  pwdData.user_id = row.id
  pwdData.new_password = ''
  pwdVisible.value = true
}

const handlePwdSubmit = async () => {
  if (!pwdData.new_password) {
    ElMessage.warning('请输入新密码')
    return
  }
  if (pwdData.new_password.length < 8) {
    ElMessage.warning('新密码长度至少 8 位')
    return
  }
  if (!/[A-Za-z]/.test(pwdData.new_password) || !/\d/.test(pwdData.new_password)) {
    ElMessage.warning('新密码必须同时包含字母和数字')
    return
  }
  pwdLoading.value = true
  try {
    await resetPassword(pwdData.user_id, { new_password: pwdData.new_password })
    ElMessage.success('密码重置成功')
    pwdVisible.value = false
  } catch (error) {
    // 错误提示已由请求拦截器统一处理
  } finally {
    pwdLoading.value = false
  }
}

// 切换状态
const handleToggleStatus = async (row) => {
  const newStatus = row.status === 1 ? 0 : 1
  const actionText = newStatus === 1 ? '启用' : '禁用'
  try {
    await ElMessageBox.confirm(`确定要${actionText}该用户吗？`, '提示', { type: 'warning' })
    await updateUserStatus(row.id, { status: newStatus })
    ElMessage.success(`${actionText}成功`)
    fetchData()
  } catch (error) {
    // 取消确认或接口错误：错误提示已由请求拦截器统一处理
  }
}

// 删除
const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该用户吗？', '提示', { type: 'warning' })
    await deleteUser(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    // 取消确认或接口错误：错误提示已由请求拦截器统一处理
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
const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleString('zh-CN')
}

onMounted(async () => {
  fetchData()
  try {
    const r = await getRoleList({ page_size: 999 })
    roleOptions.value = r.items || []
    const opt = await basedataApi.options()
    deptOptions.value = opt.departments || []
    partnerOptions.value = opt.partners || []
  } catch (e) { /* 下拉选项加载失败不影响列表 */ }
})
</script>

<style scoped>
.user-list {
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
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
</style>
