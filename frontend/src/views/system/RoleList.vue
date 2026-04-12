<template>
  <div class="role-list">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>角色管理</span>
          <el-button type="primary" size="small" @click="handleAdd">新增角色</el-button>
        </div>
      </template>
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="name" label="角色名称" />
        <el-table-column prop="description" label="描述" />
        <el-table-column prop="created_at" label="创建时间">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handlePermission(row)">权限</el-button>
            <el-button type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="500px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="80px">
        <el-form-item label="角色名称" prop="name">
          <el-input v-model="formData.name" placeholder="请输入角色名称" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="formData.description" type="textarea" placeholder="请输入角色描述" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit" :loading="submitLoading">确定</el-button>
      </template>
    </el-dialog>

    <!-- 权限设置对话框 -->
    <el-dialog v-model="permissionVisible" title="权限设置" width="600px">
      <el-tree
        ref="treeRef"
        :data="permissionData"
        show-checkbox
        node-key="id"
        :default-checked-keys="checkedKeys"
        :props="{ label: 'name' }"
      />
      <template #footer>
        <el-button @click="permissionVisible = false">取消</el-button>
        <el-button type="primary" @click="handlePermissionSubmit" :loading="permissionLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getRoleList, createRole, updateRole, deleteRole, getRolePermissions, updateRolePermissions } from '@/api/role'

// 表格数据
const tableData = ref([])
const loading = ref(false)

// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('新增角色')
const formRef = ref(null)
const formData = reactive({
  id: null,
  name: '',
  description: ''
})
const formRules = {
  name: [{ required: true, message: '请输入角色名称', trigger: 'blur' }]
}
const submitLoading = ref(false)

// 权限对话框
const permissionVisible = ref(false)
const permissionLoading = ref(false)
const treeRef = ref(null)
const currentRole = ref(null)
const checkedKeys = ref([])
const permissionData = ref([
  {
    id: 'customer',
    name: '客户管理',
    children: [
      { id: 'customer:view', name: '查看客户' },
      { id: 'customer:create', name: '创建客户' },
      { id: 'customer:edit', name: '编辑客户' },
      { id: 'customer:delete', name: '删除客户' }
    ]
  },
  {
    id: 'service',
    name: '服务管理',
    children: [
      { id: 'service:view', name: '查看服务' },
      { id: 'service:create', name: '创建服务' },
      { id: 'service:edit', name: '编辑服务' },
      { id: 'service:delete', name: '删除服务' }
    ]
  },
  {
    id: 'opportunity',
    name: '销售机会',
    children: [
      { id: 'opportunity:view', name: '查看机会' },
      { id: 'opportunity:create', name: '创建机会' },
      { id: 'opportunity:edit', name: '编辑机会' },
      { id: 'opportunity:delete', name: '删除机会' }
    ]
  },
  {
    id: 'payment',
    name: '收款管理',
    children: [
      { id: 'payment:view', name: '查看收款' },
      { id: 'payment:create', name: '创建收款' },
      { id: 'payment:edit', name: '编辑收款' },
      { id: 'payment:delete', name: '删除收款' }
    ]
  },
  {
    id: 'system',
    name: '系统管理',
    children: [
      { id: 'system:user', name: '用户管理' },
      { id: 'system:role', name: '角色管理' },
      { id: 'system:log', name: '操作日志' }
    ]
  }
])

// 获取角色列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getRoleList()
    tableData.value = res.items || []
  } catch (error) {
    console.error(error)
    // 如果API不可用，使用默认数据
    tableData.value = [
      { id: 1, name: '管理员', description: '系统管理员', created_at: '2024-01-01' },
      { id: 2, name: '销售经理', description: '销售团队负责人', created_at: '2024-01-01' },
      { id: 3, name: '销售人员', description: '普通销售人员', created_at: '2024-01-01' }
    ]
  } finally {
    loading.value = false
  }
}

// 新增
const handleAdd = () => {
  dialogTitle.value = '新增角色'
  formData.id = null
  formData.name = ''
  formData.description = ''
  dialogVisible.value = true
}

// 编辑
const handleEdit = (row) => {
  dialogTitle.value = '编辑角色'
  formData.id = row.id
  formData.name = row.name
  formData.description = row.description
  dialogVisible.value = true
}

// 提交
const handleSubmit = async () => {
  const valid = await formRef.value.validate()
  if (!valid) return

  submitLoading.value = true
  try {
    if (formData.id) {
      await updateRole(formData.id, formData)
      ElMessage.success('更新成功')
    } else {
      await createRole(formData)
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
    ElMessage.error(error.message || '操作失败')
  } finally {
    submitLoading.value = false
  }
}

// 删除
const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该角色吗？', '提示', { type: 'warning' })
    await deleteRole(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error.message || '删除失败')
    }
  }
}

// 权限设置
const handlePermission = async (row) => {
  currentRole.value = row
  try {
    const res = await getRolePermissions(row.id)
    checkedKeys.value = res.permissions || []
  } catch (error) {
    console.error(error)
    checkedKeys.value = []
  }
  permissionVisible.value = true
}

// 提交权限
const handlePermissionSubmit = async () => {
  if (!currentRole.value) return
  
  permissionLoading.value = true
  try {
    const keys = treeRef.value.getCheckedKeys()
    await updateRolePermissions(currentRole.value.id, { permissions: keys })
    ElMessage.success('权限设置成功')
    permissionVisible.value = false
  } catch (error) {
    console.error(error)
    ElMessage.error(error.message || '设置失败')
  } finally {
    permissionLoading.value = false
  }
}

// 工具函数
const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleDateString('zh-CN')
}

onMounted(() => {
  fetchData()
})
</script>

<style scoped>
.role-list {
  padding: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
