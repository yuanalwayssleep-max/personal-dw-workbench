<script setup lang="ts">
/**
 * 【页面名称】数据库管理
 * 【页面路径】环境管理->数据库管理
 * 【页面业务场景描述】按名称筛选当前环境的连接，查看类型、地址和更新时间，选择、新增或确认删除连接。
 */
import { computed, ref } from "vue";
import SidebarList from "@/shared/components/list-detail/SidebarList.vue";
import SidebarListItem from "@/shared/components/list-detail/SidebarListItem.vue";
import { databaseTypes, type DatabaseConnection } from "@/modules/environment/api/databaseConnections";

const props = defineProps<{
  rows: DatabaseConnection[];
  selectedId?: number;
  loading: boolean;
  disabled: boolean;
}>();
defineEmits<{ select: [row?: DatabaseConnection]; remove: [row: DatabaseConnection] }>();
const search = ref("");
const filtered = computed(() => {
  const text = search.value.trim().toLowerCase();
  return props.rows.filter(row => row.connName.toLowerCase().includes(text));
});
const dateTime = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
});
</script>

<template>
  <SidebarList v-model:search="search" item-name="连接" create-label="新增连接"
    :count-text="`共 ${filtered.length} 个连接`" :loading="loading" :create-disabled="disabled" @create="$emit('select')">
    <SidebarListItem v-for="row in filtered" :key="row.id" item-name="连接" :label="row.connName"
      :selected="selectedId === row.id" :disabled="disabled" :delete-message="`确认删除连接“${row.connName}”吗？`"
      @select="$emit('select', row)" @remove="$emit('remove', row)">
      <template #details>
        <ElRow class="address" align="middle">
          <ElTag size="small" type="info" disable-transitions>{{ databaseTypes[row.dbType].label }}</ElTag>
          <ElText size="small" truncated :title="row.host">{{ row.host }}</ElText>
        </ElRow>
        <ElText size="small" type="info">更新于 {{ dateTime.format(new Date(row.updatedAt)) }}</ElText>
      </template>
    </SidebarListItem>
    <ElEmpty v-if="!loading && !filtered.length" :image-size="54"
      :description="search.trim() ? '未找到匹配的连接' : '暂无连接'" />
  </SidebarList>
</template>

<style scoped>
.address { gap: 6px; flex-wrap: nowrap; }
.address .el-tag { flex-shrink: 0; }
</style>
