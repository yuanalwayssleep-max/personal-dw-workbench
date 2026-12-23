<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】纵向展示主流程和可收起的子任务，跟踪代码开发三个子流程的执行状态。
 */
import { computed, reactive } from 'vue';
import { ArrowDown, Check, Clock, Close, Loading, Refresh, Setting } from '@element-plus/icons-vue';
import SectionCard from '@/shared/components/SectionCard.vue';
import type { FlowNode, WorkspaceId } from '@/modules/development/api/developmentWorkspace';
import { date, flowName, NODE_STATUS_COLOR, nodeLabel } from './developmentDisplay';

const props = defineProps<{ nodes: FlowNode[]; loading: boolean; error: boolean }>();
defineEmits<{ reload: []; manage: [] }>();
const stepStatus = { SUCCESS: 'success', RUNNING: 'process', FAILED: 'error', NOT_STARTED: 'wait' } as const;
const taskIcon = { SUCCESS: Check, RUNNING: Loading, FAILED: Close, NOT_STARTED: Clock };
const collapsed = reactive(new Set<WorkspaceId>());
const completed = computed(() => props.nodes.filter(node => node.status === 'SUCCESS').length);
const nextStep = computed(() => {
  // 单独重跑子任务时，主节点可能仍为成功，避免同时提示推进下游。
  const busy = (node: FlowNode) => node.status === 'RUNNING' || node.status === 'FAILED';
  if (props.nodes.some(node => busy(node) || node.children.some(busy))) return;
  return props.nodes.find(node => node.status === 'NOT_STARTED')?.nodeId;
});
function toggle(id: WorkspaceId) {
  if (collapsed.has(id)) collapsed.delete(id);
  else collapsed.add(id);
}
function nodeTime(node: FlowNode) {
  return `开始时间：${date(node.startTime)}　结束时间：${date(node.endTime)}`;
}
</script>

<template>
  <SectionCard title="开发流程" class="flow-panel" shadow="never">
    <template #actions>
      <ElButton class="manage" :icon="Setting" size="small" @click="$emit('manage')">执行管理</ElButton>
      <div class="flow-actions">
        <template v-if="nodes.length">
          <ElText size="small" :aria-label="`主流程已完成 ${completed} / ${nodes.length}`">
            <span class="progress-label">主流程已完成 </span><b>{{ completed }}</b> / {{ nodes.length }}
          </ElText>
          <span class="segments" aria-hidden="true">
            <i v-for="node in nodes" :key="node.nodeId" :class="{ done: node.status === 'SUCCESS' }" />
          </span>
        </template>
        <ElButton text circle :icon="Refresh" aria-label="刷新开发流程" title="刷新开发流程"
          :disabled="loading" @click="$emit('reload')" />
      </div>
    </template>
    <ElScrollbar>
      <div class="legend" aria-label="节点状态图例">
        <span v-for="(color, status) in NODE_STATUS_COLOR" :key="status">
          <ElBadge is-dot :color="color" />
          {{ nodeLabel[status] }}
        </span>
      </div>
      <ElSkeleton v-if="loading" animated :rows="4" />
      <template v-else>
        <ElAlert v-if="error" type="warning" :closable="false" title="流程加载失败">
          <ElButton link type="primary" @click="$emit('reload')">重新加载</ElButton>
        </ElAlert>
        <ElSteps v-if="nodes.length" direction="vertical" space="auto" class="flow-steps" aria-label="任务开发流程">
          <ElStep v-for="node in nodes" :key="node.nodeId" :status="stepStatus[node.status]"
            :class="{ next: node.nodeId === nextStep }" :style="{ '--status-color': NODE_STATUS_COLOR[node.status] }">
            <template #title>
              <ElTooltip placement="left" :enterable="false" :trigger-keys="[]" :show-after="200" :content="nodeTime(node)">
                <div class="node-row">
                  <ElButton v-if="node.children.length" link :aria-expanded="!collapsed.has(node.nodeId)"
                    @click="toggle(node.nodeId)">
                    <strong>{{ node.nodeName }}</strong>
                    <ElIcon :class="{ folded: collapsed.has(node.nodeId) }"><ArrowDown /></ElIcon>
                  </ElButton>
                  <strong v-else>{{ node.nodeName }}</strong>
                  <ElTag v-if="node.nodeId === nextStep" size="small" disable-transitions>下一步</ElTag>
                  <span class="status">{{ nodeLabel[node.status] }}</span>
                </div>
              </ElTooltip>
            </template>
            <template #description>
              <div v-if="node.children.length && !collapsed.has(node.nodeId)" class="subtasks">
                <ElTooltip v-for="child in node.children" :key="child.nodeId" placement="left"
                  :enterable="false" :show-after="200" :content="nodeTime(child)">
                  <div class="subtask" :style="{ '--status-color': NODE_STATUS_COLOR[child.status] }">
                    <ElIcon :class="{ 'is-loading': child.status === 'RUNNING' }" role="img" :aria-label="nodeLabel[child.status]">
                      <component :is="taskIcon[child.status]" />
                    </ElIcon>
                    <span>{{ flowName(child.nodeId, child.nodeName) }}</span>
                    <span v-if="node.nodeId === 'development' || child.status !== 'SUCCESS'" class="status">{{ nodeLabel[child.status] }}</span>
                  </div>
                </ElTooltip>
              </div>
            </template>
          </ElStep>
        </ElSteps>
        <ElEmpty v-else-if="!error" description="暂无流程节点" :image-size="44" />
      </template>
    </ElScrollbar>
  </SectionCard>
</template>

<style scoped>
.flow-panel { container: flow / size; }
.manage { margin-right: auto; }
.flow-actions, .segments, .legend, .legend span, .node-row, .subtask { display: flex; align-items: center; }
.flow-actions { gap: 8px; }
.flow-actions b { color: var(--el-color-primary); font-size: var(--el-font-size-base); }
.segments { gap: 3px; width: 58px; }
.segments i { flex: 1; height: 5px; border-radius: 2px; background: var(--el-border-color-light); }
.segments .done { background: var(--el-color-primary); }
.legend { gap: 6px 14px; flex-wrap: wrap; margin-bottom: 14px; font-size: var(--el-font-size-small); }
.legend span { gap: 4px; }
.flow-steps { height: auto; --step-gap: 16px; --task-height: 27px; }
.flow-steps :deep(.el-step__main) { min-width: 0; }
.flow-steps :deep(.el-step:not(:last-child) .el-step__main) { padding-bottom: var(--step-gap); }
.flow-steps :deep(.el-step__title) { padding-bottom: 0; }
.flow-steps :deep(.el-step__description) { margin: 0; }
.flow-steps :deep(.el-step__icon) { font-size: var(--el-font-size-small); border-width: 1px; color: var(--el-text-color-regular); border-color: var(--el-border-color); }
.flow-steps :deep(.el-step__head:not(.is-wait) .el-step__icon) {
  background: var(--status-color);
  border-color: var(--status-color);
  color: var(--el-color-white);
}
.flow-steps :deep(.el-step__line) { background: transparent; border-left: 2px dashed var(--el-border-color); }
.flow-steps :deep(.is-success .el-step__line) { border-left: 2px solid var(--status-color); }
.flow-steps :deep(.el-step__line-inner) { display: none; }
.flow-steps .next :deep(.el-step__icon) { border-color: var(--el-color-primary); color: var(--el-color-primary); }
.node-row, .subtask { gap: 8px; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.node-row { position: relative; min-height: 24px; font-size: var(--el-font-size-base); }
.node-row .el-button { color: inherit; padding: 0; white-space: normal; }
.node-row .el-button::after { content: ""; position: absolute; inset: 0; }
.node-row .el-icon { margin-left: 6px; }
.folded { transform: rotate(-90deg); }
.next .node-row { color: var(--el-color-primary); }
.status { margin-left: auto; color: var(--status-color); font-size: var(--el-font-size-small); font-weight: 500; white-space: nowrap; }
.subtasks { margin-top: 6px; padding: 4px 12px; border-radius: 8px; background: var(--el-color-primary-light-9); }
.subtask { position: relative; min-height: var(--task-height); font-size: var(--el-font-size-small); }
.subtask .el-icon { color: var(--status-color); font-size: var(--el-font-size-base); }
.subtask:not(:last-child)::after {
  content: "";
  position: absolute;
  left: 7px;
  top: calc(50% + 8px);
  height: calc(100% - 16px);
  border-left: 1px solid var(--el-color-primary-light-7);
}
@container flow (width < 420px) {
  .segments { display: none; }
  .flow-actions { gap: 5px; }
}
@container flow (width < 355px) {
  .progress-label { display: none; }
}
@container flow (width < 270px) {
  .flow-actions .el-text { display: none; }
}
@container flow (height < 360px) {
  .flow-steps { --step-gap: 8px; --task-height: 23px; }
  .legend { margin-bottom: 9px; }
}
</style>
