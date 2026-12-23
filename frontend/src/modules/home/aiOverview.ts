/**
 * 【页面名称】首页 AI 交互概览
 * 【页面路径】首页 /home
 * 【页面业务场景描述】查询登录用户的交互汇总、每日趋势和 Agent 排行，保留未知用量。
 */
import { apiGet } from "@/shared/http/client";

export const periods = [
  { label: "今日", value: "today" },
  { label: "昨日", value: "yesterday" },
  { label: "近 7 天", value: "7d" },
  { label: "近 30 天", value: "30d" },
] as const;
export type Period = typeof periods[number]["value"];

interface Usage {
  model_calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  missing_usage: number;
}
interface Interactions extends Usage {
  active_sessions: number;
  turns: number;
}
export interface DailyTrend extends Interactions {
  date: string;
}
export interface AgentUsage extends Usage {
  agent_code: string;
  agent_name: string;
  participating_turns: number;
  run_count: number;
  failed_model_calls: number;
}
export interface AiOverview {
  summary: Interactions & { active_agents: number; avg_reply_seconds: number | null };
  daily_trend: DailyTrend[];
  agent_ranking: AgentUsage[];
  metadata: {
    period: Period;
    start_date: string;
    end_date: string;
    updated_at: string;
    timezone: "Asia/Shanghai";
    collection_started_at: string;
    partial_history: boolean;
  };
}

export function fetchAiOverview(period: Period, signal: AbortSignal) {
  return apiGet<AiOverview>(`/dashboard/ai-overview?period=${period}`, undefined, signal);
}

export function tokenCoverage(usage: Usage) {
  if (!usage.model_calls && usage.total_tokens === null) return "尚未开始采集";
  if (!usage.missing_usage) return "";
  const status = usage.total_tokens === null ? "用量未知" : "部分统计";
  return `${status}，${usage.missing_usage.toLocaleString("zh-CN")} 次调用未返回用量`;
}
