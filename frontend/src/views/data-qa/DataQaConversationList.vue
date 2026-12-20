<script setup lang="ts">
/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】搜索最近会话，选择历史对话，确认重命名或删除。
 */
import { computed } from "vue";
import SidebarList from "@/components/list-detail/SidebarList.vue";
import SidebarListItem from "@/components/list-detail/SidebarListItem.vue";
import type { Conversation } from "@/types/dataQa";

const props = defineProps<{
  rows: Conversation[];
  selectedId?: number;
  filtered: boolean;
  loading: boolean;
  error: boolean;
  rename: (id: number, title: string) => Promise<boolean>;
}>();
const searchText = defineModel<string>({ required: true });
const emit = defineEmits<{
  search: [keyword: string];
  reload: [];
  create: [];
  select: [row: Conversation];
  remove: [id: number];
}>();

// 接口最多返回最近 50 条，不把截断后的数量当作历史总数。
const countText = computed(() => {
  if (props.error) return "";
  return props.rows.length === 50 ? "最近 50 条会话" : `共 ${props.rows.length} 条会话`;
});
</script>

<template>
  <SidebarList
    v-model:search="searchText" item-name="会话" create-label="新建对话" :count-text="countText"
    :loading="loading" manual-search @submit="emit('search', $event)" @create="emit('create')"
  >
    <ElButton v-if="error" text type="primary" class="reload" @click="emit('reload')">
      会话加载失败，点击重试
    </ElButton>
    <ElEmpty v-else-if="!loading && !rows.length" :description="filtered ? '未找到相关会话' : '暂无会话'" :image-size="64" />
    <div v-else class="history">
      <SidebarListItem
        v-for="row in rows" :key="row.id" item-name="会话" :label="row.title" :selected="selectedId === row.id"
        :max-length="50" :save-name="name => rename(row.id, name)"
        delete-message="删除后该会话的对话记录将不可恢复，确认删除？"
        @select="emit('select', row)" @remove="emit('remove', row.id)"
      />
    </div>
  </SidebarList>
</template>

<style scoped>
.history { border-top: 1px solid var(--el-border-color-lighter); padding-top: 10px; }
.reload { width: 100%; margin-top: 20px; white-space: normal; }
</style>
