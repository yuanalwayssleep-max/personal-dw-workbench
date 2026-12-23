<script setup lang="ts">
/**
 * 【文件说明】提供可以收起侧栏的列表与详情双栏布局。
 * 【上游调用】DatabaseManagementPage.vue、DevelopmentWorkbenchPage.vue
 * 【模块依赖】Element Plus、useCompactScreen、layout.css
 * 【应用场景】桌面端并排浏览列表和详情，窄屏通过抽屉切换记录。
 */
import { computed } from "vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";

const props = defineProps<{ listTitle: string }>();
const drawerOpen = defineModel<boolean>("drawerOpen", { default: false });
const compact = useCompactScreen();
const collapsed = defineModel<boolean>("collapsed", { default: false });
const expanded = computed(() => compact.value ? drawerOpen.value : !collapsed.value);
const toggleLabel = computed(() =>
  (compact.value ? "打开" : collapsed.value ? "展开" : "收起") + props.listTitle,
);

function toggleList() {
  if (compact.value) drawerOpen.value = !drawerOpen.value;
  else collapsed.value = !collapsed.value;
}
</script>

<template>
  <div class="list-detail-layout workspace-fill" :class="{ 'list-detail-layout--collapsed': collapsed }">
    <ElButton
      text class="sidebar-toggle" :aria-label="toggleLabel" :title="toggleLabel"
      :aria-expanded="expanded" @click="toggleList"
    >
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <rect x="3" y="3.5" width="18" height="17" rx="4" stroke="currentColor" stroke-width="1.8" />
        <path d="M9 4v16" stroke="currentColor" stroke-width="1.8" />
      </svg>
    </ElButton>
    <ElDrawer
      v-if="compact" v-model="drawerOpen" :title="listTitle" direction="ltr" size="min(340px, 90vw)"
      class="list-detail-drawer"
    >
      <slot name="list" />
    </ElDrawer>
    <aside v-else-if="!collapsed" :aria-label="listTitle">
      <slot name="list" />
    </aside>
    <slot />
  </div>
</template>

<style scoped>
.sidebar-toggle {
  position: absolute;
  left: -16px;
  top: -16px;
  z-index: 1;
  padding: 6px;
  width: 32px;
  height: 32px;
  color: var(--el-text-color-primary);
}
.workbench--compact .sidebar-toggle { left: -6px; top: -6px; }
</style>
