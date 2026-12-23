<script setup lang="ts">
/**
 * 【文件说明】统一列表翻页、禁用状态和窄屏布局。
 * 【上游调用】通用管理页、环境管理、代码仓库、提示词列表
 * 【模块依赖】Element Plus、useCompactScreen
 * 【应用场景】单页时隐藏分页，窄屏保留前后翻页操作。
 */
import { useCompactScreen } from "@/shared/composables/useCompactScreen";

const props = withDefaults(defineProps<{
  page: number;
  pageSize: number;
  total: number;
  disabled?: boolean;
  alwaysShow?: boolean;
  small?: boolean;
  background?: boolean;
}>(), { background: true });
const emit = defineEmits<{ change: [page: number] }>();
const compact = useCompactScreen();

function change(target: number) {
  if (!props.disabled && target !== props.page) emit("change", target);
}
</script>

<template>
  <ElPagination v-if="alwaysShow || total > pageSize" :current-page="page" :page-size="pageSize"
    :total="total" :disabled="disabled" :background="background" :pager-count="5"
    :size="small || compact ? 'small' : 'default'" :layout="compact ? 'prev, next' : 'prev, pager, next'"
    @update:current-page="change" />
</template>
