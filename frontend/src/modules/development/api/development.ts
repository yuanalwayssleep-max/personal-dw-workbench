/**
 * 【文件说明】开发工作台四节点任务的查询和执行接口。
 * 【上游调用】DevelopmentWorkbenchPage.vue、DevelopmentTaskDialog.vue、DevelopmentExecutionPanel.vue
 * 【模块依赖】shared/http/client.ts、developmentSubStages.ts、Axios
 * 【应用场景】保存任务、更新开发服务器、执行节点、跟踪日志与配置发布目标。
 */
import { readEventStream } from '@/shared/http/eventStream';
import { isAxiosError } from 'axios';
import { apiGet, apiGetBlob, apiPost, apiPut, type ApiErrorBody } from '@/shared/http/client';
import type { FlowSummary, FlowType } from './developmentSubStages';

export type DevelopmentStageCode = 'analysis' | 'development' | 'testing' | 'release';
export type DevelopmentAnalysisCode = 'product' | 'technical' | 'acceptance';
export type DevelopmentPromptNode = DevelopmentAnalysisCode | 'development' | 'testing' | 'release';
export type DevelopmentPrompts = Record<DevelopmentPromptNode, string>;
export type DevelopmentStatus = 'pending' | 'running' | 'completed' | 'failed' | 'blocked' | 'cancelled';
export interface DevelopmentAttempt {
  number: number; status: DevelopmentStatus; started_at: string; finished_at: string | null;
  instruction: string; summary: string; evidence: string[]; session_id: string | null;
  last_event_id?: number;
  events: { time: string; kind: string; text: string }[]; events_truncated?: boolean;
  diff?: string; diff_truncated?: boolean; diff_error?: string;
  filename?: string; document_markdown?: string; questions?: string[];
  input_document?: { filename: string; content: string; source_step: DevelopmentAnalysisCode | null; source_attempt: number | null };
  prompt_snapshot?: { node: DevelopmentPromptNode; template: string; rendered: string; source: 'default' | 'custom' };
}
export interface DevelopmentAnalysisStep {
  code: DevelopmentAnalysisCode; name: string; filename: string; status: DevelopmentStatus; attempts: DevelopmentAttempt[];
}
export interface DevelopmentStage {
  code: DevelopmentStageCode; name: string; status: DevelopmentStatus; attempts: DevelopmentAttempt[];
  steps?: DevelopmentAnalysisStep[];
  dev_flows?: (FlowSummary & { taskType: FlowType; name: string })[];
}
export interface DevelopmentTask {
  id: string; name: string; project_id: string | null; project_name: string | null;
  repo_id: number; repo_url: string; branch: string; requirement: string;
  dev_server_id: number | null; dev_server_name: string | null; dev_server_exists?: boolean;
  deployment_target: string; deployment_instructions: string;
  status: DevelopmentStatus; current_stage: DevelopmentStageCode; revision: number;
  created_at: string; updated_at: string; session_id: string | null; stages: DevelopmentStage[];
  current_analysis_step?: DevelopmentAnalysisCode | null; analysis_upgrade_notice?: string;
  prompt_templates: DevelopmentPrompts; default_prompts: DevelopmentPrompts;
}
export type DevelopmentTaskRow = Omit<DevelopmentTask, 'stages' | 'prompt_templates' | 'default_prompts'>;
export interface DevelopmentInput {
  name: string; repo_id: number; project_id?: string; requirement: string;
  dev_server_id: number;
}
export function isDevelopmentServerMissing(error: unknown) {
  const detail = isAxiosError<ApiErrorBody>(error) ? error.response?.data?.detail : undefined;
  return !!detail && typeof detail === 'object' && !Array.isArray(detail) && detail.code === 'SERVER_NOT_FOUND';
}
export interface ExecutionPage {
  items: (DevelopmentAttempt['events'][number] & { id: number })[];
  nextAfterId: number;
  hasMore: boolean;
}
type ExecutionFrame = ({ type: 'events' } & ExecutionPage) | { type: 'refresh' } | { type: 'renew' };

const path = '/development/tasks';
export const developmentApi = {
  list(keyword: string, page = 1, signal?: AbortSignal) {
    return apiGet<{ items: DevelopmentTaskRow[]; total: number }>(
      `${path}?${new URLSearchParams({ keyword, page: String(page) })}`, 15000, signal);
  },
  get: (id: string, signal?: AbortSignal) => apiGet<DevelopmentTask>(`${path}/${id}`, 15000, signal),
  status: (id: string, signal: AbortSignal) => apiGet<{
    status: DevelopmentStatus; revision: number; current_stage: DevelopmentStageCode;
    current_analysis_step: DevelopmentAnalysisCode | null; node: string | null; attempt: number | null; lastEventId: number;
  }>(`${path}/${id}/status`, 15000, signal),
  stream(id: string, node: string, attempt: number, revision: number, afterId: number, signal: AbortSignal) {
    const params = new URLSearchParams({ node, attempt: String(attempt), revision: String(revision), afterId: String(afterId) });
    return readEventStream<ExecutionFrame>(`${path}/${id}/events/stream?${params}`, signal);
  },
  events: (id: string, node: string, attempt: number, afterId: number, signal: AbortSignal) =>
    apiGet<ExecutionPage>(`${path}/${id}/events?node=${encodeURIComponent(node)}&attempt=${attempt}&afterId=${afterId}&limit=100`, 15000, signal),
  create: (body: DevelopmentInput) => apiPost<DevelopmentTask, DevelopmentInput>(path, body, 15000),
  updateServer(id: string, body: { dev_server_id: number; expected_revision: number }) {
    return apiPut<DevelopmentTask, typeof body>(`${path}/${id}/dev-server`, body, 15000);
  },
  run(id: string, body: { stage: DevelopmentStageCode; analysis_step?: DevelopmentAnalysisCode; instruction: string; confirm_release: boolean; expected_revision: number }) {
    return apiPost<DevelopmentTask, typeof body>(`${path}/${id}/run`, body, 15000);
  },
  cancel: (id: string) => apiPost<DevelopmentTask, undefined>(`${path}/${id}/cancel`, undefined, 15000),
  document: (id: string, step: DevelopmentAnalysisCode, number: number) => apiGetBlob(`${path}/${id}/analysis/${step}/documents/${number}`),
  prompts(id: string, body: { prompts: DevelopmentPrompts; expected_revision: number }) {
    return apiPut<DevelopmentTask, typeof body>(`${path}/${id}/prompts`, body);
  },
  deployment(id: string, body: { deployment_target: string; deployment_instructions: string; expected_revision: number }) {
    return apiPut<DevelopmentTask, typeof body>(`${path}/${id}/deployment`, body);
  },
};
