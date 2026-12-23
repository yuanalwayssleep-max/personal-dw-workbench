/**
 * 【文件说明】区分跨公司表单选项与管理页面的数据刷新。
 * 【上游调用】公司、项目和代码仓库管理、模型管理、开发任务弹窗、useCompanyFields
 * 【模块依赖】Vue、stores/workspace
 * 【应用场景】为表单提供可选项目，保存后刷新相关工作区数据。
 */
import { readonly } from "vue";
import { useWorkspaceStore } from "@/app/stores/workspace";

export function useWorkspaceOptions() {
  const store = useWorkspaceStore();
  store.requireScope("projects");
  return {
    get companyOptions() { return store.companyOptions.slice(); },
    get managedProjects() { return readonly(store.managedProjects); },
  };
}

export function useCompanyManagement() {
  const store = useWorkspaceStore();
  store.requireScope("companies");
  return { rows: () => store.managedCompanies, refresh: store.refreshCompanies };
}

// 仓库删除会由数据库自动解绑项目，无需为仓库列表预加载工作区。
export function useProjectInvalidation() {
  return useWorkspaceStore().invalidateProjects;
}

export function useProjectManagement() {
  const store = useWorkspaceStore();
  store.requireScope("environments");
  return {
    rows: () => store.managedProjects,
    refresh: store.refreshProjects,
    get companyOptions() { return store.companyOptions.slice(); },
    get managedEnvironments() { return readonly(store.managedEnvironments); },
  };
}
