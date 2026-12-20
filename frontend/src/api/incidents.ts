/**
 * 【文件说明】管理问题卡片、排查步骤和关联证据。
 * 【上游调用】stores/workspace.ts、IncidentForm.vue、IncidentTimelinePage.vue
 * 【模块依赖】client.ts、@/types/api
 * 【应用场景】新建问题、补录排查过程、回看时间线。
 */

import type { Incident, IncidentLink, TraceStep } from "@/types/api";
import { apiPost, getItems } from "./client";

/** 创建问题卡片时提交的字段，根因、修复动作和复盘结论留待后续分析。 */
type IncidentInput = Pick<
  Incident,
  "environment_id" | "title" | "incident_type" | "severity" | "status" | "symptom_desc" | "impact_scope"
>;

/** 新增排查步骤时，所属问题的 ID 通过 URL 传递。 */
type StepInput = Pick<TraceStep, "action_type" | "action_desc" | "evidence_ref" | "intermediate_conclusion">;

/** 问题卡片及其回溯时间线。以下方法中的 id 均为问题卡片 ID。 */
export const incidents = {
  list: () => getItems<Incident>("/incidents"),
  create: (body: IncidentInput) => apiPost<Incident, IncidentInput>("/incidents", body),
  /** 获取时间线中的排查动作、证据引用和中间结论。 */
  steps: (id: number) => getItems<TraceStep>(`/incidents/${id}/trace-steps`),
  /** 获取问题关联的对象及其关联角色，用于展示分析证据。 */
  links: (id: number) => getItems<IncidentLink>(`/incidents/${id}/links`),
  addStep: (id: number, body: StepInput) => apiPost<TraceStep, StepInput>(`/incidents/${id}/trace-steps`, body),
};
