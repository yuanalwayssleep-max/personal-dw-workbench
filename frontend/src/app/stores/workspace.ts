/**
 * 【文件说明】维护工作台数据和当前公司、项目范围。
 * 【上游调用】AppShell.vue、AccountMenu.vue 和各业务页面
 * 【模块依赖】Pinia、公司、项目及环境选项
 * 【应用场景】按页面需要加载和复用选项，切换范围前检查未保存的编辑。
 */
import { useAuthStore } from "./auth";
import { defineStore } from "pinia";
import { computed, onScopeDispose, reactive, ref, watchEffect } from "vue";
import { companies, projects, environments } from "@/app/api/settings";
import { useResource } from "@/shared/composables/useResource";

export const useWorkspaceStore = defineStore("workspace", () => {
  // 先征得当前编辑页的切换许可，再改变公司、项目及其派生范围。
  let scopeGuard: (() => Promise<boolean>) | undefined;
  let disposed = false;
  const switching = ref(false);
  onScopeDispose(() => {
    disposed = true;
    scopeGuard = undefined;
  });
  function registerScopeGuard(guard: () => Promise<boolean>) {
    scopeGuard = guard;
    return () => {
      if (scopeGuard === guard) scopeGuard = undefined;
    };
  }
  async function canLeaveWorkspace() {
    return !scopeGuard || await scopeGuard();
  }
  async function switchScope(scope: "company" | "project", value: string) {
    if (disposed || switching.value) return;
    const field = scope === "company" ? activeCompanyName : activeProjectId;
    const valid = () => scope === "company" ? companyOptions.value.includes(value)
      : companyProjects.value.some(project => project.id === value);
    if (field.value === value || !valid()) return;
    const guard = scopeGuard;
    const company = activeCompanyName.value;
    const projectId = activeProjectId.value;
    switching.value = true;
    try {
      if (!await canLeaveWorkspace()) return;
      // 确认期间可能已离开页面，或项目已经被移到其他公司。
      if (!disposed && guard === scopeGuard && company === activeCompanyName.value &&
          projectId === activeProjectId.value && valid()) field.value = value;
    } finally {
      switching.value = false;
    }
  }

  const companyQuery = useResource(companies.list, [], false);
  const projectQuery = useResource(projects.list, [], false);
  const environmentQuery = useResource(environments.list, [], false);
  const managedCompanies = companyQuery.data;
  const managedProjects = projectQuery.data;
  const managedEnvironments = environmentQuery.data;
  const auth = useAuthStore();
  const resources = { companies: companyQuery, projects: projectQuery, environments: environmentQuery };
  type Resource = keyof typeof resources;
  const consumers = reactive({ companies: 0, projects: 0, environments: 0 });
  const keys = (Object.keys(resources) as Resource[]).filter(key => key !== "environments" || auth.can("environment.read"));
  const groups: Record<Resource, Resource[]> = {
    companies: ["companies"],
    projects: ["companies", "projects"],
    environments: keys,
  };
  const active = computed(() => keys.filter(key => consumers[key] > 0));
  const loading = computed(() => active.value.some(key => resources[key].loading.value));
  const error = computed(() => {
    for (const key of active.value) {
      const message = resources[key].error.value;
      if (message) return message;
    }
    return "";
  });

  // 空列表也是有效缓存。失败项可单独重试，并发读取由 useResource 合并。
  const requested = new Set<Resource>();
  async function loadScope() {
    await Promise.all(active.value.map(key => {
      const query = resources[key];
      if (requested.has(key) && !query.loading.value && !query.error.value) return;
      requested.add(key);
      return query.load();
    }));
  }
  function requireScope(scope: Resource) {
    // 项目以公司为范围，环境还要按当前项目过滤。同页多个调用方可独立释放。
    const needed = groups[scope];
    for (const key of needed) consumers[key]++;
    onScopeDispose(() => {
      for (const key of needed) consumers[key]--;
    });
    void loadScope();
  }
  async function refresh(keysToRefresh: Resource[]) {
    await Promise.all(keysToRefresh.map(key => {
      requested.add(key);
      return resources[key].refresh();
    }));
  }
  function invalidateProjects() {
    if (disposed) return;
    if (consumers.projects || projectQuery.loading.value) void refresh(["projects"]);
    else requested.delete("projects");
  }
  const refreshCompanies = () => refresh(keys);
  const refreshProjects = () => refresh(keys.filter(key => key !== "companies"));
  const activeCompanyName = ref("");
  const activeProjectId = ref<string | null>(null);
  const companyOptions = computed(() => managedCompanies.value.map((item) => item.companyName));
  const companyProjects = computed(() =>
    managedProjects.value.filter((item) => item.companyName === activeCompanyName.value),
  );
  const activeProject = computed(() => {
    if (!activeProjectId.value) {
      return null;
    }

    return companyProjects.value.find((item) => item.id === activeProjectId.value) ?? null;
  });
  const companyScopedEnvironments = computed(() => {
    // 公司和环境可能先于项目返回，等待项目范围确定后再选默认环境。
    if (loading.value || error.value) return [];
    return managedEnvironments.value.filter(item => item.company_name === activeCompanyName.value);
  });
  const scopedEnvironments = computed(() => {
    if (!activeProject.value || !activeProject.value.environmentIds.length) {
      return companyScopedEnvironments.value;
    }

    const allowedIds = new Set(activeProject.value.environmentIds);
    return companyScopedEnvironments.value.filter((item) => allowedIds.has(item.id));
  });
  const scopedEnvironmentIds = computed(() => new Set(scopedEnvironments.value.map((item) => item.id)));
  const defaultEnvironmentId = computed(() => scopedEnvironments.value[0]?.id ?? null);
  watchEffect(() => {
    if (!companyOptions.value.includes(activeCompanyName.value)) {
      activeCompanyName.value = companyOptions.value[0] ?? "";
    }
  });

  watchEffect(() => {
    const projects = companyProjects.value;
    if (!projects.some((project) => project.id === activeProjectId.value)) {
      activeProjectId.value = projects[0]?.id ?? null;
    }
  }, { flush: "sync" });

  return {
    managedCompanies, managedProjects, managedEnvironments, activeCompanyName, activeProjectId,
    switching, loading, error, companyOptions, companyProjects, activeProject, companyScopedEnvironments, scopedEnvironments,
    scopedEnvironmentIds, defaultEnvironmentId, registerScopeGuard, canLeaveWorkspace, switchScope,
    requireScope, loadScope, refreshCompanies, refreshProjects, invalidateProjects,
  };
});
