<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】手动执行沙箱准备、代码开发和开发联调，选择子流程查看本轮进度和产出。
 */
import { computed } from 'vue';
import { ArrowRight, Refresh, VideoPlay } from '@element-plus/icons-vue';
import SectionCard from '@/shared/components/SectionCard.vue';
import type { DevelopmentTask } from '@/modules/development/api/development';
import { flowTypes } from '@/modules/development/api/developmentSubStages';
import DevelopmentStageResult from './DevelopmentStageResult.vue';
import { flowLabel, flowNames as names, flowTag } from './developmentDisplay';
import { useDevelopmentSubStages } from './useDevelopmentSubStages';

const props = defineProps<{ task: DevelopmentTask; disabled: boolean }>();
const emit = defineEmits<{ changed: []; next: [] }>();
const {
  overview, selected, result, log, logTruncated, diff, logError, diffError, problem, linked, finished, loading, starting,
  select, trigger, disabled, dependency, refresh,
} = useDevelopmentSubStages(props, () => emit('changed'));
const hints = {
  DEV_PREPARE: '校验连接，准备工作区、代码和依赖',
  CODING: '按技术方案实现代码并检查改动',
  SELF_CHECK: '自测改动项和核心流程，输出自测报告',
};
const completed = computed(() => flowTypes.filter(type => overview.value?.[type].status === 'SUCCESS').length);
defineExpose({ refresh });
</script>

<template>
  <div class="sub-stages">
    <SectionCard title="开发子流程" class="stage-list">
      <template #actions>
        <ElText v-if="overview" type="info" size="small">已成功 {{ completed }}/{{ flowTypes.length }}</ElText>
      </template>
      <ElAlert v-if="!linked" type="warning" title="需先关联技术方案与项目仓库" :closable="false" />
      <nav aria-label="代码开发子流程">
        <div v-for="(type, index) in flowTypes" :key="type" class="flow-row" :class="{ selected: selected === type }">
          <ElRow align="middle" justify="space-between">
            <strong>{{ index + 1 }}. {{ names[type] }}</strong>
            <ElTag v-if="overview" size="small" :type="flowTag(overview[type].status)" disable-transitions>
              {{ flowLabel[overview[type].status] }}
            </ElTag>
          </ElRow>
          <ElText size="small" :type="dependency(type) ? 'info' : undefined">
            {{ linked && overview && dependency(type) || hints[type] }}
          </ElText>
          <ElRow align="middle" justify="space-between">
            <ElButton link type="primary" :disabled="!!starting" :aria-label="'查看' + names[type] + '结果'"
              :aria-current="selected === type ? 'step' : undefined" @click="select(type)">查看结果</ElButton>
            <ElButton :type="disabled(type) ? 'default' : 'primary'" size="small" :aria-label="names[type]" :icon="overview?.[type].taskId ? Refresh : VideoPlay"
              :loading="starting === type" :disabled="disabled(type)" @click="trigger(type)">
              {{ overview?.[type].status === 'RUNNING' ? '执行中' : overview?.[type].taskId ? '重新执行' : '执行' }}
            </ElButton>
          </ElRow>
        </div>
      </nav>
    </SectionCard>
    <SectionCard :title="names[selected]" class="stage-result">
      <template #actions>
        <ElSpace>
          <ElButton v-if="finished" type="primary" size="small" :disabled="!!starting || !!problem" @click="emit('next')">
            进入测试验证<ElIcon><ArrowRight /></ElIcon>
          </ElButton>
          <ElButton text circle :icon="Refresh" aria-label="刷新子流程" title="刷新子流程"
            :disabled="!!starting || loading" @click="refresh" />
        </ElSpace>
      </template>
      <ElAlert v-if="problem" :title="problem" type="error" :closable="false">
        <ElButton link @click="refresh">重试</ElButton>
      </ElAlert>
      <ElSkeleton v-if="loading" :rows="5" animated />
      <DevelopmentStageResult v-else-if="result" :key="result.taskId ?? selected" :type="selected" :result="result"
        :log="log" :log-truncated="logTruncated" :diff="diff" :log-error="logError" :diff-error="diffError" @retry="refresh" />
      <ElEmpty v-else-if="!problem" :description="dependency(selected) || '该子流程尚未执行'" :image-size="70" />
    </SectionCard>
  </div>
</template>

<style scoped>
.sub-stages { display: grid; align-items: start; grid-template-columns: minmax(0, 1fr); gap: 16px; }
.stage-list nav, .flow-row { display: grid; gap: 10px; }
.stage-list :deep(.el-card__body) { padding: 14px; }
.flow-row {
  padding: 12px;
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-lighter);
}
.flow-row.selected {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-7);
}
.flow-row.selected strong { color: var(--el-color-primary-dark-2); }
.flow-row .el-button.is-link { font-size: var(--el-font-size-small); }
@container development (width >= 640px) {
  .sub-stages { grid-template-columns: 264px minmax(0, 1fr); }
}
@container development (width < 640px) {
  .stage-list nav, .flow-row { gap: 6px; }
  .flow-row { padding: 8px 10px; }
  .stage-result :deep(.el-card__body) { padding: 14px; }
}
</style>
