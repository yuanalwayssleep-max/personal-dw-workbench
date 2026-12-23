<script setup lang="ts">
/**
 * 【页面名称】AI 交互与用量趋势
 * 【页面路径】首页 /home
 * 【页面业务场景描述】说明每日交互与 Token 指标，区分没有活动和缺少用量的情况。
 */
import { computed, defineAsyncComponent } from "vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import AiMetricLabel from "./AiMetricLabel.vue";
import type { DailyTrend } from "../aiOverview";

const AiTrendChart = defineAsyncComponent(() => import("./AiTrendChart.vue"));
const props = defineProps<{ kind: "interaction" | "tokens"; days: DailyTrend[] }>();
const isToken = computed(() => props.kind === "tokens");
const series = {
  interaction: [
    { label: "活跃会话数", hint: "统计区间内的活跃会话数。" },
    { label: "会话消息数", hint: "统计区间内的发送给agent的消息数。" },
  ],
  tokens: [
    { label: "输入 Token", hint: "AI 当天读取了多少内容，包括你发的消息、系统提供的要求以及一起发送的历史聊天记录。" },
    { label: "输出 Token", hint: "AI 当天生成了多少内容，包括回答、代码、文档等。" },
  ],
};
const labels = computed(() => series[props.kind].map(item => item.label));
const empty = computed(() => {
  if (!isToken.value) return props.days.some(day => day.turns) ? "" : "本时段暂无对话";
  if (props.days.every(day => !day.model_calls && day.total_tokens === null)) return "本时段尚未开始采集";
  const calls = props.days.filter(day => day.model_calls);
  if (!calls.length) return "本时段暂无模型调用记录";
  return calls.every(day => day.total_tokens === null) ? "模型未返回 Token 用量" : "";
});
</script>

<template>
  <SectionCard :title="(isToken ? 'Token 消耗' : 'AI 交互') + (days.length === 1 ? '汇总' : '趋势')">
    <template #actions>
      <ElSpace wrap :size="14">
        <AiMetricLabel v-for="(item, index) in series[kind]" :key="item.label" :hint="item.hint">
          <span class="legend" :class="{ secondary: index }">{{ item.label }}</span>
        </AiMetricLabel>
      </ElSpace>
    </template>
    <div class="plot">
      <ElEmpty v-if="empty" :description="empty" :image-size="64" />
      <AiTrendChart v-else :days="days" :labels="labels" :tokens="isToken" />
    </div>
  </SectionCard>
</template>

<style scoped>
.legend { display: inline-flex; align-items: center; gap: 5px; font-size: var(--el-font-size-small); color: var(--el-text-color-regular); }
.legend::before { content: ""; background-color: var(--el-color-primary-dark-2); width: 9px; height: 9px; border-radius: 3px; }
.legend.secondary::before { background-color: #4a96c5; }
.plot { height: 208px; }
@container (width > 760px) {
  /* 图表跟随卡片缩放，避免上一次渲染的 SVG 高度撑开网格。 */
  .plot { height: auto; min-height: 130px; contain: size; }
}
.plot :deep(.el-empty) { height: 100%; padding: 0; }
</style>
