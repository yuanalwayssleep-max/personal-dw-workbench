<script setup lang="ts">
/**
 * 【页面名称】AI 交互指标卡
 * 【页面路径】首页 /home
 * 【页面业务场景描述】展示所选时段的会话、消息、Agent、模型调用和 Token 消耗汇总。
 */
import { ChatDotRound, ChatLineRound, Connection, Cpu, Coin, Timer } from "@element-plus/icons-vue";
import AiMetricLabel from "./AiMetricLabel.vue";
import type { AiOverview } from "../aiOverview";

const props = defineProps<{ summary: AiOverview["summary"]; beforeCollection: boolean }>();
const metrics = [
  { key: "active_sessions", title: "活跃会话数", icon: ChatDotRound,
    hint: "所有用户活跃的会话数。" },
  { key: "turns", title: "会话消息数", icon: ChatLineRound,
    hint: "当前成功发送给 AI 的消息条数。" },
  { key: "active_agents", title: "使用过的agent数", icon: Connection,
    hint: "一共有多少种agent帮你干过活。" },
  { key: "model_calls", title: "大模型调用次数", icon: Cpu,
    hint: "所有agent调用模型总次数。" },
  { key: "total_tokens", title: "Token 总消耗", icon: Coin,
    hint: "输入输出token总消耗" },
  { key: "avg_reply_seconds", title: "Agent 平均回复时长", icon: Timer,
    hint: "按提问日期统计，从首次发送到回复完成的平均时长。仅计成功回复，重试包含等待时间，多 Agent 协作只计一次。" },
] as const;
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });
function valueFor(key: typeof metrics[number]["key"]) {
  if (props.beforeCollection && ["active_agents", "model_calls", "total_tokens"].includes(key)) return null;
  return props.summary[key];
}
function display(key: typeof metrics[number]["key"]) {
  const value = valueFor(key);
  if (value == null) return "—";
  if (key === "avg_reply_seconds") {
    if (value > 0 && value < 1) return "<1s";
    const seconds = Math.round(value);
    const minutes = Math.floor(seconds / 60);
    return minutes ? `${minutes}m${seconds % 60}s` : `${seconds}s`;
  }
  return value >= 100_000 ? compact.format(value) : value.toLocaleString("zh-CN");
}
</script>

<template>
  <div class="stats">
    <div v-for="metric in metrics" :key="metric.key" class="stat">
      <AiMetricLabel :hint="metric.hint">
        <span class="metric-title">
          <ElIcon :size="17"><component :is="metric.icon" /></ElIcon>
          {{ metric.title }}
        </span>
      </AiMetricLabel>
      <strong :title="metric.key === 'avg_reply_seconds' ? display(metric.key) : valueFor(metric.key)?.toLocaleString('zh-CN')">{{ display(metric.key) }}</strong>
    </div>
  </div>
</template>

<style scoped>
.stats { display: grid; grid-template-columns: repeat(6, 1fr); row-gap: 20px; }
.stat { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; padding-inline: clamp(8px, 1.6cqw, 28px); }
.stat + .stat { border-left: 1px solid var(--el-border-color-light); }
.metric-title { display: inline-flex; align-items: center; gap: 6px; color: var(--el-text-color-regular); cursor: help; }
.metric-title .el-icon { color: var(--el-color-primary); }
.stat strong { font-size: clamp(24px, min(2.5cqw, 4dvh), 32px); font-weight: 600; letter-spacing: -.025em; }
@container (width > 760px) {
  .stats { row-gap: clamp(6px, 5dvh - 28px, 20px); }
  .stat { gap: clamp(2px, 2dvh - 11px, 6px); }
}
@container (width > 1000px) {
  .stat { padding-inline: clamp(8px, 4cqw - 32px, 28px); }
  .metric-title { white-space: nowrap; }
}
@container (max-width: 1000px) {
  .stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .stat:nth-child(4) { border-left: 0; }
}
@container (760px < width <= 1000px) {
  .stat { flex-direction: row; align-items: center; justify-content: space-between; }
  .metric-title { font-size: var(--el-font-size-small); }
}
@container (max-width: 635px) {
  .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stat { padding-inline: 4px; }
  .stat:nth-child(odd) { border-left: 0; }
  .stat:nth-child(even) { padding-left: 12px; border-left: 1px solid var(--el-border-color-light); }
  .metric-title { gap: 4px; font-size: var(--el-font-size-small); }
}
@container (max-width: 390px) {
  .metric-title .el-icon { display: none; }
}
@container (max-width: 340px) {
  .stats { grid-template-columns: minmax(0, 1fr); }
  .stat:nth-child(even) { padding-left: 4px; border-left: 0; }
}
</style>
