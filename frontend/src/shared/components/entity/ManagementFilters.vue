<script setup lang="ts">
/**
 * 【文件说明】统一管理页筛选区布局和查询、重置操作。
 * 【上游调用】通用管理、服务器和代码仓库列表
 * 【模块依赖】Element Plus
 * 【应用场景】本地筛选和服务端分页共用查询栏，字段由调用方提供。
 */
defineProps<{ disabled?: boolean; loading?: boolean }>();
defineEmits<{ search: []; reset: [] }>();
</script>

<template>
  <ElCard class="filter-card">
    <ElForm class="filters" label-width="auto" :disabled="disabled" @submit.prevent="$emit('search')">
      <div class="filter-fields"><slot /></div>
      <div class="filter-actions">
        <ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton>
        <ElButton @click="$emit('reset')">重置</ElButton>
      </div>
    </ElForm>
  </ElCard>
</template>

<style scoped>
.filters {
  display: grid;
  grid-template-columns: 70% 1fr;
  align-items: start;
  gap: 12px;
}
.filter-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
@media (min-width: 901px) {
  .filter-fields :deep(.el-form-item:only-child) { grid-column: 1 / -1; }
}
.filters :deep(.el-form-item) {
  margin: 0;
  min-width: 0;
}
.filter-actions {
  display: flex;
  grid-area: 1 / 2;
  justify-self: end;
}
@media (max-width: 1160px) {
  .filter-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 900px) {
  .filters {
    grid-template-columns: minmax(0, 1fr) max-content;
  }
  .filter-fields {
    display: contents;
  }
  .filter-fields :deep(.el-form-item:not(:first-child)) {
    grid-column: 1 / -1;
  }
}
@media (max-width: 480px) {
  .filter-card {
    --el-card-padding: 10px;
  }
  .filters {
    column-gap: 6px;
  }
  .filter-actions .el-button {
    padding-inline: 6px;
  }
  .filter-actions .el-button + .el-button {
    margin-left: 4px;
  }
}
@media (max-width: 425px) {
  .filter-fields :deep(.el-form-item:first-child) {
    flex-direction: column;
  }
  .filter-actions {
    align-self: end;
  }
}
</style>
