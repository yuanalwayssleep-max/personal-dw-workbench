/**
 * 【文件说明】根据当前路由维护工作台的页面标签。
 * 【上游调用】AppShell.vue
 * 【模块依赖】Vue Router、页面路由配置
 * 【应用场景】打开、切换或关闭标签，路由取消时保留原标签。
 */
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import type { TabPaneName } from "element-plus";
import { pages, type PageName } from "@/router/routes";

export function usePageTabs() {
  const route = useRoute();
  const router = useRouter();
  const activePage = computed(() => pages.find((page) => page.name === route.name));
  const openNames = ref<PageName[]>(["requirement"]);

  watch(
    activePage,
    (page) => {
      if (page && !openNames.value.includes(page.name)) openNames.value.push(page.name);
    },
    { immediate: true },
  );

  const tabs = computed(() =>
    openNames.value.map((name) => ({
      name,
      label: pages.find((page) => page.name === name)?.meta.title,
      closable: name !== "home" && name !== "requirement",
    })),
  );

  function navigate(name: PageName) {
    return router.push({ name });
  }
  function selectTab(name: TabPaneName) {
    const tab = tabs.value.find((tab) => tab.name === name);
    // 标签高亮跟随成功的路由变更，取消离开时仍选中当前页。
    if (!tab || activePage.value?.name === name) return true;
    void navigate(tab.name);
    return false;
  }
  async function closeTab(name: TabPaneName) {
    const tab = tabs.value.find((tab) => tab.name === name);
    if (!tab?.closable) return;
    const remaining = openNames.value.filter((item) => item !== name);
    if (activePage.value?.name === name) {
      const failure = await router.replace({ name: remaining.at(-1) ?? "requirement" });
      if (failure) return;
    }
    openNames.value = openNames.value.filter((item) => item !== name);
  }
  return { activePage, tabs, navigate, selectTab, closeTab };
}
