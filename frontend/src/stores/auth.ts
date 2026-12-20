/**
 * 【文件说明】维护当前标签页已验证的账号和登录状态。
 * 【上游调用】路由守卫、App.vue、导航栏、登录注册页和用户管理页
 * 【模块依赖】Pinia、api/auth.ts、api/client.ts
 * 【应用场景】登录或刷新后从 me 获取身份，退出或会话失效时清除身份。
 */
import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { authApi, type AuthUser } from "@/api/auth";
import { getAccessToken, setAccessToken } from "@/api/client";

export const useAuthStore = defineStore("auth", () => {
  const user = ref<AuthUser | null>(null);
  const isAdmin = computed(() => user.value?.role === "admin");
  const registeredUsername = ref("");

  function clear() {
    setAccessToken(null);
    user.value = null;
    registeredUsername.value = "";
  }

  return { user, isAdmin, registeredUsername, clear };
});

// 认证请求放在 Pinia 动作之外，避免开发工具的动作时间线记录凭证或原始请求错误。
export async function restoreSession() {
  const auth = useAuthStore();
  const token = getAccessToken();
  if (!token) {
    if (auth.user) auth.clear();
    return;
  }
  if (auth.user) return;
  try {
    const profile = await authApi.me();
    if (token === getAccessToken()) auth.user = profile;
  } catch (error) {
    if (token === getAccessToken()) auth.clear();
    throw error;
  }
}
