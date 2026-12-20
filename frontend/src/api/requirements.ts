/**
 * 【文件说明】访问需求列表、四节点自动文档和版本历史接口。
 * 【上游调用】需求分析页面、useRequirementWorkflow
 * 【模块依赖】client.ts、types/requirement
 * 【应用场景】持久保存需求、更新文本后自动执行后续节点。
 */
import { apiDelete, apiGet, apiPost, apiPut, getItems } from "./client";
import type { NodeCode, RequirementCommand, RequirementCreate, RequirementDetail, RequirementText,
  RequirementEvent, RequirementSummary, RequirementTemplate, RequirementVersion } from "@/types/requirement";
const base = "/requirements";
const nodePath = (id: number, code: NodeCode) => `${base}/${id}/nodes/${code}`;
export const requirements = {
  templates: () => getItems<RequirementTemplate>(`${base}/templates`),
  list: (params: URLSearchParams) => apiGet<{ items: RequirementSummary[]; total: number; completed_total: number }>(`${base}?${params}`),
  get: (id: number) => apiGet<RequirementDetail>(`${base}/${id}`),
  rename: (id: number, payload: RequirementCommand & { title: string }) =>
    apiPut<RequirementDetail, typeof payload>(`${base}/${id}/title`, payload),
  remove: (id: number, payload: RequirementCommand) => apiDelete(`${base}/${id}?${new URLSearchParams({
    expected_revision: String(payload.expected_revision), operator: payload.operator, idempotency_key: payload.idempotency_key,
  })}`),
  create: (payload: RequirementCreate) => apiPost<RequirementDetail, RequirementCreate>(base, payload, 240000),
  update: (id: number, code: NodeCode, payload: RequirementText & RequirementCommand & { output_version_id: number | null }) =>
    apiPost<RequirementDetail, typeof payload>(`${nodePath(id, code)}/update`, payload),
  advice: (id: number, code: NodeCode, payload: RequirementText & RequirementCommand & { output_version_id: number | null; instruction: string }) =>
    apiPost<RequirementDetail, typeof payload>(`${nodePath(id, code)}/advice`, payload, 240000),
  metadata: (id: number, payload: RequirementCommand & { title: string; owner: string; due_date: string | null }) =>
    apiPut<RequirementDetail, typeof payload>(`${base}/${id}`, payload),
  archive: (id: number, payload: RequirementCommand) => apiPost<RequirementDetail, typeof payload>(`${base}/${id}/archive`, payload),
  versions: (id: number, code: NodeCode) => getItems<Pick<RequirementVersion, "id" | "version_no" | "created_by" | "created_at">>(`${nodePath(id, code)}/versions`),
  version: (id: number, version: number) => apiGet<RequirementVersion>(`${base}/${id}/versions/${version}`),
  events: (id: number) => getItems<RequirementEvent>(`${base}/${id}/events`),
};
