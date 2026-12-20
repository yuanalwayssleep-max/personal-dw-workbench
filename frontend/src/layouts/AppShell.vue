<script setup lang="ts">
/**
 * 【文件说明】管理登录后的工作区、侧栏、全局选择器和账号入口。
 * 【上游调用】App.vue
 * 【模块依赖】Element Plus、Vue Router、Pinia、useAuthStore、useWorkspaceStore、AccountMenu
 * 【应用场景】按账号权限展示菜单，进入工作室时加载数据，离开时释放工作区。
 */
import { computed, onMounted, onUnmounted, ref } from "vue";
import { getActivePinia } from "pinia";
import AccountMenu from "./AccountMenu.vue";
import { useCompactScreen } from "@/composables/useCompactScreen";
import { useRoute, useRouter } from "vue-router";
import { pages, type SectionKey } from "@/router/routes";
import { useAuthStore } from "@/stores/auth";
import { useWorkspaceStore } from "@/stores/workspace";
import {
  ChatDotRound,
  DataAnalysis,
  Document,
  Expand,
  Files,
  Fold,
  HomeFilled,
  Monitor,
  Search,
  Setting,
  Timer,
} from "@element-plus/icons-vue";

const pinia = getActivePinia()!;
const auth = useAuthStore(pinia);
const workspace = useWorkspaceStore(pinia);
onMounted(workspace.loadAll);
onUnmounted(() => {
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

const groups = {
  home: { icon: HomeFilled },
  "data-qa": { icon: ChatDotRound },
  requirement: { icon: Document },
  sql: { icon: Monitor, label: "模型开发" },
  scheduling: { icon: Timer, label: "任务调度" },
  incident: { icon: Search, label: "问题溯源" },
  support: { icon: Files, label: "知识库" },
  settings: { icon: Setting, label: "系统设置" },
} satisfies Record<SectionKey, { icon: typeof Monitor; label?: string }>;

const sections = computed(() => {
  const visiblePages = pages.filter(({ meta }) => !("admin" in meta && meta.admin) || auth.isAdmin);
  return (Object.keys(groups) as SectionKey[]).map((key) => {
    const group = groups[key];
    const items = visiblePages.filter((page) => page.meta.section === key);
    return { key, icon: group.icon, label: "label" in group ? group.label : items[0].meta.title, items };
  });
});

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
      <ElRow class="toolbar" align="middle">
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
        <div class="switchers">
          <ElText>公司</ElText>
          <ElSelect aria-label="公司" :model-value="workspace.activeCompanyName"
            @update:model-value="workspace.switchScope('company', $event)" placeholder="选择公司">
            <ElOption v-for="name in workspace.companyOptions" :key="name" :label="name" :value="name" />
          </ElSelect>
          <ElText>项目</ElText>
          <ElSelect
            aria-label="项目"
            :model-value="workspace.activeProjectId"
            @update:model-value="workspace.switchScope('project', $event)"
            :disabled="!workspace.companyProjects.length"
            :placeholder="workspace.companyProjects.length ? '选择项目' : '当前公司暂无项目'"
          >
            <ElOption
              v-for="project in workspace.companyProjects"
              :key="project.id"
              :label="project.name"
              :value="project.id"
            />
          </ElSelect>
        </div>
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
              v-if="section.items.length === 1"
              :index="section.items[0].name"
              :route="{ name: section.items[0].name }"
            >
              <ElIcon><component :is="section.icon" /></ElIcon>
              <template #title>{{ section.label }}</template>
            </ElMenuItem>
            <ElSubMenu v-else :index="'section-' + section.key">
              <template #title>
                <ElIcon><component :is="section.icon" /></ElIcon>
                <span>{{ section.label }}</span>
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
        <div class="stack">
          <ElAlert v-if="workspace.error" type="error" :title="workspace.error" show-icon @close="workspace.error = null" />
          <slot />
        </div>
      </ElMain>
    </ElContainer>
  </ElContainer>
</template>

<style scoped>
.workbench {
  min-height: 100vh;
  background: var(--el-bg-color-page);
}
.app-header {
  --el-header-padding: 14px 20px;
  border-bottom: var(--el-border);
}
.switchers {
  margin-left: auto;
  flex: 0 1 466px;
  min-width: 290px;
  display: grid;
  grid-template-columns: auto minmax(0, 180px) auto minmax(0, 200px);
  gap: 10px;
}
.workbench--compact .switchers {
  order: 1;
  flex-basis: 100%;
  min-width: 0;
  grid-template-columns: auto minmax(0, 1fr) auto minmax(0, 1fr);
}
.navigation {
  border-right: var(--el-border);
  background: linear-gradient(var(--el-bg-color-page), var(--app-gradient-light) 50%, var(--el-bg-color-page));
}
.navigation :deep(.el-menu) {
  --el-menu-bg-color: transparent;
  border-right: 0;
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
