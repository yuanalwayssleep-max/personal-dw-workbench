<script setup lang="ts">
/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】搜索和分页浏览分类需求，选择、新建、重命名或删除需求。
 */
import { computed } from "vue";
import { CircleCheck } from "@element-plus/icons-vue";
import SidebarList from "@/components/list-detail/SidebarList.vue";
import SidebarListItem from "@/components/list-detail/SidebarListItem.vue";
import type { RequirementCategory } from "@/types/requirement";
import { requirementPageSize, type RequirementGroup } from "./useRequirementList";

const props = defineProps<{
  groups: RequirementGroup[];
  selectedId?: number;
  loading: boolean;
  busy: boolean;
  generating: boolean;
  search: string;
}>();
const expandedGroups = defineModel<RequirementCategory[]>("expandedGroups", { required: true });
const promptOpen = defineModel<boolean>("promptOpen", { required: true });
const emit = defineEmits<{
  create: [];
  select: [id: number];
  rename: [id: number, title: string];
  remove: [id: number];
  search: [keyword: string];
  pageChange: [code: RequirementCategory, page: number];
}>();

const total = computed(() => props.groups.reduce((sum, group) => sum + group.total, 0));
</script>

<template>
  <SidebarList
    item-name="需求" create-label="新建需求" :count-text="`共 ${total} 条需求`" :loading="loading"
    :create-disabled="busy" :search="search" @update:search="emit('search', $event)" @create="emit('create')"
  >
    <ElCollapse v-model="expandedGroups" aria-label="需求分类">
      <ElCollapseItem
        v-for="group in groups" :key="group.code" :name="group.code" :title="`${group.label}（${group.completedTotal}/${group.total}）`"
      >
        <SidebarListItem
          v-for="row in group.items" :key="row.id" v-model:prompt-open="promptOpen"
          item-name="需求" :label="row.title" :tooltip="`${row.title}-${row.number}`" :selected="selectedId === row.id"
          :disabled="busy" :actions-disabled="generating" :max-length="200"
          :save-name="name => emit('rename', row.id, name)"
          :delete-message="`确定删除需求“${row.title}”？删除后将从列表移除，历史文档会保留。`"
          @select="emit('select', row.id)" @remove="emit('remove', row.id)"
        >
          <template #prefix>
            <ElIcon v-if="row.status === 'completed' || row.status === 'archived'"
              class="archived-icon" color="var(--el-color-primary)" aria-label="已归档" title="已归档">
              <CircleCheck />
            </ElIcon>
          </template>
        </SidebarListItem>
        <ElEmpty v-if="!group.total && !loading" :image-size="40" :description="search ? '没有匹配的需求' : '暂无需求'" />
        <ElPagination
          v-if="group.total > requirementPageSize" :current-page="group.page" :page-size="requirementPageSize"
          :total="group.total" size="small" layout="prev, pager, next" :pager-count="5"
          @update:current-page="emit('pageChange', group.code, $event)"
        />
      </ElCollapseItem>
    </ElCollapse>
  </SidebarList>
</template>

<style scoped>
.archived-icon { flex-shrink: 0; margin-right: 4px; }
</style>
