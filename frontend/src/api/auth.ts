/**
 * 【文件说明】封装账号认证、用户筛选和管理员操作接口。
 * 【上游调用】stores/auth.ts、账号菜单、登录注册页、用户管理页和重置密码弹窗
 * 【模块依赖】api/client.ts
 * 【应用场景】申请开通账号、认证登录、审核用户和重置密码。
 */
import { apiGet, apiPost } from "./client";

export interface AuthUser {
  id: number;
  username: string;
  role: "admin" | "user";
  status: "pending" | "active" | "disabled";
  created_at: string;
}
export type UserFilter = AuthUser["status"] | "all";
export type UserAction = "approve" | "disable" | "enable";
type Credentials = { username: string; password: string };
type Registration = Credentials & { confirm_password: string };
type Session = { access_token: string; token_type: "bearer"; expires_in: number; user: AuthUser };
type UserPage = { items: AuthUser[]; page: number; page_size: number; total: number };

const timeout = 15000;
export const authApi = {
  register: (body: Registration) => apiPost<AuthUser, Registration>("/auth/register", body, timeout),
  login: (body: Credentials) => apiPost<Session, Credentials>("/auth/login", body, timeout),
  me: () => apiGet<AuthUser>("/auth/me", timeout),
  logout: () => apiPost<null, undefined>("/auth/logout", undefined, timeout),
};

export const userAdminApi = {
  list(username: string, status: UserFilter, page: number) {
    const query = new URLSearchParams({ username: username.trim(), status, page: String(page), page_size: "20" });
    return apiGet<UserPage>(`/admin/users?${query}`, timeout);
  },
  change: (id: number, action: UserAction) =>
    apiPost<AuthUser, undefined>(`/admin/users/${id}/${action}`, undefined, timeout),
  resetPassword(id: number, new_password: string) {
    const body = { new_password };
    return apiPost<AuthUser, typeof body>(`/admin/users/${id}/reset-password`, body, timeout);
  },
};
