/**
 * 【文件说明】统一发送 HTTP 请求、附加登录凭证并解析业务错误。
 * 【上游调用】各接口模块、登录状态和路由守卫
 * 【模块依赖】Axios、sessionStorage、@/types/api
 * 【应用场景】请求受保护的数据，区分会话失效、权限不足和字段校验失败。
 */

import axios from "axios";
import type { ApiResponse } from "@/types/api";

// 业务模块只传资源路径，例如 /companies。开发环境由 Vite 将 /api 请求代理到后端。
const client = axios.create({ baseURL: "/api/v1" });
const tokenKey = "workbench.access_token";
export const getAccessToken = () => sessionStorage.getItem(tokenKey);
export function setAccessToken(token: string | null) {
  if (token) sessionStorage.setItem(tokenKey, token);
  else sessionStorage.removeItem(tokenKey);
}

client.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token && config.url !== "/auth/login" && config.url !== "/auth/register") {
    config.headers.set("Authorization", `Bearer ${token}`);
  }
  return config;
});

type AccessHandler = (status: 401 | 403) => void;
let onAccessError: AccessHandler;
export function setAccessErrorHandler(handler: AccessHandler) {
  onAccessError = handler;
}

export type ApiErrorBody = {
  detail?: string | Array<{ loc: (string | number)[]; msg: string }> | {
    code: string;
    message: string;
    remaining_attempts?: number;
    remaining_minutes?: number;
  };
  message?: string;
};

// 将 FastAPI 的错误详情写入 error.message，保留原始 Axios 错误供调用方检查状态码。
client.interceptors.response.use(undefined, (error: unknown) => {
  if (axios.isAxiosError<ApiErrorBody>(error) && error.response) {
    const { data, status } = error.response;
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item?.msg).filter(Boolean).join("；")
      : typeof detail === "string" ? detail : detail?.message;
    error.message = message || data?.message || `Request failed with status ${status}`;
    // 登录、恢复会话和退出由各自流程处理。旧请求迟到的 401 不能清掉新会话。
    const token = getAccessToken();
    if ((status === 401 || status === 403) && !error.config?.url?.startsWith("/auth/") &&
        token && error.config?.headers.get("Authorization") === `Bearer ${token}`) {
      onAccessError?.(status);
    }
  }
  return Promise.reject(error);
});

/** 返回业务数据 T。Axios 的 data 是响应体，其中的 data 才是后端返回的业务数据。 */
export async function apiGet<T>(path: string, timeout?: number): Promise<T> {
  const { data } = await client.get<ApiResponse<T>>(path, { timeout });
  return data.data;
}

/** 从列表响应的 data.items 提取数组，T 表示单条记录的类型。 */
export async function getItems<T>(path: string): Promise<T[]> {
  const data = await apiGet<{ items: T[] }>(path);
  return data.items;
}

/** 提交 TPayload 类型的请求体，返回后端处理后的业务数据 TResponse。 */
export async function apiPost<TResponse, TPayload>(path: string, body: TPayload, timeout?: number): Promise<TResponse> {
  const { data } = await client.post<ApiResponse<TResponse>>(path, body, { timeout });
  return data.data;
}

/** 更新指定资源。请求体和返回记录可以使用不同的类型，例如更新时可省略只读字段。 */
export async function apiPut<TResponse, TPayload>(path: string, body: TPayload, timeout?: number): Promise<TResponse> {
  const { data } = await client.put<ApiResponse<TResponse>>(path, body, { timeout });
  return data.data;
}

/** 删除成功时允许后端返回 204 空响应，调用方只需等待请求完成。 */
export async function apiDelete(path: string): Promise<void> {
  await client.delete(path);
}
