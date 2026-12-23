/**
 * 【文件说明】提供只读的公司和项目范围，统一范围校验与离开确认。
 * 【上游调用】开发工作台页面和弹窗
 * 【模块依赖】Vue、stores/workspace
 * 【应用场景】限制项目数据访问范围，切换时刷新列表并丢弃过期结果。
 */
import { onScopeDispose, readonly } from "vue";
import { useWorkspaceStore } from "@/app/stores/workspace";

export function useProjectScope() {
  const store = useWorkspaceStore();
  store.requireScope("projects");
  const company = () => store.activeCompanyName;
  const project = () => store.activeProjectId;

  return {
    get activeCompanyName() { return company(); },
    get activeProjectId() { return project(); },
    get activeProject() { return store.activeProject && readonly(store.activeProject); },
    get companyProjects() { return readonly(store.companyProjects); },
    get loading() { return store.loading; },
    get error() { return store.error; },
    loadScope: store.loadScope,
    // 分别监听两个标量，避免项目选项刷新但范围未变时重置编辑器。
    sources: [company, project] as const,
    matches(companyName: string, projectId: string | null) {
      return companyName === company() && projectId === project();
    },
  };
}

export function useProjectScopeGuard(canLeave: () => Promise<boolean>) {
  const release = useWorkspaceStore().registerScopeGuard(canLeave);
  onScopeDispose(release);
}
