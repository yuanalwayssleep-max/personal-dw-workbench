/**
 * 【文件说明】统一发送 HTTP 请求、附加登录凭证并解析业务错误。
 * 【上游调用】各接口模块、登录状态和路由守卫
 * 【模块依赖】Axios、sessionStorage、@/shared/types/api
 * 【应用场景】请求受保护的数据，区分会话失效、权限不足和字段校验失败。
 */

import axios, { type AxiosRequestConfig } from "axios";
import { endReadSession, invalidateReads, shareRead } from "./inflight";
import { ApiBusinessError, unwrap } from "./response";
import type { ApiResponse } from "@/shared/types/api";

// 业务模块只传资源路径，例如 /companies。开发环境由 Vite 将 /api 请求代理到后端。
const client = axios.create({ baseURL: "/api/v1" });
const tokenKey = "workbench.access_token";
export const getAccessToken = () => sessionStorage.getItem(tokenKey);
export function setAccessToken(token: string | null) {
  if (token !== getAccessToken()) endReadSession();
  if (token) sessionStorage.setItem(tokenKey, token);
  else sessionStorage.removeItem(tokenKey);
}

client.interceptors.request.use((config) => {
  // 所有接口共用同一个版本前缀，禁止业务模块重复拼接或绕开站内地址。
  if (!config.url?.startsWith("/") || /^\/(?:[\/\\]|api(?:[/?#]|$))/i.test(config.url)) {
    throw new Error("请使用不含 /api 前缀的站内资源路径");
  }
  if (config.method === "get" && !config.timeout) config.timeout = 30000;
  const token = getAccessToken();
  if (token && config.url !== "/auth/login" && config.url !== "/auth/register") {
    config.headers.set("Authorization", `Bearer ${token}`);
  }
  return config;
});

type AccessHandler = (status: 401 | 403) => void | Promise<void>;
const pendingAccess = new Map<401 | 403, string>();

// 同一会话并发失败只触发一次相应导航，403 不能阻止后续 401 清理会话。
async function handleAccess(status: 401 | 403, token: string) {
  if (pendingAccess.get(status) === token) return;
  pendingAccess.set(status, token);
  try {
    await onAccessError?.(status);
  } finally {
    if (pendingAccess.get(status) === token) pendingAccess.delete(status);
  }
}

export function isRequestCanceled(error: unknown) {
  return axios.isCancel(error) || (error instanceof Error && error.name === "AbortError");
}

export function isRequestTimeout(error: unknown) {
  return axios.isAxiosError(error) && (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT");
}

/** 仅用于状态查询。权限、资源不存在等明确失败需要人工处理。 */
export function canRetryRead(error: unknown) {
  if (isRequestCanceled(error) || error instanceof ApiBusinessError) return false;
  const status = axios.isAxiosError(error) ? error.response?.status : undefined;
  return status == null || status === 408 || status === 429 || status >= 500;
}

export function requestErrorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiBusinessError) return error.message;
  if (axios.isAxiosError(error) && (error.response || isRequestTimeout(error) || error.code === "ERR_NETWORK")) {
    return error.message.replace(/^Value error, /, "") || fallback;
  }
  return fallback;
}

export function isAccessFailure(error: unknown) {
  return axios.isAxiosError(error) && !error.config?.url?.startsWith("/auth/") &&
    (error.response?.status === 401 || error.response?.status === 403);
}

let onAccessError: AccessHandler;
export function setAccessErrorHandler(handler: AccessHandler) {
  onAccessError = handler;
}

export type ApiErrorBody = {
  detail?: string | Array<{ loc: (string | number)[]; msg: string }> | {
    code: string | number;
    message: string;
    fields?: Record<string, string>;
    refCount?: number;
    remaining_attempts?: number;
    remaining_minutes?: number;
  };
  message?: string;
};

// 将 FastAPI 的错误详情写入 error.message，保留原始 Axios 错误供调用方检查状态码。
client.interceptors.response.use(response => {
  if (response.config.method !== "get") invalidateReads();
  return response;
}, async (error: unknown) => {
  if (isRequestCanceled(error)) throw error;
  if (axios.isAxiosError(error) && !error.response) {
    if (isRequestTimeout(error)) error.message = "请求超时，请稍后重试";
    else if (error.code === "ERR_NETWORK") error.message = "网络连接失败，请检查网络后重试";
  }
  if (axios.isAxiosError<ApiErrorBody>(error) && error.response) {
    const { status } = error.response;
    let data = error.response.data;
    if (data instanceof Blob && data.type.includes("json")) {
      try { data = JSON.parse(await data.text()); } catch { /* 保留 HTTP 状态提示 */ }
    }
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item?.msg).filter(Boolean).join("；")
      : typeof detail === "string" ? detail : detail?.message;
    error.message = message || data?.message || `请求失败（HTTP ${status}）`;
    // 登录、恢复会话和退出由各自流程处理。旧请求迟到的 401 不能清掉新会话。
    const token = getAccessToken();
    if ((status === 401 || status === 403) && !error.config?.url?.startsWith("/auth/") &&
        token && error.config?.headers.get("Authorization") === `Bearer ${token}`) {
      await handleAccess(status, token);
    }
  }
  throw error;
});

function getJson<T>(path: string, timeout = 30000, signal?: AbortSignal) {
  const send = async (requestSignal?: AbortSignal) =>
    (await client.get<T>(path, { timeout, signal: requestSignal })).data;
  if (path.startsWith("/auth/")) return send(signal);
  return shareRead<T>(`${timeout || 30000}:${path}`, signal, send);
}

/** 返回业务数据 T。Axios 的 data 是响应体，其中的 data 才是后端返回的业务数据。 */
export async function apiGet<T>(path: string, timeout?: number, signal?: AbortSignal): Promise<T> {
  return unwrap(await getJson<ApiResponse<T>>(path, timeout, signal));
}

/** 查询直接返回 JSON 的站内接口，允许调用方中止正在进行的轮询请求。 */
export async function apiGetRaw<T>(path: `/${string}`, timeout: number, signal?: AbortSignal): Promise<T> {
  return getJson<T>(path, timeout, signal);
}

/** 下载原始文件，保留鉴权与会话失效处理，不拆解 JSON 响应。 */
export async function apiGetBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  const { data } = await client.get<Blob>(path, { responseType: "blob", timeout: 60000, signal });
  return data;
}

/** 从列表响应的 data.items 提取数组，T 表示单条记录的类型。 */
export async function getItems<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const data = await apiGet<{ items: T[] }>(path, undefined, signal);
  if (!Array.isArray(data?.items)) throw new Error("接口响应缺少列表");
  return data.items;
}

/** 提交标准请求体，文件上传可单独监听进度和取消。 */
export async function apiPost<TResponse, TPayload>(
  path: string, body: TPayload, timeout?: number,
  options?: Pick<AxiosRequestConfig, "signal" | "onUploadProgress">,
): Promise<TResponse> {
  const { data } = await client.post<ApiResponse<TResponse>>(path, body, {
    timeout, signal: options?.signal, onUploadProgress: options?.onUploadProgress,
  });
  return unwrap(data);
}

/** 使用站内资源路径，复用鉴权拦截器并保留原始 JSON 响应。 */
export async function apiPostRaw<T>(path: `/${string}`, body: unknown, timeout: number): Promise<T> {
  const { data } = await client.post<T>(path, body, { timeout });
  return data;
}

/** 更新或删除使用原始响应的资源，沿用登录态与错误拦截器。 */
export async function apiPutRaw<T>(path: `/${string}`, body: unknown, timeout: number): Promise<T> {
  const { data } = await client.put<T>(path, body, { timeout });
  return data;
}

export async function apiDeleteRaw<T>(path: `/${string}`, timeout: number): Promise<T> {
  const { data } = await client.delete<T>(path, { timeout });
  return data;
}

/** 更新指定资源。请求体和返回记录可以使用不同的类型，例如更新时可省略只读字段。 */
export async function apiPut<TResponse, TPayload>(path: string, body: TPayload, timeout?: number): Promise<TResponse> {
  const { data } = await client.put<ApiResponse<TResponse>>(path, body, { timeout });
  return unwrap(data);
}

/** 只更新指定字段，保留其他设置。 */
export async function apiPatch<TResponse, TPayload>(path: string, body: TPayload): Promise<TResponse> {
  const { data } = await client.patch<ApiResponse<TResponse>>(path, body);
  return unwrap(data);
}

/** 删除成功时允许后端返回 204 空响应，调用方只需等待请求完成。 */
export async function apiDelete(path: string): Promise<void> {
  const { data, status } = await client.delete<ApiResponse<unknown>>(path);
  if (status !== 204 && data) unwrap(data);
}

/** 通过 Axios 的 fetch 适配器读取 SSE，沿用登录请求头和访问控制拦截器。 */
export async function apiEventStream(path: string, signal: AbortSignal) {
  const response = await client.get<ReadableStream<Uint8Array>>(path, {
    adapter: "fetch", responseType: "stream", signal, timeout: 75000,
    headers: { Accept: "text/event-stream" },
  });
  if (!String(response.headers["content-type"]).startsWith("text/event-stream")) {
    await response.data?.cancel?.();
    throw new Error("服务器未提供事件流");
  }
  return response.data;
}
