/**
 * 【文件说明】封装代码开发三个子流程的触发、状态、最新结果、增量日志和代码差异。
 * 【上游调用】开发工作台任务接口、子流程状态和执行结果组件
 * 【模块依赖】shared/http/client.ts、types/api
 * 【应用场景】按工作台任务查询执行进度，按本轮任务编号读取日志与差异。
 */
import { unwrap } from "@/shared/http/response";
import { apiGetRaw, apiPostRaw } from '@/shared/http/client';
import type { ApiResponse } from "@/shared/types/api";

export const flowTypes = ['DEV_PREPARE', 'CODING', 'SELF_CHECK'] as const;
export type FlowType = typeof flowTypes[number];
export type FlowStatus = 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED' | 'TIMEOUT';
export type FlowTaskId = string | number;

export interface FlowSummary {
  taskId: FlowTaskId | null;
  status: FlowStatus;
}
export type FlowOverview = Record<FlowType, FlowSummary & {
  canTrigger: boolean;
  disabledReason: string | null;
}>;
export interface FlowStep {
  name: string;
  status: FlowStatus;
  startTime?: string | null;
  endTime?: string | null;
  durationMs?: number | null;
}
export interface FlowResult extends FlowSummary {
  taskType: FlowType;
  steps: FlowStep[];
  startTime?: string | null;
  endTime?: string | null;
  failStep?: string | null;
  failReason?: string | null;
  commitId?: string | null;
  configInfo?: {
    serverCheck?: string;
    databaseCheck?: string;
    workspacePath?: string;
    branch?: string;
    commitId?: string;
    dependencies?: string;
  } | string | null;
  diffSummary?: { path: string; additions: number | null; deletions: number | null }[] | string | null;
  selfCheck?: { conclusion: string; coverage: string[]; failedItems: string[] } | string | null;
  noChanges?: boolean;
}
export interface FlowLog {
  logText: string;
  nextOffset: number;
  hasMore?: boolean;
  eof: boolean;
}
export interface FlowDiff {
  diffText: string;
  truncated: boolean;
  message?: string;
}

const root = '/dev-flow/task';
async function read<T>(action: string, params: Record<string, string>, signal: AbortSignal) {
  const url = `${root}/${action}?${new URLSearchParams(params)}` as const;
  const result = await apiGetRaw<ApiResponse<T>>(url, 15000, signal);
  return unwrap(result);
}

export const developmentSubStages = {
  async trigger(reqId: string, taskType: FlowType) {
    const result = await apiPostRaw<ApiResponse<FlowSummary>>(`${root}/trigger`, { reqId, taskType }, 30000);
    const task = unwrap(result);
    if (!task?.taskId) throw new Error(result.message || '触发失败，请重试');
    return task;
  },
  status: (reqId: string, signal: AbortSignal) => read<FlowOverview>('status', { reqId }, signal),
  latest: (reqId: string, taskType: FlowType, signal: AbortSignal) =>
    read<FlowResult | null>('latest', { reqId, taskType }, signal),
  log: (taskId: FlowTaskId, offset: number, signal: AbortSignal) =>
    read<FlowLog>('log', { taskId: String(taskId), offset: String(offset) }, signal),
  diff: (taskId: FlowTaskId, signal: AbortSignal) => read<FlowDiff>('diff', { taskId: String(taskId) }, signal),
};
