/**
 * 【文件说明】提供当前项目的环境范围和当前公司的环境选项。
 * 【上游调用】SQL 管理和数据库管理
 * 【模块依赖】Vue、stores/workspace
 * 【应用场景】按项目过滤数据，数据库管理允许选择同一公司的其他环境。
 */
import { readonly } from "vue";
import { useWorkspaceStore } from "@/app/stores/workspace";

export function useEnvironmentScope() {
  const store = useWorkspaceStore();
  store.requireScope("environments");
  return {
    get loading() { return store.loading; },
    get error() { return store.error; },
    get companyEnvironments() { return readonly(store.companyScopedEnvironments); },
    get scopedEnvironments() { return readonly(store.scopedEnvironments); },
    get defaultEnvironmentId() { return store.defaultEnvironmentId; },
    includes(id: number) { return store.scopedEnvironmentIds.has(id); },
    loadScope: store.loadScope,
  };
}
