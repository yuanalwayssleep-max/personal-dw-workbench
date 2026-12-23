/**
 * 【文件说明】按环境查询、保存、删除数据库连接和测试当前配置。
 * 【上游调用】DatabaseManagementPage.vue、DatabaseConnectionList.vue、DatabaseConnectionForm.vue
 * 【模块依赖】shared/http/client.ts、api/servers.ts、types/api、Axios
 * 【应用场景】维护数据库连接，读取时只使用密码是否已设置的标记。
 */
import { unwrap } from "@/shared/http/response";
import { isAxiosError } from "axios";
import type { ApiResponse } from "@/shared/types/api";
import { isRequestTimeout, apiDeleteRaw, apiGetRaw, apiPostRaw, apiPutRaw } from "@/shared/http/client";
import { resourceError } from "./servers";

export const databaseTypes = {
  mysql: { label: "MySQL", port: 3306 },
  postgre: { label: "PostgreSQL", port: 5432 },
  hive: { label: "Hive", port: 10000 },
  spark: { label: "Spark", port: 10000 },
};
export type DatabaseType = keyof typeof databaseTypes;

export interface ConnectionInput {
  connName: string;
  dbType: DatabaseType;
  host: string;
  port: number;
  databaseName: string | null;
  username: string | null;
  password: string;
  extraParams: string | null;
}
export interface DatabaseConnection extends Omit<ConnectionInput, "password"> {
  id: number;
  hasPassword: boolean;
  updatedAt: string;
}
type TestInput = Omit<ConnectionInput, "connName"> & { id?: number };
type TestResult = { success: boolean; message: string };

const path = (envId: number) => `/env/${envId}/db-connections` as const;
const timeout = 15000;

export const databaseConnections = {
  async list(envId: number, signal: AbortSignal) {
    return unwrap(await apiGetRaw<ApiResponse<DatabaseConnection[]>>(path(envId), timeout, signal));
  },
  async save(envId: number, id: number | undefined, body: ConnectionInput) {
    const url = path(envId);
    return unwrap(id == null
      ? await apiPostRaw<ApiResponse<DatabaseConnection>>(url, body, timeout)
      : await apiPutRaw<ApiResponse<DatabaseConnection>>(`${url}/${id}`, body, timeout));
  },
  async remove(envId: number, id: number) {
    const response = await apiDeleteRaw<ApiResponse<null> | undefined>(`${path(envId)}/${id}`, timeout);
    if (response) unwrap(response);
  },
  async test(envId: number, body: TestInput) {
    return unwrap(await apiPostRaw<ApiResponse<TestResult>>(`${path(envId)}/test`, body, 12000));
  },
};

export function connectionError(error: unknown, fallback: string) {
  const { fields, message } = resourceError(error, fallback);
  if (isRequestTimeout(error)) {
    return { message: "连接超时，请稍后重试", fields };
  }
  const reason = !isAxiosError(error) && error instanceof Error ? error.message || fallback : message;
  if (reason.includes("连接名称已存在")) fields.connName = "连接名称已存在";
  return { message: reason, fields };
}
