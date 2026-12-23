/**
 * 【文件说明】维护当前标签页已验证的账号和登录状态。
 * 【上游调用】路由守卫、App.vue、导航栏、登录注册页和用户管理页
 * 【模块依赖】Pinia、api/auth.ts、shared/http/client.ts
 * 【应用场景】登录或刷新后从 me 获取身份，退出或会话失效时清除身份。
 */
import { computed, onScopeDispose, ref } from "vue";
import { defineStore, getActivePinia, type Pinia } from "pinia";
import { authApi, type AuthUser } from "@/app/api/auth";
import { getAccessToken, setAccessToken } from "@/shared/http/client";

// 验证请求和令牌不写入可序列化的 Pinia 状态，不跨应用实例共享。
const sessions = new WeakMap<Pinia, { token: string; controller: AbortController; ready: Promise<void> }>();

function forgetSession(pinia: Pinia) {
  sessions.get(pinia)?.controller.abort();
  sessions.delete(pinia);
}

export const useAuthStore = defineStore("auth", () => {
  const pinia = getActivePinia()!;
  onScopeDispose(() => forgetSession(pinia));
  const user = ref<AuthUser | null>(null);
  const permissions = computed(() => new Set(user.value?.permissions));
  function can(permission: string) {
    return permissions.value.has("*") || permissions.value.has(permission);
  }
  const registeredUsername = ref("");

  function clear() {
    forgetSession(pinia);
    setAccessToken(null);
    user.value = null;
    registeredUsername.value = "";
  }

  return { user, can, registeredUsername, clear };
});

// 认证请求放在 Pinia 动作之外，避免开发工具的动作时间线记录凭证或原始请求错误。
export async function restoreSession() {
  const pinia = getActivePinia()!;
  const auth = useAuthStore(pinia);
  const token = getAccessToken();
  const session = sessions.get(pinia);
  if (!token) {
    if (auth.user || session) auth.clear();
    return;
  }
  if (session?.token === token) return session.ready;

  forgetSession(pinia);
  auth.user = null;
  const controller = new AbortController();
  const current = () => !controller.signal.aborted && token === getAccessToken();
  const ready = authApi.me(controller.signal).then(profile => {
    if (current()) auth.user = profile;
  }).catch(error => {
    if (!current()) return;
    auth.clear();
    throw error;
  });
  sessions.set(pinia, { token, controller, ready });
  return ready;
}
