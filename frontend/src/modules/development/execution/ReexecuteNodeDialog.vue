<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】在会话中选择一个成功或失败的节点，确认后仅重跑该节点。
 */
import { ref } from 'vue';
import type { FlowNode, WorkspaceId } from '@/modules/development/api/developmentWorkspace';
import { date, NODE_STATUS_COLOR, nodeLabel } from './developmentDisplay';

defineProps<{ nodes: FlowNode[]; submitting: boolean }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ confirm: [id: WorkspaceId, confirmRelease: boolean] }>();
const selected = ref<WorkspaceId>();
</script>

<template>
  <ElDialog v-model="open" title="重新执行节点" width="min(530px, 94vw)" :close-on-click-modal="false"
    :close-on-press-escape="!submitting" :show-close="!submitting" @open="selected = undefined">
    <ElText>只重新执行选中的节点，保留下游节点的状态。</ElText>
    <ElScrollbar max-height="50vh">
      <ElRadioGroup v-model="selected" aria-label="已执行节点" :disabled="submitting">
        <ElRadio v-for="node in nodes" :key="node.nodeId" :value="node.nodeId" border>
          <span class="name">{{ node.nodeName }}</span>
          <ElText size="small" type="info">最近执行 {{ date(node.endTime || node.startTime) }}</ElText>
          <ElTag size="small" effect="dark" disable-transitions :color="NODE_STATUS_COLOR[node.status]">{{ nodeLabel[node.status] }}</ElTag>
        </ElRadio>
      </ElRadioGroup>
    </ElScrollbar>
    <ElAlert v-if="selected === 'release'" type="warning" :closable="false" show-icon
      title="此操作会向当前任务配置的目标环境重新发布代码，请确认发布目标和部署方式。" />
    <template #footer>
      <ElButton :disabled="submitting" @click="open = false">取消</ElButton>
      <ElButton type="primary" :loading="submitting" :disabled="selected == null"
        @click="selected != null && emit('confirm', selected, selected === 'release')">
        {{ selected === 'release' ? '确认重新发布' : '确认重新执行' }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.el-radio-group { display: grid; gap: 10px; padding: 14px 2px 2px; }
.el-radio { height: auto; padding: 10px 12px; margin: 0; white-space: normal; }
.el-radio :deep(.el-radio__label) { display: grid; flex: 1; grid-template-columns: minmax(0, 1fr) auto; gap: 6px; }
.el-radio.is-checked { background: var(--el-color-primary-light-9); }
.name { overflow-wrap: anywhere; font-weight: 600; }
.el-tag { grid-column: 2; grid-row: 1 / 3; align-self: center; border: none; }
</style>
