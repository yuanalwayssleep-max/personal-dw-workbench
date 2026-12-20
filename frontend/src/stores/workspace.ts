/**
 * 【文件说明】维护工作台数据和当前公司、项目范围。
 * 【上游调用】AppShell.vue、AccountMenu.vue 和各业务页面
 * 【模块依赖】Pinia、工作台各业务接口
 * 【应用场景】按所选范围展示环境和业务数据，切换前检查未保存的编辑。
 */
import { defineStore } from "pinia";
import { computed, ref, watchEffect } from "vue";
import { getDashboard } from "@/api/dashboard";
import { companies, projects, environments } from "@/api/settings";
import { standards, glossaries, metrics, listNotes } from "@/api/knowledge";
import { incidents as incidentApi } from "@/api/incidents";
import { models, sqlAssets as sqlApi } from "@/api/modeling";
import type {
  BusinessGlossary,
  DashboardHomeData,
  Environment,
  Incident,
  KnowledgeNote,
  KnowledgeStandard,
  ManagedCompany,
  MetricDefinition,
  WorkspaceProject,
  WarehouseModel,
  SqlAsset,
} from "@/types/api";

const incidentStatusMap: Record<string, string> = {
  open: "新建",
  investigating: "排查中",
  pending_verify: "待验证",
  resolved: "已解决",
  closed: "已关闭",
};

export const useWorkspaceStore = defineStore("workspace", () => {
  // 先征得当前编辑页的切换许可，再改变公司、项目及其派生范围。
  let scopeGuard: (() => Promise<boolean>) | undefined;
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
    const field = scope === "company" ? activeCompanyName : activeProjectId;
    if (field.value !== value && await canLeaveWorkspace()) field.value = value;
  }

  const dashboard = ref<DashboardHomeData | null>(null);
  const managedCompanies = ref<ManagedCompany[]>([]);
  const managedProjects = ref<WorkspaceProject[]>([]);
  const managedEnvironments = ref<Environment[]>([]);
  const activeCompanyName = ref("");
  const activeProjectId = ref<string | null>(null);
  const sqlAssets = ref<SqlAsset[]>([]);
  const incidents = ref<Incident[]>([]);
  const notes = ref<KnowledgeNote[]>([]);
  const knowledgeStandards = ref<KnowledgeStandard[]>([]);
  const businessGlossaries = ref<BusinessGlossary[]>([]);
  const metricDefinitions = ref<MetricDefinition[]>([]);
  const warehouseModels = ref<WarehouseModel[]>([]);
  const loading = ref(true);
  const error = ref<string | null>(null);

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
  const companyScopedEnvironments = computed(() =>
    managedEnvironments.value.filter((item) => item.company_name === activeCompanyName.value),
  );
  const scopedEnvironments = computed(() => {
    if (!activeProject.value || !activeProject.value.environmentIds.length) {
      return companyScopedEnvironments.value;
    }

    const allowedIds = new Set(activeProject.value.environmentIds);
    return companyScopedEnvironments.value.filter((item) => allowedIds.has(item.id));
  });
  const scopedEnvironmentIds = computed(() => new Set(scopedEnvironments.value.map((item) => item.id)));
  const scopedSqlAssets = computed(() =>
    sqlAssets.value.filter((item) => scopedEnvironmentIds.value.has(item.environment_id)),
  );
  const scopedIncidents = computed(() =>
    incidents.value.filter((item) => scopedEnvironmentIds.value.has(item.environment_id)),
  );
  const scopedNotes = computed(() =>
    notes.value.filter((item) => item.environment_id === null || scopedEnvironmentIds.value.has(item.environment_id)),
  );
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
  });

  async function loadAll() {
    loading.value = true;
    error.value = null;
    try {
      const [
        dashboardData,
        companiesData,
        projectsData,
        environmentsData,
        sqlAssetData,
        incidentData,
        noteData,
        standardData,
        glossaryData,
        metricData,
        modelData,
      ] = await Promise.all([
        getDashboard(),
        companies.list(),
        projects.list(),
        environments.list(),
        sqlApi.list(),
        incidentApi.list(),
        listNotes(),
        standards.list(),
        glossaries.list(),
        metrics.list(),
        models.list(),
      ]);
      dashboard.value = dashboardData;
      managedCompanies.value = companiesData;
      managedProjects.value = projectsData;
      managedEnvironments.value = environmentsData;
      sqlAssets.value = sqlAssetData;
      incidents.value = incidentData.map((item) => ({
        ...item,
        status: incidentStatusMap[item.status] ?? item.status,
      }));
      notes.value = noteData;
      knowledgeStandards.value = standardData;
      businessGlossaries.value = glossaryData;
      metricDefinitions.value = metricData;
      warehouseModels.value = modelData;
    } catch (requestError) {
      const message = requestError instanceof Error ? requestError.message : "工作台数据加载失败。";
      error.value = message;
    } finally {
      loading.value = false;
    }
  }

  return {
    dashboard,
    managedCompanies,
    managedProjects,
    managedEnvironments,
    activeCompanyName,
    activeProjectId,
    sqlAssets,
    incidents,
    notes,
    knowledgeStandards,
    businessGlossaries,
    metricDefinitions,
    warehouseModels,
    loading,
    error,
    companyOptions,
    companyProjects,
    activeProject,
    scopedEnvironments,
    scopedSqlAssets,
    scopedIncidents,
    scopedNotes,
    defaultEnvironmentId,
    registerScopeGuard,
    canLeaveWorkspace,
    switchScope,
    loadAll,
  };
});
