/**
 * 【页面名称】Agent 架构图
 * 【页面路径】agent管理->Agent 架构图 /agents/architecture
 * 【页面业务场景描述】读取当前后端部署的 Agent、可执行能力和关联关系。
 */
import { apiGet } from "@/shared/http/client";

export interface ArchitectureNode {
  id: string;
  name: string;
  type: "master" | "agent" | "capability";
  description: string;
  scenarios: string[];
  tools: string[];
  routes: string[];
}

export interface AgentArchitecture {
  generated_at: string;
  nodes: ArchitectureNode[];
  edges: { source: string; target: string; label: string }[];
}

export function getAgentArchitecture(signal: AbortSignal) {
  return apiGet<AgentArchitecture>("/agents/architecture", undefined, signal);
}
