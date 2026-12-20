/**
 * 【文件说明】定义四阶段自动需求文档流程的数据结构。
 * 【上游调用】api/requirements.ts、需求分析页面
 * 【模块依赖】无
 * 【应用场景】编辑文档、自动执行与查看版本。
 */
export type NodeCode = "requirement_proposal" | "product_design" | "technical_solution" | "acceptance_criteria";
export type RequirementCategory = "business" | "data" | "technical";
export type NodeStatus = "idle" | "queued" | "running" | "completed" | "failed";
export interface ResourceRef { kind: "model" | "standard" | "glossary" | "metric"; id: number }
export interface ResourceSnapshot extends ResourceRef { name: string; snapshot: Record<string, unknown> }
export interface InputDocument { node_code: NodeCode; id: number; version_no: number; name: string; content: string }
export interface InputSnapshot { idea?: string; background?: string; documents?: InputDocument[] }
export interface RequirementTemplate {
  code: NodeCode; name: string; output_name: string; input_label: string;
  sections: Array<{ key: string; title: string; hint: string }>;
}
export interface RequirementVersion {
  id: number; node_id: number; version_no: number; content: string; sections: Record<string, string>;
  input_snapshot: InputSnapshot; resource_snapshot: ResourceSnapshot[]; supplementary_materials: string;
  created_by: string; created_at: string;
}

export interface GenerationState {
  id: number; node_code: NodeCode; status: "running" | "succeeded" | "failed";
  message?: string; thread_id: string; captured_revision: number; created_at: string;
}
export interface RequirementNode {
  generation: GenerationState | null;
  id: number; node_code: NodeCode; sort_order: number; status: NodeStatus;
  draft_sections: Record<string, string>; supplementary_materials: string;
  input_snapshot: InputSnapshot; resource_snapshot: ResourceSnapshot[];
  current_output_version_id: number | null;
  current_version: RequirementVersion | null;
}
export interface RequirementSummary {
  category: RequirementCategory;
  id: number; number: string; title: string; owner: string; company_id: number; company_name: string;
  project_id: string; project_name: string; status: "idle" | "running" | "completed" | "failed" | "archived";
  current_node: NodeCode; revision: number; due_date: string | null; created_at: string; updated_at: string;
}
export interface RequirementDetail extends RequirementSummary {
  background: string; idea: string; nodes: RequirementNode[]; generation?: GenerationState;
  pipeline?: { id: number; status: "running" | "succeeded" | "failed"; current_node: NodeCode; message: string } | null;
}
export interface RequirementCreate {
  category?: RequirementCategory;
  title: string; company_name: string; project_id: string; owner: string;
  background: string; idea: string; due_date: string | null; idempotency_key: string;
}
export interface RequirementCommand { expected_revision: number; operator: string; idempotency_key: string }
export interface RequirementText { sections: Record<string, string>; supplementary_materials: string; resources: ResourceRef[] }
export interface RequirementEvent {
  id: number; node_code: NodeCode | null; event_type: string; operator: string;
  details: Record<string, unknown>; created_at: string;
}
