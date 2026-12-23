/**
 * 【文件说明】封装服务器管理、连接测试及错误处理。
 * 【上游调用】服务器管理、开发任务、Docker 镜像、数据库连接
 * 【模块依赖】shared/http/client.ts、Axios
 * 【应用场景】管理执行资源，测试服务器连接，处理字段错误和删除引用冲突。
 */
import { ApiBusinessError } from "@/shared/http/response";
import { isAxiosError } from "axios";
import { apiDelete, apiGet, apiPatch, apiPost, apiPostRaw, apiPut, getItems, type ApiErrorBody } from "@/shared/http/client";

export type ResourceStatus = 0 | 1;
export const cloudProviders = ["腾讯云", "阿里云"] as const;
export interface ExecutionServer {
  id: number;
  name: string;
  status: ResourceStatus;
  remark: string | null;
  updatedAt: string;
  cloudProvider: typeof cloudProviders[number] | null;
  host: string;
  port: number;
  account: string | null;
  hasCredential: boolean;
}
export type ServerOption = Pick<ExecutionServer, "id" | "name" | "host" | "port">;
export type ResourceFilter = { keyword: string; status?: ResourceStatus };

type ServerInput = Pick<ExecutionServer, "name" | "cloudProvider" | "host" | "port" | "account" | "remark"> & { credential?: string };
export type ServerConnectionParams = { host: string; port: number; username: string; password: string };
type ConnectionResult = { success: boolean; code: string; reason?: "HOST_KEY_UNVERIFIED" };

const path = "/sandbox-servers";
export const servers = {
  list(filter: ResourceFilter, page: number, pageSize: number, signal?: AbortSignal) {
    const query = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
    if (filter.keyword) query.set("keyword", filter.keyword);
    if (filter.status != null) query.set("status", String(filter.status));
    return apiGet<{ items: ExecutionServer[]; total: number }>(`${path}?${query}`, 15000, signal);
  },
  options: (signal?: AbortSignal) => getItems<ServerOption>(path + "/options", signal),
  create: (body: ServerInput & { status: ResourceStatus }) => apiPost<ExecutionServer, typeof body>(path, body),
  update: (id: number, body: ServerInput) => apiPut<ExecutionServer, ServerInput>(`${path}/${id}`, body),
  status: (id: number, status: ResourceStatus) =>
    apiPatch<ExecutionServer, { status: ResourceStatus }>(`${path}/${id}/status`, { status }),
  remove: (id: number) => apiDelete(`${path}/${id}`),
  revealCredential: (id: number) =>
    apiPost<{ credential: string }, undefined>(`/sandbox-servers/${id}/credential/reveal`, undefined, 15000),
  testConnection(input: number | ServerConnectionParams) {
    const body = typeof input === "number" ? { id: input } : input;
    // 服务端 SSH 总时限为 30 秒，另给 HTTP 请求和响应预留 5 秒。
    return apiPostRaw<ConnectionResult>("/server/sshTest", body, 35000);
  },
};

export function resourceError(error: unknown, fallback: string) {
  const data = isAxiosError<ApiErrorBody & { fields?: Record<string, string> }>(error) ? error.response?.data : undefined;
  const detail = data?.detail;
  const fields: Record<string, string> = {};
  if (error instanceof ApiBusinessError) return { message: error.message, fields, refCount: undefined };
  if (!detail && data?.message) return { message: data.message, fields: data.fields ?? fields, refCount: undefined };
  if (Array.isArray(detail)) {
    for (const { loc, msg } of detail) fields[String(loc.at(-1))] = msg.replace(/^Value error, /, "");
  } else if (detail && typeof detail === "object") {
    return { message: detail.message || fallback, fields: detail.fields ?? fields, refCount: detail.refCount };
  }
  return { message: typeof detail === "string" ? detail : fallback, fields, refCount: undefined };
}
