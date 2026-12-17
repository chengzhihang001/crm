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
        <el-table-column prop="name" label="角色名称" width="140" />
        <el-table-column prop="code" label="编码" width="140" />
        <el-table-column label="数据范围" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="scopeTag(row.data_scope)">{{ scopeText(row.data_scope) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="描述" min-width="160" />
        <el-table-column prop="created_at" label="创建时间" width="130">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="handleEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="handlePermission(row)">权限</el-button>
            <el-button type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="520px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="90px">
        <el-form-item label="角色名称" prop="name">
          <el-input v-model="formData.name" placeholder="请输入角色名称" />
        </el-form-item>
        <el-form-item v-if="!formData.id" label="角色编码">
          <el-input v-model="formData.code" placeholder="留空自动生成（如 sales_manager）" />
        </el-form-item>
        <el-form-item label="数据范围">
          <el-select v-model="formData.data_scope" style="width: 100%">
            <el-option label="仅本人数据" value="self" />
            <el-option label="本部门数据" value="dept" />
            <el-option label="全部数据" value="all" />
          </el-select>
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
    <el-dialog v-model="permissionVisible" title="权限设置" width="640px">
      <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
        title="勾选该角色可访问的菜单与可执行的操作；未勾选任何项则该角色无任何权限（超级管理员不受限制）。" />
      <el-form label-width="90px" style="margin-bottom: 8px">
        <el-form-item label="角色名称" style="margin-bottom: 0">
          <span>{{ currentRole?.name }}</span>
        </el-form-item>
        <el-form-item label="数据范围">
          <el-select v-model="permissionScope" style="width: 220px">
            <el-option label="仅本人数据（self）" value="self" />
            <el-option label="本部门数据（dept）" value="dept" />
            <el-option label="全部数据（all）" value="all" />
          </el-select>
        </el-form-item>
      </el-form>
      <el-tree
        ref="treeRef"
        :data="permissionData"
        show-checkbox
        node-key="id"
        :default-checked-keys="checkedKeys"
        :props="{ label: 'name' }"
        style="max-height: 420px; overflow-y: auto; border: 1px solid #e5e7eb; border-radius: 6px; padding: 8px"
      />
      <template #footer>
        <el-button @click="permissionVisible = false">取消</el-button>
        <el-button type="primary" @click="handlePermissionSubmit" :loading="permissionLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getRoleList, createRole, updateRole, deleteRole, getRolePermissions, updateRolePermissions } from '@/api/role'

const tableData = ref([])
const loading = ref(false)

const dialogVisible = ref(false)
const dialogTitle = ref('新增角色')
const formRef = ref(null)
const formData = reactive({
  id: null,
  name: '',
  code: '',
  data_scope: 'self',
  description: ''
})
const formRules = {
  name: [{ required: true, message: '请输入角色名称', trigger: 'blur' }]
}
const submitLoading = ref(false)

const permissionVisible = ref(false)
const permissionLoading = ref(false)
const permissionScope = ref('self')
const treeRef = ref(null)
const currentRole = ref(null)
const checkedKeys = ref([])

const scopeText = (s) => ({ self: '仅本人', dept: '本部门', all: '全部' }[s] || '仅本人')
const scopeTag = (s) => ({ self: 'info', dept: 'warning', all: 'danger' }[s] || 'info')

// 权限点目录：与后端 perm_guard 模块键一一对应
const permissionData = ref([
  {
    id: 'customer', name: '客户与公海', children: [
      { id: 'customer:view', name: '查看客户/公海/划转' },
      { id: 'customer:write', name: '新增/编辑/释放/划转客户' }
    ]
  },
  {
    id: 'case', name: '案件进度', children: [
      { id: 'case:view', name: '查看案件' },
      { id: 'case:write', name: '新增/修改/标注无效案件' }
    ]
  },
  {
    id: 'service', name: '服务单', children: [
      { id: 'service:view', name: '查看服务单' },
      { id: 'service:write', name: '新增/编辑/节点操作' }
    ]
  },
  {
    id: 'opportunity', name: '销售机会与合同', children: [
      { id: 'opportunity:view', name: '查看机会/合同' },
      { id: 'opportunity:write', name: '新增/编辑机会/合同' }
    ]
  },
  {
    id: 'payment', name: '收款管理', children: [
      { id: 'payment:view', name: '查看收款/回款计划' },
      { id: 'payment:write', name: '登记收款/退款/核销/计划' }
    ]
  },
  {
    id: 'finance', name: '财务管理', children: [
      { id: 'finance:view', name: '查看付款/费用/汇总' },
      { id: 'finance:write', name: '新增/编辑付款单与费用' }
    ]
  },
  {
    id: 'approval', name: '审批中心', children: [
      { id: 'approval:view', name: '查看审批' },
      { id: 'approval:write', name: '发起/审批/配置规则' }
    ]
  },
  {
    id: 'referral', name: '介绍人与提成', children: [
      { id: 'referral:view', name: '查看介绍关系/积分/提成' },
      { id: 'referral:write', name: '登记/确认/结算/配置规则' }
    ]
  },
  {
    id: 'import', name: '导入中心', children: [
      { id: 'import:view', name: '查看导入批次' },
      { id: 'import:write', name: '新建批次/执行导入' }
    ]
  },
  {
    id: 'notification', name: '通知与待办', children: [
      { id: 'notification:view', name: '查看通知/待办/评论' },
      { id: 'notification:write', name: '标记已读/回复/维护提醒' }
    ]
  },
  {
    id: 'report', name: '报表与业绩', children: [
      { id: 'report:view', name: '查看报表/业绩/销售目标' },
      { id: 'report:write', name: '维护销售目标' }
    ]
  },
  {
    id: 'basedata', name: '基础数据', children: [
      { id: 'basedata:view', name: '查看基础数据页面' },
      { id: 'basedata:write', name: '修改部门/主体/法院/字典/公海规则' }
    ]
  },
  {
    id: 'system_user', name: '用户管理', children: [
      { id: 'system_user:view', name: '查看用户' },
      { id: 'system_user:write', name: '新增/编辑/重置密码/启禁用用户' }
    ]
  },
  {
    id: 'system_role', name: '角色管理', children: [
      { id: 'system_role:view', name: '查看角色' },
      { id: 'system_role:write', name: '新增/编辑/配置角色权限' }
    ]
  },
  {
    id: 'system_log', name: '操作日志', children: [
      { id: 'system_log:view', name: '查看操作日志' },
      { id: 'system_log:write', name: '清空操作日志' }
    ]
  },
  {
    id: 'system_backup', name: '数据备份', children: [
      { id: 'system_backup:view', name: '查看备份' },
      { id: 'system_backup:write', name: '创建/恢复/删除备份' }
    ]
  },
  {
    id: 'system_field', name: '字段管理', children: [
      { id: 'system_field:view', name: '查看字段定义' },
      { id: 'system_field:write', name: '新增/修改字段' }
    ]
  }
])

const fetchData = async () => {
  loading.value = true
  try {
    const res = await getRoleList({ page_size: 200 })
    tableData.value = res.items || []
  } catch (error) {
    console.error(error)
    tableData.value = []
    ElMessage.error(error?.message || '获取角色列表失败')
  } finally {
    loading.value = false
  }
}

const handleAdd = () => {
  dialogTitle.value = '新增角色'
  formData.id = null
  formData.name = ''
  formData.code = ''
  formData.data_scope = 'self'
  formData.description = ''
  dialogVisible.value = true
}

const handleEdit = (row) => {
  dialogTitle.value = '编辑角色'
  formData.id = row.id
  formData.name = row.name
  formData.code = row.code
  formData.data_scope = row.data_scope || 'self'
  formData.description = row.description
  dialogVisible.value = true
}

const handleSubmit = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  submitLoading.value = true
  try {
    if (formData.id) {
      await updateRole(formData.id, {
        name: formData.name,
        description: formData.description,
        data_scope: formData.data_scope
      })
      ElMessage.success('更新成功')
    } else {
      await createRole({
        name: formData.name,
        code: formData.code || undefined,
        data_scope: formData.data_scope,
        description: formData.description
      })
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
    ElMessage.error(error?.message || '操作失败')
  } finally {
    submitLoading.value = false
  }
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该角色吗？', '提示', { type: 'warning' })
    await deleteRole(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error?.message || '删除失败')
    }
  }
}

const handlePermission = async (row) => {
  currentRole.value = row
  permissionScope.value = row.data_scope || 'self'
  try {
    const res = await getRolePermissions(row.id)
    // 只回显叶子节点，父节点由 el-tree 自动关联半选
    checkedKeys.value = res.permissions || []
  } catch (error) {
    console.error(error)
    checkedKeys.value = []
  }
  permissionVisible.value = true
  await nextTick()
  if (treeRef.value) treeRef.value.setCheckedKeys(checkedKeys.value)
}

const handlePermissionSubmit = async () => {
  if (!currentRole.value) return
  permissionLoading.value = true
  try {
    // 仅保存叶子节点（父节点 id 不代表权限）
    const parentIds = new Set(permissionData.value.map(n => n.id))
    const checked = (treeRef.value?.getCheckedKeys(true) || []).filter(k => !parentIds.has(k))
    await updateRolePermissions(currentRole.value.id, {
      permissions: checked,
      data_scope: permissionScope.value
    })
    ElMessage.success('权限设置成功')
    permissionVisible.value = false
    fetchData()
  } catch (error) {
    console.error(error)
    ElMessage.error(error?.message || '设置失败')
  } finally {
    permissionLoading.value = false
  }
}

const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleDateString('zh-CN')
}

onMounted(() => {
  fetchData()
})
</script>

<style scoped>
.role-list { padding: 20px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
</style>
