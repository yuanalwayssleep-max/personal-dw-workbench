/**
 * 【文件说明】声明页面路由、菜单分组与懒加载入口。
 * 【上游调用】路由模块、AppShell.vue、usePageTabs.ts
 * 【模块依赖】Vue Router 和业务页面
 * 【应用场景】按访问路径加载页面，并同步菜单和标签标题。
 */
import type { RouteRecordRaw } from "vue-router";

export const pages = [
  {
    name: "home",
    path: "/home",
    component: () => import("@/views/home/WorkbenchPage.vue"),
    meta: { title: "工作台", section: "home" },
  },
  {
    name: "data_qa",
    path: "/data-qa",
    component: () => import("@/views/data-qa/DataQaPage.vue"),
    meta: { title: "智能问答", section: "data-qa" },
  },
  {
    name: "requirement",
    path: "/requirements",
    component: () => import("@/views/requirement/RequirementAnalysisPage.vue"),
    meta: { title: "需求分析", section: "requirement" },
  },
  {
    name: "model_catalog",
    path: "/modeling/models",
    component: () => import("@/views/modeling/ModelManagementPage.vue"),
    meta: { title: "模型管理", section: "sql" },
  },
  {
    name: "model_sql",
    path: "/modeling/sql",
    component: () => import("@/views/modeling/SqlManagementPage.vue"),
    meta: { title: "SQL管理", section: "sql" },
  },
  {
    name: "task_config",
    path: "/scheduling/tasks",
    component: () => import("@/views/scheduling/TaskConfigManagementPage.vue"),
    meta: { title: "任务配置", section: "scheduling" },
  },
  {
    name: "cron_job",
    path: "/scheduling/cron-jobs",
    component: () => import("@/views/scheduling/CronJobManagementPage.vue"),
    meta: { title: "定时任务", section: "scheduling" },
  },
  {
    name: "cards",
    path: "/incidents",
    component: () => import("@/views/incidents/IncidentCardsPage.vue"),
    meta: { title: "问题卡片", section: "incident" },
  },
  {
    name: "timeline",
    path: "/incidents/timeline",
    component: () => import("@/views/incidents/IncidentTimelinePage.vue"),
    meta: { title: "回溯时间线", section: "incident" },
  },
  {
    name: "standard",
    path: "/knowledge/standards",
    component: () => import("@/views/knowledge/DataStandardPage.vue"),
    meta: { title: "规范标准", section: "support" },
  },
  {
    name: "business",
    path: "/knowledge/glossaries",
    component: () => import("@/views/knowledge/BusinessGlossaryPage.vue"),
    meta: { title: "业务口径", section: "support" },
  },
  {
    name: "metric",
    path: "/knowledge/metrics",
    component: () => import("@/views/knowledge/MetricDefinitionPage.vue"),
    meta: { title: "指标体系", section: "support" },
  },
  {
    name: "code_repo",
    path: "/knowledge/code-repos",
    component: () => import("@/views/knowledge/CodeRepoManagementPage.vue"),
    meta: { title: "代码仓库知识库", section: "support" },
  },
  {
    name: "settings",
    path: "/settings/companies",
    component: () => import("@/views/settings/CompanyManagementPage.vue"),
    meta: { title: "公司管理", section: "settings" },
  },
  {
    name: "routing",
    path: "/settings/environments",
    component: () => import("@/views/settings/EnvironmentManagementPage.vue"),
    meta: { title: "环境管理", section: "settings" },
  },
  {
    name: "project_management",
    path: "/settings/projects",
    component: () => import("@/views/settings/ProjectManagementPage.vue"),
    meta: { title: "项目管理", section: "settings" },
  },
  {
    name: "admin-users",
    path: "/admin/users",
    component: () => import("@/views/admin/UserManagementPage.vue"),
    meta: { title: "用户管理", section: "settings", admin: true },
  },
] as const satisfies readonly RouteRecordRaw[];

export type PageName = (typeof pages)[number]["name"];
export type SectionKey = (typeof pages)[number]["meta"]["section"];
