/**
 * 【文件说明】按开发任务读取会话和流程树，提交消息及单节点重跑。
 * 【上游调用】开发工作台的会话和流程面板
 * 【模块依赖】shared/http/client.ts
 * 【应用场景】在一个任务内跟踪产出，单节点重跑时保留下游结果。
 */
import { unwrapCompatible } from "@/shared/http/response";
import { apiGetRaw, apiPostRaw } from '@/shared/http/client';
import type { ApiResponse } from "@/shared/types/api";

export type WorkspaceId = string | number;
export interface WorkspaceMessage {
  id: WorkspaceId;
  role: 'user' | 'assistant' | 'system';
  content: string;
  createTime: string;
}
export type NodeStatus = 'SUCCESS' | 'RUNNING' | 'FAILED' | 'NOT_STARTED';
export interface FlowNode {
  nodeId: WorkspaceId;
  nodeName: string;
  status: NodeStatus;
  startTime: string | null;
  endTime: string | null;
  reexecuteFlag: number | boolean;
  reexecutable?: boolean;
  children: FlowNode[];
}
export interface WorkspaceFlow {
  nodeCount: number;
  runningCount: number;
  list: FlowNode[];
}
interface Reexecution {
  nodeId: WorkspaceId;
  status: 'RUNNING';
  reexecuteTime: string;
  message: WorkspaceMessage;
}

const root = (id: string) => `/requirement/${encodeURIComponent(id)}` as const;
type Path = `/${string}`;
async function result<T extends object>(request: Promise<T | ApiResponse<T>>): Promise<T> {
  const value = unwrapCompatible(await request);
  if (!value) throw new Error('响应格式错误');
  return value;
}
function get<T extends object>(path: Path, signal: AbortSignal) {
  return result<T>(apiGetRaw(path, 15000, signal));
}
function post<T extends object>(path: Path, body?: unknown) {
  return result<T>(apiPostRaw(path, body, 30000));
}

export const workspaceApi = {
  messages: (id: string, page: number, signal: AbortSignal) =>
    get<{ list: WorkspaceMessage[]; total: number }>(`${root(id)}/messages?page=${page}&size=50`, signal),
  send: (id: string, content: string) => post<WorkspaceMessage>(`${root(id)}/messages`, { content }),
  flow: (id: string, signal: AbortSignal) => get<WorkspaceFlow>(`${root(id)}/flow-nodes`, signal),
  reexecute: (id: string, nodeId: WorkspaceId, confirmRelease: boolean, instruction?: string) =>
    post<Reexecution>(`${root(id)}/flow-nodes/${encodeURIComponent(nodeId)}/reexecute${confirmRelease ? '?confirm_release=true' : ''}`,
      instruction === undefined ? undefined : { instruction }),
};
