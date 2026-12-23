<script setup lang="ts">
/**
 * 【文件说明】管理登录后的工作区、侧栏和账号入口。
 * 【上游调用】App.vue
 * 【模块依赖】Element Plus、Vue Router、Pinia、useAuthStore、useWorkspaceStore、AccountMenu
 * 【应用场景】按账号权限展示菜单，提示当前页面所需的选项错误，离开时释放工作区。
 */
import { computed, onBeforeUnmount, ref } from "vue";
import { getActivePinia } from "pinia";
import AccountMenu from "./AccountMenu.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { useRoute, useRouter } from "vue-router";
import { pages } from "@/app/router/routes";
import { useAuthStore } from "@/app/stores/auth";
import { useWorkspaceStore } from "@/app/stores/workspace";
import { Expand, Fold, DataAnalysis } from "@element-plus/icons-vue";
import { menuSections } from "@/app/router/menu";

const pinia = getActivePinia()!;
const auth = useAuthStore(pinia);
const workspace = useWorkspaceStore(pinia);
onBeforeUnmount(() => {
  // Pinia 的 $dispose 会停止监听，但不会移除内存中缓存的业务数据。
  workspace.$dispose();
  delete pinia.state.value[workspace.$id];
});
const route = useRoute();
const router = useRouter();
const activePage = computed(() => pages.find((page) => page.name === route.name));
const sidebarCollapsed = ref(false);
const compact = useCompactScreen();
const collapsed = computed(() => compact.value || sidebarCollapsed.value);

const sections = computed(() => menuSections(auth.can));

function openSection(index: string) {
  const section = sections.value.find((item) => "section-" + item.key === index);
  if (!collapsed.value && section && section.key !== activePage.value?.meta.section) {
    void router.push({ name: section.items[0].name });
  }
}
</script>

<template>
  <ElContainer direction="vertical" class="workbench" :class="{ 'workbench--compact': compact }">
    <ElHeader class="app-header" height="auto">
      <ElRow class="toolbar" align="middle" justify="space-between">
        <ElSpace>
          <ElIcon color="var(--el-color-primary)" :size="24"><DataAnalysis /></ElIcon>
          <strong>数仓开发工作室</strong>
          <ElButton
            v-if="!compact"
            text
            :icon="sidebarCollapsed ? Expand : Fold"
            :aria-label="sidebarCollapsed ? '展开菜单' : '收起菜单'"
            @click="sidebarCollapsed = !sidebarCollapsed"
          />
        </ElSpace>
        <AccountMenu :compact="compact" />
      </ElRow>
    </ElHeader>
    <ElContainer>
      <ElAside :width="collapsed ? '64px' : '208px'" class="navigation">
        <ElMenu
          :default-active="activePage?.name"
          :collapse="collapsed"
          :collapse-transition="false"
          router
          unique-opened
          @open="openSection"
        >
          <template v-for="section in sections" :key="section.key">
            <ElMenuItem
              v-if="!section.hasSubmenu"
              :index="section.items[0].name"
              :route="{ name: section.items[0].name }"
            >
              <ElIcon><component :is="section.icon" /></ElIcon>
              <template #title>{{ section.label }}</template>
            </ElMenuItem>
            <ElSubMenu v-else :index="'section-' + section.key">
              <template #title>
                <ElIcon><component :is="section.icon" /></ElIcon>
                <span class="navigation-label">{{ section.label }}</span>
              </template>
              <ElMenuItem
                v-for="item in section.items"
                :key="item.name"
                :index="item.name"
                :route="{ name: item.name }"
              >
                {{ item.meta.title }}
              </ElMenuItem>
            </ElSubMenu>
          </template>
        </ElMenu>
      </ElAside>
      <ElMain class="workspace">
        <div class="stack workspace-content">
          <ElAlert v-if="workspace.error" type="error" :title="workspace.error" show-icon :closable="false">
            <ElButton link type="primary" @click="workspace.loadScope()">重试</ElButton>
          </ElAlert>
          <slot />
        </div>
      </ElMain>
    </ElContainer>
  </ElContainer>
</template>

<style scoped>
.workbench {
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--el-bg-color-page);
}
.workbench > .el-container {
  /* 让左右两栏在顶栏下方的剩余高度内各自滚动。 */
  min-height: 0;
}
.app-header {
  --el-header-padding: 10px 20px;
  border-bottom: var(--el-border);
}
.navigation {
  border-right: var(--el-border);
  background: linear-gradient(var(--el-bg-color-page), var(--app-gradient-light) 50%, var(--el-bg-color-page));
}
.navigation :deep(.el-menu) {
  --el-menu-bg-color: transparent;
  --el-menu-item-height: 50px; /* 修改这里 */
  --el-menu-sub-item-height: 50px; /* 保持二级菜单原高度 */
  border-right: 0;
}
.navigation-label {
  min-width: 0;
  white-space: normal;
  line-height: 1.4;
}
.workspace {
  min-width: 0;
  background: var(--app-workspace-bg);
}
.navigation :deep(.el-menu-item.is-active) {
  background: var(--el-color-primary-light-8);
  box-shadow: inset 3px 0 var(--el-color-primary-light-5);
  font-weight: 600;
}
.workbench--compact .workspace {
  --el-main-padding: 10px;
}
.workbench--compact .app-header {
  --el-header-padding: 10px;
}
</style>
