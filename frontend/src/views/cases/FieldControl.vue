<template>
  <!-- 计算字段：只读展示 -->
  <el-input v-if="def.is_computed" :model-value="computedText" disabled />

  <!-- 多行文本 / 超长脏数据 / 非标准日期：用文本框，避免日期控件丢值 -->
  <el-input
    v-else-if="useTextarea"
    type="textarea"
    :autosize="{ minRows: 2, maxRows: 12 }"
    :model-value="modelValue"
    :placeholder="placeholder"
    @update:model-value="emitVal"
  />

  <!-- 标准日期：日历选择器 -->
  <el-date-picker
    v-else-if="dateOk"
    :model-value="modelValue || null"
    type="date"
    value-format="YYYY-MM-DD"
    format="YYYY-MM-DD"
    placeholder="选择日期"
    style="width: 100%"
    @update:model-value="emitDate"
  />

  <!-- 有选项的下拉字段 -->
  <el-select
    v-else-if="isSelect"
    :model-value="modelValue"
    clearable
    filterable
    :placeholder="placeholder"
    style="width: 100%"
    @update:model-value="emitVal"
  >
    <el-option v-for="o in def.options" :key="o" :label="o" :value="o" />
  </el-select>

  <!-- 其余按单行文本 -->
  <el-input
    v-else
    :model-value="modelValue"
    :placeholder="placeholder"
    @update:model-value="emitVal"
  />
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  def: { type: Object, required: true },
  modelValue: { type: String, default: '' },
  computedText: { type: String, default: '' }
})
const emit = defineEmits(['update:modelValue'])

const val = computed(() => props.modelValue ?? '')
const placeholder = computed(() => {
  const t = props.def.field_type
  if (t === 'date') return 'YYYY-MM-DD'
  if (t === 'select' && Array.isArray(props.def.options) && props.def.options.length) return '请选择'
  if (t === 'number') return '请输入数字'
  return props.def.help_text ? props.def.help_text.slice(0, 24) : '请输入'
})

// 日期字段：只有空值或标准 YYYY-MM-DD 才用日历控件，其余（如 "2026年3月"、脏数据长文）退回文本框
const dateOk = computed(() => {
  if (props.def.field_type !== 'date') return false
  return val.value === '' || /^\d{4}-\d{2}-\d{2}$/.test(val.value)
})
const useTextarea = computed(() => {
  if (props.def.field_type === 'textarea') return true
  // 日期字段里混进的长文/多行脏数据：用文本域；短的（如「2025年3月5日」）用单行输入框或直接规范化
  if (props.def.field_type === 'date' && !dateOk.value) {
    return val.value.includes('\n') || val.value.length > 40
  }
  return false
})
const isSelect = computed(() => {
  return props.def.field_type === 'select' && Array.isArray(props.def.options) && props.def.options.length > 0
})

function emitVal(v) {
  emit('update:modelValue', v === null || v === undefined ? '' : String(v))
}
function emitDate(v) {
  emit('update:modelValue', v || '')
}
</script>
