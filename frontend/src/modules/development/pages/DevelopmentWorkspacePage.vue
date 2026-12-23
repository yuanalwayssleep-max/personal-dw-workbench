<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】并列查看任务会话和开发流程，从流程面板打开执行管理，将重跑记录同步到会话。
 */
import { defineAsyncComponent, ref } from 'vue';
import type { DevelopmentTask } from '@/modules/development/api/development';
import DevelopmentChatPanel from '@/modules/development/conversation/DevelopmentChatPanel.vue';
import DevelopmentFlowTree from '@/modules/development/execution/DevelopmentFlowTree.vue';
import ReexecuteNodeDialog from '@/modules/development/execution/ReexecuteNodeDialog.vue';
import { useDevelopmentFlow } from '@/modules/development/execution/useDevelopmentFlow';

const DevelopmentExecutionPanel = defineAsyncComponent(() => import('@/modules/development/execution/DevelopmentExecutionPanel.vue'));

const props = defineProps<{ taskId: string; name: string }>();
const emit = defineEmits<{ refresh: [] }>();
const chat = ref<InstanceType<typeof DevelopmentChatPanel>>();
const manage = ref(false);
const { nodes, loading, error, eligible, reexecuting, picker, submitting, openPicker, reexecute, load } =
  useDevelopmentFlow(props.taskId, message => {
    chat.value?.append(message);
    emit('refresh');
  }, () => emit('refresh'));

function changed(task: DevelopmentTask) {
  if (task.id !== props.taskId) return;
  void load(true, false);
  emit('refresh');
}
</script>

<template>
  <main class="task-workspace" aria-label="任务工作区">
    <div class="workspace-panels">
      <DevelopmentChatPanel ref="chat" :task-id="taskId" :name="name" :has-candidates="!!eligible.length"
        :reexecuting="reexecuting" :submitting="submitting" @rerun="openPicker" />
      <DevelopmentFlowTree :nodes="nodes" :loading="loading" :error="error" @manage="manage = true" @reload="load()" />
    </div>
    <ReexecuteNodeDialog v-model="picker" :nodes="eligible" :submitting="submitting" @confirm="reexecute" />
    <ElDrawer v-model="manage" size="min(960px, 96vw)" title="执行管理" destroy-on-close append-to-body>
      <DevelopmentExecutionPanel v-if="manage" :key="taskId" :task-id="taskId" :reexecute="(code, instruction) => reexecute(code, false, instruction)"
        @changed="changed" />
    </ElDrawer>
  </main>
</template>

<style scoped>
.task-workspace { container: task / inline-size; min-width: 0; min-height: 0; overflow: auto; }
.workspace-panels {
  display: grid;
  height: 100%;
  gap: 14px;
  grid-template-columns: minmax(0, 1fr) clamp(308px, 40%, 460px);
  grid-template-rows: minmax(0, 1fr);
}
.workspace-panels > .el-card { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.workspace-panels :deep(.el-card__header) { padding: 12px 16px; }
.workspace-panels :deep(.el-card__header .toolbar) { min-height: 32px; }
.workspace-panels :deep(.el-card__body) { flex: 1; min-height: 0; padding: 12px 16px 16px; align-content: stretch; }
.workspace-panels :deep(.el-scrollbar) { min-height: 0; }
.workspace-panels :deep(.el-empty) { padding: 16px 0; }
@container task (width < 660px) {
  .workspace-panels { grid-template-columns: minmax(0, 1fr); grid-template-rows: max(400px, 78%) 370px; }
  .workspace-panels :deep(.el-card__body), .workspace-panels :deep(.el-card__header) { padding: 10px; }
}
</style>
