/**
 * 【文件说明】声明页面路径、菜单分组与权限，避免布局依赖懒加载文件。
 * 【上游调用】路由模块、AppShell.vue
 * 【模块依赖】Vue Router 路由类型
 * 【应用场景】按访问路径加载页面，并同步菜单标题。
 */
import type { RouteRecordRaw } from "vue-router";

export const pages = [
  {
    name: 'development_workbench',
    path: '/development',
    meta: { permission: "workbench.read", title: '开发任务管理', section: 'development' },
  },
  {
    name: "home",
    path: "/home",
    meta: { permission: "home.read", title: "首页", section: "home" },
  },
  {
    name: "data_qa",
    path: "/data-qa",
    meta: { permission: "qa.read", title: "智能问答", section: "data-qa" },
  },
  {
    name: "project_management",
    path: "/settings/projects",
    meta: { permission: "project.read", title: "项目列表", section: "project" },
  },
  {
    name: "code_repo",
    path: "/knowledge/code-repos",
    meta: { permission: "repo.read", title: "代码仓库", section: "project" },
  },
  {
    name: "model_catalog",
    path: "/modeling/models",
    meta: { permission: "warehouse.read", title: "模型管理", section: "sql" },
  },
  {
    name: "model_sql",
    path: "/modeling/sql",
    meta: { permission: "sql.read", title: "SQL管理", section: "sql" },
  },
  {
    name: "settings",
    path: "/settings/companies",
    meta: { permission: "company.read", title: "公司管理", section: "settings" },
  },
  {
    name: "prompt_management",
    path: "/settings/prompts",
    meta: { permission: "prompt.read", title: "提示词管理", section: "settings" },
  },
  {
    name: "llm_model_management",
    path: "/settings/llm-models",
    meta: { permission: "llm_model.read", title: "模型管理", section: "settings" },
  },
  {
    name: "agent_architecture",
    path: "/agents/architecture",
    meta: { permission: "model_log.read", title: "Agent 架构图", section: "agent" },
  },
  {
    name: "model_logs",
    path: "/settings/model-logs",
    meta: { permission: "model_log.read", title: "模型调度日志", section: "agent" },
  },
  {
    name: "standard",
    path: "/knowledge/standards",
    meta: { permission: "knowledge.read", title: "规范标准", section: "support" },
  },
  {
    name: "business",
    path: "/knowledge/glossaries",
    meta: { permission: "knowledge.read", title: "业务口径", section: "support" },
  },
  {
    name: "metric",
    path: "/knowledge/metrics",
    meta: { permission: "knowledge.read", title: "指标体系", section: "support" },
  },
  {
    name: "routing",
    path: "/settings/environments",
    meta: { permission: "server.read", title: "服务器管理", section: "environment" },
  },
  {
    name: "database_management",
    path: "/settings/environments/databases",
    meta: { permission: "database.read", title: "数据库管理", section: "environment" },
  },
  {
    name: "docker_image_management",
    path: "/settings/environments/docker-images",
    meta: { permission: "image.read", title: "Docker 镜像管理", section: "environment" },
  },
  {
    name: "sandbox_management",
    path: "/settings/environments/sandboxes",
    meta: { permission: "sandbox.read", title: "沙箱管理", section: "environment" },
  },
  {
    name: "admin-users",
    path: "/admin/users",
    meta: { permission: "users.read", title: "用户管理", section: "settings" },
  },
] as const satisfies readonly Pick<RouteRecordRaw, "name" | "path" | "meta">[];

export type PageName = (typeof pages)[number]["name"];
export type SectionKey = (typeof pages)[number]["meta"]["section"];
