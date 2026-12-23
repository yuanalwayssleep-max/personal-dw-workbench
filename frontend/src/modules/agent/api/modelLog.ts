/**
 * 【页面名称】模型调度日志
 * 【页面路径】agent管理->模型调度日志 /settings/model-logs
 * 【页面业务场景描述】分页读取 Agent 的模型调用记录，按调用编号单独读取正文。
 */
import { apiGet } from "@/shared/http/client";

export interface CallRow {
  request_id: string;
  agent_name: string;
  entry_type: string;
  entry_name: string;
  call_stage: string | null;
  call_stage_name: string;
  business_node: string | null;
  business_node_name: string;
  model_name: string;
  started_at: string;
  status: "running" | "failed" | "succeeded" | "cancelled";
  input_tokens: number | null;
  output_tokens: number | null;
  duration_ms: number | null;
}
export interface CallDetail extends CallRow {
  run_id: string;
  provider_request_id: string | null;
  http_status: number | null;
  error_message: string | null;
  compression: string | null;
  input_content: unknown;
  output_content: unknown;
  input_truncated: boolean;
  output_truncated: boolean;
}
export type LogFilters = {
  entry_type: string; business_node: string; call_stage: string; agent: string;
  model: string; status: string; request_id: string; start: Date | null; end: Date | null;
};
export type LogOptions = Record<"agents" | "entries" | "stages" | "nodes", Record<string, string>>;

export async function listLogs({ start, end, ...filters }: LogFilters, page: number, size: number, signal: AbortSignal) {
  const params = new URLSearchParams({ page: String(page), page_size: String(size) });
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value);
  }
  if (start) params.set("start", start.toISOString());
  if (end) params.set("end", end.toISOString());
  const { items, total, ...options } = await apiGet<{ items: CallRow[]; total: number } & LogOptions>(
    "/model-logs?" + params, undefined, signal);
  return { list: items, total, options };
}
export function getLog(id: string, signal: AbortSignal) {
  return apiGet<CallDetail>("/model-logs/" + encodeURIComponent(id), undefined, signal);
}
