<script setup lang="ts">
/**
 * 【页面名称】AI 交互趋势图
 * 【页面路径】首页 /home
 * 【页面业务场景描述】按天展示会话数和发送消息数双折线、输入和输出 Token 堆叠柱，单日展示汇总柱。
 */
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { init, use, type ECharts } from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import type { EChartsOption } from "echarts";
import { tokenCoverage, type DailyTrend } from "../aiOverview";

use([BarChart, LineChart, GridComponent, TooltipComponent, SVGRenderer]);
const props = defineProps<{ days: DailyTrend[]; tokens: boolean; labels: string[] }>();
const element = ref<HTMLDivElement>();
const axisNumber = new Intl.NumberFormat("en-US", { notation: "compact" });
let chart: ECharts | undefined;
let observer: ResizeObserver | undefined;

function render() {
  if (!chart || !element.value) return;
  const { days, labels, tokens } = props;
  const bars = tokens || days.length === 1;
  const fields = tokens ? ["input_tokens", "output_tokens"] as const : ["active_sessions", "turns"] as const;
  const options: EChartsOption = {
    color: [getComputedStyle(element.value).getPropertyValue("--el-color-primary-dark-2").trim(), "#4a96c5"],
    animationDuration: 250,
    grid: { left: 4, right: 16, top: 12, bottom: 4, outerBoundsMode: "same" },
    tooltip: {
      trigger: "axis", confine: true, renderMode: "richText",
      formatter(params) {
        const index = (Array.isArray(params) ? params[0] : params)?.dataIndex;
        const day = days[index];
        if (!day) return "";
        const lines = fields.map((key, i) => `${labels[i]}  ${day[key]?.toLocaleString("zh-CN") ?? "—"}`);
        return [day.date, ...lines, tokens && tokenCoverage(day)].filter(Boolean).join("\n");
      },
    },
    xAxis: {
      type: "category", data: days.map(day => day.date.slice(5).replace("-", "/")),
      boundaryGap: bars, axisTick: { show: false }, axisLine: { show: false },
      axisLabel: { hideOverlap: true, margin: 12 },
    },
    yAxis: {
      type: "value", minInterval: 1, splitNumber: 4,
      axisLabel: { formatter: (value: number) => axisNumber.format(value) },
      splitLine: { lineStyle: { color: "#e3ebe2", type: "dashed" } },
    },
    series: fields.map((key, i) => {
      const data = days.map(day => day[key]);
      return bars
        ? { type: "bar", name: labels[i], data, stack: tokens ? "usage" : undefined, barMaxWidth: 38 }
        : { type: "line", name: labels[i], data, symbol: "circle", symbolSize: 6, lineStyle: { width: 2.5 } };
    }),
  };
  chart.setOption(options, { notMerge: true });
}

onMounted(() => {
  chart = init(element.value!, undefined, { renderer: "svg" });
  render();
  observer = new ResizeObserver(() => chart?.resize());
  observer.observe(element.value!);
});
watch(() => props.days, render);
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
  chart = undefined;
});
</script>

<template>
  <div ref="element" class="chart" role="img" :aria-label="labels.join('和') + '统计图'" />
</template>

<style scoped>
.chart { height: 100%; }
</style>
