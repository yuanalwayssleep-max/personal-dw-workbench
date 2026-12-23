<script setup lang="ts">
/**
 * 【文件说明】统一 Element Plus 表格的桌面列宽拖动和窄屏布局。
 * 【上游调用】管理列表、首页排行、导入预览、明细抽屉和执行步骤表格。
 * 【模块依赖】ElTable、useCompactScreen、layout.css。
 * 【应用场景】整表可用 disable-resize 关闭拖动，单列可设置 :resizable="false"。
 */
import type { TableColumnCtx } from "element-plus";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";

defineProps<{ disableResize?: boolean }>();
const compact = useCompactScreen();

// Element Plus 的 min-width 只控制初始布局，原本较窄的行号等列允许保留原宽。
function limitColumnWidth(width: number, previous: number, column: TableColumnCtx) {
  const minimum = Math.min(88, previous);
  if (width < minimum) column.width = column.realWidth = minimum;
}
</script>

<template>
  <ElTable
    :key="compact ? 'compact' : 'desktop'"
    class="resizable-table"
    :border="!compact && !disableResize"
    @header-dragend="limitColumnWidth"
  >
    <slot />
  </ElTable>
</template>
