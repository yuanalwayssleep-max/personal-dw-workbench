<script setup lang="ts">
/**
 * 【文件说明】统一列表标题、可选搜索框、新建按钮、计数、滚动区域和页脚。
 * 【上游调用】RequirementList.vue、DatabaseConnectionList.vue、DevelopmentWorkbenchPage.vue
 * 【模块依赖】SectionCard、Element Plus
 * 【应用场景】在侧栏搜索和新建记录，列表内容由业务页按需分组或平铺。
 */
import { nextTick, ref } from "vue";
import type { InputInstance } from "element-plus";
import { Plus, Search } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";

const props = defineProps<{
  itemName: string;
  createLabel?: string;
  countText: string;
  search?: string;
  loading: boolean;
  createDisabled?: boolean;
  manualSearch?: boolean;
}>();
const emit = defineEmits<{
  create: [];
  "update:search": [value: string];
  submit: [value: string];
}>();

const searchOpen = ref(!!props.search);
const searchInput = ref<InputInstance>();

async function toggleSearch() {
  searchOpen.value = !searchOpen.value;
  if (searchOpen.value) {
    await nextTick();
    searchInput.value?.focus();
  }
}
</script>

<template>
  <SectionCard
    v-loading="loading" class="sidebar-list list-detail-panel" shadow="never" :title="itemName + '列表'"
  >
    <template v-if="search != null" #actions>
      <ElButton
        text class="list-search-toggle" :icon="Search" :aria-label="'查找' + itemName" :title="'查找' + itemName"
        :aria-expanded="searchOpen" :class="{ active: searchOpen || search }" @click="toggleSearch"
      />
    </template>
    <ElButton v-if="createLabel" class="list-create" round :icon="Plus" :disabled="createDisabled" @click="emit('create')">
      {{ createLabel }}
    </ElButton>
    <ElRow align="middle" justify="space-between" class="list-count">
      <span>{{ countText }}</span>
      <ElButton v-if="manualSearch && (searchOpen || search)" link type="primary" @click="emit('submit', '')">重置</ElButton>
    </ElRow>
    <ElForm v-if="searchOpen && search != null" @submit.prevent="emit('submit', search)">
      <ElInput
        ref="searchInput" :model-value="search" :placeholder="'搜索' + itemName + '名称'"
        :aria-label="'搜索' + itemName + '名称'" :prefix-icon="manualSearch ? undefined : Search" clearable
        @update:model-value="emit('update:search', $event)" @clear="manualSearch && emit('submit', '')"
      >
        <template v-if="manualSearch" #append>
          <ElButton native-type="submit" :icon="Search" aria-label="搜索" title="搜索" />
        </template>
      </ElInput>
    </ElForm>
    <ElScrollbar class="list-rows" :aria-label="itemName + '列表'">
      <slot />
    </ElScrollbar>
    <slot name="footer" />
  </SectionCard>
</template>

<style scoped>
.sidebar-list { height: 100%; box-sizing: border-box; display: flex; flex-direction: column; }
.sidebar-list :deep(.el-card__header) {
  color: var(--el-text-color-primary);
  font-size: var(--el-font-size-medium);
  padding: 16px var(--sidebar-header-padding-right, 16px) 0 16px;
  border: none;
}
.sidebar-list :deep(.el-card__body) {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  gap: 14px;
  padding: 14px 16px 16px;
}
.list-create {
  width: 100%;
  min-height: 40px;
  margin: 0;
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);
  border-color: var(--el-border-color-lighter);
  box-shadow: var(--el-box-shadow-lighter);
  flex-shrink: 0;
}
.list-create:not(:disabled):hover { background: var(--el-fill-color-light); border-color: var(--el-border-color); }
.list-search-toggle { width: 32px; height: 32px; padding: 6px; color: var(--el-text-color-secondary); }
.list-search-toggle :deep(.el-icon) { font-size: 21px; }
.list-search-toggle.active { color: var(--el-color-primary); }
.list-count { color: var(--el-text-color-secondary); font-size: var(--el-font-size-extra-small); }
.list-rows { flex: 1; min-height: 0; }
</style>
