/**
 * 【文件说明】注册路由并按已验证的会话保护工作室页面。
 * 【上游调用】main.ts、登录注册页、忘记密码页
 * 【模块依赖】Vue Router、stores/auth.ts、api/client.ts、Element Plus
 * 【应用场景】恢复登录态、校验管理权限、处理会话过期与站内回跳。
 */
import { nextTick } from "vue";
import { createRouter, createWebHashHistory } from "vue-router";
import { ElMessage } from "element-plus";
import { isAxiosError } from "axios";
import { setAccessErrorHandler } from "@/api/client";
import { restoreSession, useAuthStore } from "@/stores/auth";
import { pages } from "./routes";

export const router = createRouter({
  history: createWebHashHistory(import.meta.env.BASE_URL),
  routes: [
    { path: "/", redirect: { name: "home" } },
    {
      name: "login", path: "/login", component: () => import("@/views/auth/LoginPage.vue"),
      meta: { title: "登录", public: true },
    },
    {
      name: "register", path: "/register", component: () => import("@/views/auth/RegisterPage.vue"),
      meta: { title: "注册", public: true },
    },
    {
      name: "forgot-password", path: "/forgot-password", component: () => import("@/views/auth/ForgotPasswordPage.vue"),
      meta: { title: "忘记密码", public: true },
    },
    ...pages,
    { path: "/:pathMatch(.*)*", redirect: { name: "home" } },
  ],
});

// 只接受可识别的站内业务路由，排除协议相对地址、反斜杠和登录页循环回跳。
export function safeRedirect(value: unknown) {
  if (typeof value !== "string" || !/^\/(?!\/)/.test(value) || /[\\\u0000-\u001f]/.test(value)) return;
  const target = router.resolve(value);
  if (target.name && !target.meta.public) return target.fullPath;
}

function loginPage(path: string) {
  return { name: "login", query: { redirect: safeRedirect(path) } };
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
  if (to.meta.admin && !auth.isAdmin) return denyAccess();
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
