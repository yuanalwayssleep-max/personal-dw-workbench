/**
 * 【页面名称】模型管理
 * 【页面路径】系统设置->模型管理 /settings/llm-models
 * 【页面业务场景描述】分页查询大语言模型，维护连接配置，按已保存的模型编号发起单次测试。
 */
import { isAxiosError } from "axios";
import { apiDelete, apiGet, apiPost, apiPut, requestErrorMessage, type ApiErrorBody } from "@/shared/http/client";

export type ModelStatus = "untested" | "available" | "unavailable";
export interface ModelFilter {
  model_name: string;
  provider: string;
  status: ModelStatus | "";
}

export interface ModelInput {
  model_name: string;
  base_url: string;
  api_key?: string;
  provider: string;
  remark: string;
}

export interface ModelRecord {
  id: number;
  model_name: string;
  base_url: string;
  provider: string;
  remark: string | null;
  status: ModelStatus;
  last_test_at: string | null;
  last_test_error: string | null;
  created_at: string;
  updated_at: string;
}

interface TestResult {
  id: number;
  status: Exclude<ModelStatus, "untested">;
  last_test_at: string;
  last_test_error: string | null;
  updated_at: string;
  duration_ms: number;
}

const path = "/setting/model";
const timeout = 15000;

// 管理接口只应返回脱敏原因。疑似包含请求头或密钥的文本一律不展示。
function safeMessage(value: string, fallback: string, secret?: string) {
  if (!value || (secret && value.includes(secret)) ||
      /authorization|bearer\s+|sk-[\w-]+|(?:api[ _-]?key|token|密钥)\s*[:=：]/i.test(value)) return fallback;
  return value;
}

export function modelError(cause: unknown, fallback: string, secret?: string) {
  if (isAxiosError<ApiErrorBody>(cause)) {
    if (cause.response?.status === 409 && (cause.config?.method === "put" || cause.config?.url === path)) {
      return "该服务地址下已存在同名模型，请修改模型名称或地址。";
    }
    const detail = cause.response?.data?.detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail) && detail.fields) {
      return safeMessage(Object.values(detail.fields).join("；"), fallback, secret);
    }
  }
  return safeMessage(requestErrorMessage(cause, fallback), fallback, secret);
}

function testError(row: Pick<ModelRecord, "status" | "last_test_error">) {
  return row.status === "unavailable"
    ? safeMessage(row.last_test_error ?? "", "模型未能正常回复，请检查配置后重试")
    : null;
}

export const modelApi = {
  async list(filter: ModelFilter, page: number, size: number, signal: AbortSignal) {
    const params = new URLSearchParams({ pageNo: String(page), pageSize: String(size) });
    for (const [key, value] of Object.entries(filter)) {
      if (value) params.set(key, value);
    }
    const result = await apiGet<{ records: ModelRecord[]; total: number }>(path + "/list?" + params, timeout, signal);
    // 只取列表展示字段，编辑时也不从接口对象复制任何凭据。
    const list = result.records.map(row => {
      const { id, model_name, base_url, provider, status, remark, created_at, updated_at, last_test_at } = row;
      return { id, model_name, base_url, provider, status, remark, created_at, updated_at,
        last_test_at: status === "untested" ? null : last_test_at, last_test_error: testError(row) };
    });
    return { list, total: result.total };
  },
  create: (body: ModelInput) => apiPost<{ id: number }, ModelInput>(path, body, timeout),
  update: (id: number, body: ModelInput) => apiPut<boolean, ModelInput>(path + "/" + id, body, timeout),
  remove: (id: number) => apiDelete(path + "/" + id),
  async test(id: number, signal: AbortSignal) {
    // 模型请求由后端限时 15 秒，给管理接口留出读取配置和保存结果的时间。
    const result = await apiPost<TestResult, undefined>(path + "/" + id + "/test", undefined, 20000, { signal });
    if (result?.id !== id || !["available", "unavailable"].includes(result.status) ||
        !result.last_test_at || !result.updated_at || !Number.isFinite(result.duration_ms)) {
      throw new Error("未能获取测试结果");
    }
    return {
      status: result.status, last_test_at: result.last_test_at, last_test_error: testError(result),
      duration_ms: result.duration_ms, updated_at: result.updated_at,
    };
  },
};
