<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】展示设计节点和代码开发子流程的脱敏执行日志，向上翻阅时暂停自动跟随。
 */
import { computed, onMounted, ref, watch } from 'vue';
import type { ScrollbarInstance } from 'element-plus';
import { outputText } from './developmentDisplay';

const props = defineProps<{
  log: string;
  maxHeight?: string;
  emptyText?: string;
  truncated?: boolean | 'start';
}>();
const text = computed(() => outputText(props.log));
const logs = ref<ScrollbarInstance>();
let following = true;

// 在滚动时记录阅读位置，避免窄屏换行后把高度变化误判成用户向上翻阅。
function trackScroll() {
  const wrap = logs.value?.wrapRef;
  if (wrap) following = wrap.scrollHeight - wrap.scrollTop - wrap.clientHeight <= 24;
}
function scrollToEnd() {
  const wrap = logs.value?.wrapRef;
  if (following && wrap) logs.value?.setScrollTop(wrap.scrollHeight);
}
onMounted(scrollToEnd);
watch(text, scrollToEnd, { flush: 'post' });
</script>

<template>
  <section class="execution-log" aria-label="执行日志">
    <ElRow align="middle" justify="space-between">
      <strong>执行日志</strong>
      <ElText v-if="truncated" type="warning" size="small">
        {{ truncated === 'start' ? '日志较长，仅显示最近的内容' : '中间部分日志已截断' }}
      </ElText>
    </ElRow>
    <ElScrollbar ref="logs" :max-height="maxHeight" class="output" @scroll="trackScroll">
      <pre class="multiline">{{ text || emptyText || '暂无执行日志' }}</pre>
    </ElScrollbar>
    <slot />
  </section>
</template>

<style scoped>
.execution-log { display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); gap: 8px; }
.output { background: var(--el-fill-color-light); border-radius: var(--el-border-radius-base); }
.output :deep(.el-scrollbar__wrap) { overflow-anchor: none; }
pre { margin: 0; padding: 12px; font-size: var(--el-font-size-small); line-height: 1.7; }
</style>
