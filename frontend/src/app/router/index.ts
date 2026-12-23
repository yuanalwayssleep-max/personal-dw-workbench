/**
 * 【文件说明】注册路由并按已验证的会话保护工作室页面。
 * 【上游调用】main.ts、登录注册页、忘记密码页
 * 【模块依赖】Vue Router、stores/auth.ts、api/client.ts、Element Plus
 * 【应用场景】恢复登录态、校验管理权限、处理会话过期与站内回跳。
 */
import { safeRedirect } from "@/shared/utils/safeRedirect";
import { nextTick } from "vue";
import { createRouter, createWebHashHistory } from "vue-router";
import { ElMessage } from "element-plus";
import { isAxiosError } from "axios";
import { setAccessErrorHandler } from "@/shared/http/client";
import { restoreSession, useAuthStore } from "@/app/stores/auth";
import { pages, type PageName } from "./routes";

// 只有路由入口持有动态导入，侧栏和标签页只读取稳定的元数据。
const loaders = {
  "development_workbench": () => import('@/modules/development/pages/DevelopmentWorkbenchPage.vue'),
  "home": () => import("@/modules/home/WorkbenchPage.vue"),
  "data_qa": () => import("@/modules/data-qa/DataQaPage.vue"),
  "code_repo": () => import("@/modules/projects/CodeRepoManagementPage.vue"),
  "model_catalog": () => import("@/modules/modeling/ModelManagementPage.vue"),
  "model_sql": () => import("@/modules/modeling/SqlManagementPage.vue"),
  "settings": () => import("@/modules/projects/CompanyManagementPage.vue"),
  "prompt_management": () => import("@/modules/system/PromptManagementPage.vue"),
  "agent_architecture": () => import("@/modules/agent/AgentArchitecturePage.vue"),
  "model_logs": () => import("@/modules/agent/ModelLogPage.vue"),
  "llm_model_management": () => import("@/modules/system/ModelManagementPage.vue"),
  "standard": () => import("@/modules/knowledge/DataStandardPage.vue"),
  "business": () => import("@/modules/knowledge/BusinessGlossaryPage.vue"),
  "metric": () => import("@/modules/knowledge/MetricDefinitionPage.vue"),
  "routing": () => import("@/modules/environment/servers/EnvironmentManagementPage.vue"),
  "database_management": () => import("@/modules/environment/databases/DatabaseManagementPage.vue"),
  "docker_image_management": () => import("@/modules/environment/images/DockerImageManagementPage.vue"),
  "sandbox_management": () => import("@/modules/environment/sandboxes/SandboxManagementPage.vue"),
  "project_management": () => import("@/modules/projects/ProjectManagementPage.vue"),
  "admin-users": () => import("@/modules/admin/UserManagementPage.vue"),
} satisfies Record<PageName, () => Promise<unknown>>;

export const router = createRouter({
  history: createWebHashHistory(import.meta.env.BASE_URL),
  routes: [
    { path: "/", redirect: { name: "home" } },
    {
      name: "login", path: "/login", component: () => import("@/modules/auth/LoginPage.vue"),
      meta: { title: "登录", public: true },
    },
    {
      name: "register", path: "/register", component: () => import("@/modules/auth/RegisterPage.vue"),
      meta: { title: "注册", public: true },
    },
    {
      name: "forgot-password", path: "/forgot-password", component: () => import("@/modules/auth/ForgotPasswordPage.vue"),
      meta: { title: "忘记密码", public: true },
    },
    ...pages.map(page => ({ ...page, component: loaders[page.name] })),
    { path: "/:pathMatch(.*)*", redirect: { name: "home" } },
  ],
});

function loginPage(path: string) {
  return { name: "login", query: { redirect: safeRedirect(router, path) } };
}

function denyAccess() {
  ElMessage.warning({ message: "无权限访问该页面", grouping: true });
  return { name: "home" };
}

router.beforeEach(async (to) => {
  const auth = useAuthStore();
  try {
    await restoreSession();
  } catch (error) {
    if (!isAxiosError(error) || error.response?.status !== 401) ElMessage.error("网络异常，请稍后重试");
  }
  if (!auth.user) return to.meta.public ? true : loginPage(to.fullPath);
  if (to.name === "login" || to.name === "register") return { name: "home" };
  if (!to.meta.public && !auth.can(String(to.meta.permission))) {
    if (to.name !== "home") return denyAccess();
    ElMessage.error("账号缺少首页权限，请联系管理员");
    auth.clear();
    return loginPage(to.fullPath);
  }
});

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = to.meta.title + " - 数仓开发工作室";
});

setAccessErrorHandler(async (status) => {
  if (status === 403) {
    await router.replace(denyAccess());
    return;
  }
  const destination = loginPage(router.currentRoute.value.fullPath);
  useAuthStore().clear();
  // 先卸载旧工作区，避免失效会话被编辑页的离开确认拦住。
  await nextTick();
  await router.replace(destination);
});
