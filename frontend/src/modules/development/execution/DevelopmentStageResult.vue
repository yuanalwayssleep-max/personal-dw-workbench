<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】查看最新执行的步骤、耗时、日志和失败原因，按流程展示配置、代码差异或自测报告。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { computed } from 'vue';
import { ElTableColumn } from 'element-plus';
import type { FlowDiff, FlowResult, FlowStep, FlowType } from '@/modules/development/api/developmentSubStages';
import { useCompactScreen } from '@/shared/composables/useCompactScreen';
import DevelopmentExecutionLog from './DevelopmentExecutionLog.vue';
import { date, flowLabel, flowOutput, flowTag, outputText, stepDuration } from './developmentDisplay';

const props = defineProps<{
  type: FlowType;
  result: FlowResult;
  log: string;
  logTruncated: boolean;
  logError: boolean;
  diff?: FlowDiff;
  diffError: boolean;
}>();
defineEmits<{ retry: [] }>();
const Column = ElTableColumn<FlowStep>;
const compact = useCompactScreen();
const title = { DEV_PREPARE: '配置信息', CODING: '改动文件', SELF_CHECK: '自测报告' };
const output = computed(() => outputText(flowOutput(props.type, props.result)));
const changes = computed(() => outputText(props.diff?.diffText || ''));
</script>

<template>
  <div class="stack execution-result">
    <ElRow class="toolbar" align="middle">
      <ElTag :type="flowTag(result.status)" disable-transitions>{{ flowLabel[result.status] }}</ElTag>
      <ElText v-if="result.startTime" size="small">开始 {{ date(result.startTime) }}</ElText>
      <ElText v-if="result.endTime" size="small">结束 {{ date(result.endTime) }}</ElText>
    </ElRow>
    <ElAlert v-if="result.status === 'FAILED' || result.status === 'TIMEOUT'" type="error" show-icon
      :title="outputText(result.failStep || flowLabel[result.status])" :closable="false">
      <span class="multiline">{{ outputText(result.failReason || (result.status === 'TIMEOUT' ? '执行超过30分钟' : '执行失败')) }}</span>
    </ElAlert>
    <ResizableTable v-if="result.steps?.length" :data="result.steps" size="small" aria-label="执行步骤">
      <Column label="执行步骤" prop="name" min-width="100" />
      <Column label="状态" width="70">
        <template #default="{ row }">
          <ElText size="small" :type="flowTag(row.status)">{{ flowLabel[row.status] }}</ElText>
        </template>
      </Column>
      <Column label="耗时" :width="compact ? 82 : 105" align="right">
        <template #default="{ row }">{{ stepDuration(row) }}</template>
      </Column>
    </ResizableTable>
    <DevelopmentExecutionLog :log="log" :truncated="logTruncated ? 'start' : false" max-height="180px">
      <ElButton v-if="logError" link type="primary" @click="$emit('retry')">日志加载失败，点击重试</ElButton>
    </DevelopmentExecutionLog>
    <ElText v-if="type === 'CODING' && result.noChanges">无代码改动</ElText>
    <template v-else>
      <div v-if="output" class="result-block">
        <strong>{{ title[type] }}</strong>
        <ElScrollbar class="output" max-height="340px"><pre class="multiline">{{ output }}</pre></ElScrollbar>
      </div>
      <div v-if="type === 'CODING' && (diff?.diffText || diffError || diff?.truncated)" class="result-block">
        <strong>代码改动对比</strong>
        <ElText v-if="diff?.truncated" type="warning">{{ diff.message || '差异超过 1 MB，仅展示截断内容。' }}</ElText>
        <ElButton v-if="diffError" link type="primary" @click="$emit('retry')">代码差异加载失败，点击重试</ElButton>
        <ElScrollbar v-if="diff?.diffText" class="output" max-height="420px">
          <pre>{{ changes }}</pre>
        </ElScrollbar>
      </div>
    </template>
  </div>
</template>

<style scoped>
.execution-result { gap: 14px; }
.result-block { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
.output { background: var(--el-fill-color-light); border-radius: var(--el-border-radius-base); }
pre { margin: 0; padding: 12px; font-size: var(--el-font-size-small); line-height: 1.7; }
</style>
