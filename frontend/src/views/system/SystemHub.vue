<template>
  <div class="system-hub">
    <el-card v-if="visibleTabs.length" shadow="never" class="hub-card">
      <el-tabs v-model="activeTab" class="hub-tabs">
        <el-tab-pane
          v-for="item in visibleTabs"
          :key="item.name"
          :label="item.label"
          :name="item.name"
          lazy
        >
          <component :is="item.component" />
        </el-tab-pane>
      </el-tabs>
    </el-card>
    <el-empty v-else description="暂无系统设置访问权限" />
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import UserList from '@/views/system/UserList.vue'
import RoleList from '@/views/system/RoleList.vue'
import OperationLog from '@/views/system/OperationLog.vue'
import BackupList from '@/views/system/BackupList.vue'
import FieldDefs from '@/views/system/FieldDefs.vue'
import BaseData from '@/views/basedata/BaseData.vue'

const userStore = useUserStore()

// 系统设置聚合页页签定义（按各子页原有权限点过滤）
const tabs = [
  { name: 'users', label: '用户管理', perm: 'system_user:view', component: UserList },
  { name: 'roles', label: '角色管理', perm: 'system_role:view', component: RoleList },
  { name: 'logs', label: '操作日志', perm: 'system_log:view', component: OperationLog },
  { name: 'backups', label: '数据备份', perm: 'system_backup:view', component: BackupList },
  { name: 'field-defs', label: '字段管理', perm: 'system_field:view', component: FieldDefs },
  { name: 'basedata', label: '基础数据', perm: 'basedata:view', component: BaseData }
]

const visibleTabs = computed(() => tabs.filter(item => userStore.can(item.perm)))
const activeTab = ref('')

// 默认激活第一个有权限的页签；权限变化时自动校正
watch(visibleTabs, (list) => {
  if (!list.some(item => item.name === activeTab.value)) {
    activeTab.value = list[0]?.name || ''
  }
}, { immediate: true })
</script>

<style scoped>
.system-hub {
  padding: 0;
}

.hub-card {
  border: 1px solid #e4e8e0;
  border-radius: 4px;
  box-shadow: none;
}

.hub-card :deep(.el-card__body) {
  padding: 12px 16px 16px;
}

.hub-tabs :deep(.el-tabs__content) {
  padding-top: 8px;
}
</style>
