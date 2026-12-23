/**
 * 【页面名称】沙箱管理
 * 【页面路径】环境管理->沙箱管理
 * 【页面业务场景描述】沙箱分页、配置预览、生命周期操作和服务状态。
 */
import { apiGet, apiPost, apiPut, apiDeleteRaw } from "@/shared/http/client";
import { unwrap } from "@/shared/http/response";
import type { ApiResponse } from "@/shared/types/api";

export const states = {
  saving: ["保存中", "info"], new: ["未启动", "info"], starting: ["启动中", "primary"],
  running: ["运行中", "success"], stopping: ["停止中", "warning"], stopped: ["已停止", "info"],
  error: ["异常", "danger"],
} as const;
export type State = keyof typeof states;
export type Action = "start" | "stop" | "refresh" | "destroy";
export type Filters = { keyword: string; serverId?: number; status?: State };
export interface Sandbox {
  id: number; sandboxName: string; serverId: number; serverName: string;
  status: State; errorMessage: string | null; createdAt: string; updatedAt: string;
}
export interface Service {
  serviceName: string;
  imageId: number | null;
  imageName?: string;
  serviceType: "development" | "normal";
  command: string;
  workingDir: string;
  ports: string[];
  volumes: string[];
  environment: Record<string, string | null>;
}
export interface Config {
  serverId: number;
  sandboxName: string;
  services: Service[];
  updatedAt?: string;
}
export type SandboxInput = Config | { sandboxName: string; serverId: number; imageIds: number[] };
export interface Details extends Sandbox {
  composeContent: string; composePath: string; composeProjectName: string;
  services: Service[]; lastStartedAt: string | null; lastStoppedAt: string | null;
}
export interface Runtime {
  serviceName: string; containerName: string; state: string; health: string; ports: string; image: string;
}
export const busy = (row: Sandbox) => ["saving", "starting", "stopping"].includes(row.status);
const root = "/env/sandboxes";
const timeout = 110000;
export const sandboxes = {
  list(filter: Filters, page: number, size: number, signal: AbortSignal) {
    const query = new URLSearchParams({ page: String(page), pageSize: String(size), keyword: filter.keyword });
    if (filter.serverId) query.set("serverId", String(filter.serverId));
    if (filter.status) query.set("status", filter.status);
    return apiGet<{ list: Sandbox[]; total: number }>(root + "?" + query, 15000, signal);
  },
  get: (id: number, signal: AbortSignal) => apiGet<Details>(root + "/" + id, 15000, signal),
  services: (id: number, signal: AbortSignal) => apiGet<{ services: Runtime[] }>(root + "/" + id + "/services", timeout, signal),
  preview: (input: SandboxInput, id?: number) =>
    apiPost<{ composeContent: string }, SandboxInput>(root + "/preview" + (id ? "?id=" + id : ""), input),
  save: (input: SandboxInput, id?: number) => id
    ? apiPut<{ id: number }, SandboxInput>(root + "/" + id, input, timeout)
    : apiPost<{ id: number }, SandboxInput>(root, input, timeout),
  async act(id: number, action: Action) {
    if (action === "destroy") return unwrap(await apiDeleteRaw<ApiResponse<null>>(`${root}/${id}?stopRunning=true`, timeout));
    return apiPost<unknown, undefined>(`${root}/${id}/${action}`, undefined, timeout);
  },
};
