<script setup lang="ts">
/**
 * 【页面名称】Agent 架构图
 * 【页面路径】agent管理->Agent 架构图 /agents/architecture
 * 【页面业务场景描述】绘制主从调度关系，支持拖动、缩放、相邻节点高亮和查看节点详情。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { init, use, type ECharts } from "echarts/core";
import { GraphChart } from "echarts/charts";
import { SVGRenderer } from "echarts/renderers";
import type { AgentArchitecture, ArchitectureNode } from "../api/agentArchitecture";
import { branchesOf, graphSeries } from "../architectureGraph";

use([GraphChart, SVGRenderer]);
const props = defineProps<{ data: AgentArchitecture; expanded: boolean }>();
const emit = defineEmits<{ select: [node: ArchitectureNode] }>();
const tree = computed(() => branchesOf(props.data, props.expanded));
const host = ref<HTMLDivElement>();
let chart: ECharts | undefined;
let observer: ResizeObserver | undefined;

function reset() {
  if (!chart || !host.value?.clientWidth || !host.value.clientHeight) return;
  chart.resize();
  chart.setOption({
    animation: false,
    series: [graphSeries(tree.value, chart.getWidth(), chart.getHeight())],
  }, { notMerge: true });
}

onMounted(() => {
  chart = init(host.value!, undefined, { renderer: "svg" });
  chart.on("click", { dataType: "node" }, event => {
    const id = (event.data as { id: string }).id;
    const node = props.data.nodes.find(item => item.id === id);
    if (node) emit("select", node);
  });
  observer = new ResizeObserver(reset);
  observer.observe(host.value!);
});
watch(tree, reset, { flush: "post" });
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
  chart = undefined;
});
defineExpose({ reset });
</script>

<template>
  <div ref="host" class="chart" role="img" aria-label="Agent 派发关系与执行能力"
    :style="{ '--branch-height': tree.slots * 62 + 'px' }" />
</template>

<style scoped>
.chart {
  min-height: 320px;
  contain: size;
  border-radius: var(--el-border-radius-base);
  background: radial-gradient(var(--el-border-color-light) 1px, transparent 1px) 0 0 / 20px 20px,
              var(--el-bg-color);
}
@container (width < 820px) {
  .chart { min-height: max(320px, var(--branch-height)); }
}
</style>
