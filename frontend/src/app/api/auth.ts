/**
 * 【文件说明】封装账号认证、用户筛选和管理员操作接口。
 * 【上游调用】app/stores/auth.ts、账号菜单、登录注册页、用户管理页和重置密码弹窗
 * 【模块依赖】shared/http/client.ts
 * 【应用场景】申请开通账号、认证登录、审核用户和重置密码。
 */
import { apiGet, apiPost, apiPut } from "@/shared/http/client";

export interface AuthUser {
  id: number;
  username: string;
  role: "admin" | "user";
  roles?: string[];
  permissions?: string[];
  status: "pending" | "active" | "disabled";
  created_at: string;
}
export type Grant = { roles: string[] };
export type Access = Grant & {
  available_roles: { code: string; name: string }[];
};
const labels: Record<string, string> = {
  super_admin: "超级管理员", system_admin: "系统管理员", project_admin: "项目管理员",
  developer: "开发人员", user: "普通用户",
};
export function roleLabel(user?: AuthUser | null) {
  if (!user) return "";
  if (user.role === "admin") return labels.super_admin;
  return user.roles?.map(role => labels[role] ?? role).join("、") || labels.user;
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
  me: (signal?: AbortSignal) => apiGet<AuthUser>("/auth/me", timeout, signal),
  logout: () => apiPost<null, undefined>("/auth/logout", undefined, timeout),
};

export const userAdminApi = {
  async list(filter: { username: string; status: UserFilter }, page: number, size: number, signal: AbortSignal) {
    const query = new URLSearchParams({ ...filter, page: String(page), page_size: String(size) });
    const { items, total } = await apiGet<UserPage>(`/admin/users?${query}`, timeout, signal);
    return { list: items, total };
  },
  change: (id: number, action: UserAction) =>
    apiPost<AuthUser, undefined>(`/admin/users/${id}/${action}`, undefined, timeout),
  access: (id: number, signal: AbortSignal) => apiGet<Access>(`/admin/users/${id}/access`, timeout, signal),
  saveAccess: (id: number, body: Grant) => apiPut<Access, Grant>(`/admin/users/${id}/access`, body, timeout),
  resetPassword(id: number, new_password: string) {
    const body = { new_password };
    return apiPost<AuthUser, typeof body>(`/admin/users/${id}/reset-password`, body, timeout);
  },
};
