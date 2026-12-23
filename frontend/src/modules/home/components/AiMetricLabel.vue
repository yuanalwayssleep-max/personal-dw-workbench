<script setup lang="ts">
/**
 * 【页面名称】首页指标说明
 * 【页面路径】首页 /home
 * 【页面业务场景描述】在概览卡片、趋势图例和 Agent 排行中统一展示指标解释。
 */
import { ref } from "vue";
import { InfoFilled } from "@element-plus/icons-vue";

defineProps<{ hint: string }>();
// 同一设备可能同时支持鼠标和触屏，按本次操作选择触发方式。
const touch = ref(false);

function handleClick(event: MouseEvent) {
  // 排行表头保留文字排序，点击说明图标只查看解释。
  if (event.target instanceof Element && event.target.closest(".help")) event.stopPropagation();
}
</script>

<template>
  <ElTooltip placement="top" :trigger="touch ? 'click' : ['hover', 'focus']" :hide-after="0" :show-after="touch ? 0 : 120">
    <template #content><span class="explanation">{{ hint }}</span></template>
    <span class="metric-label" tabindex="0" @pointerenter="touch = $event.pointerType === 'touch'" @click="handleClick">
      <slot />
      <ElIcon class="help"><InfoFilled /></ElIcon>
    </span>
  </ElTooltip>
</template>

<style scoped>
.metric-label { display: inline-flex; align-items: center; gap: 5px; vertical-align: middle; }
.help { flex: none; color: var(--el-text-color-placeholder); font-size: var(--el-font-size-extra-small); cursor: help; }
.explanation { display: block; max-width: min(26em, calc(100vw - 56px)); line-height: 1.6; }
</style>
