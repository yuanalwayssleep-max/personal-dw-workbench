<script setup lang="ts">
/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】展示四个阶段的进度、切换节点、触发更新，并下载已完成的需求文档合集。
 */
import { computed } from "vue";
import { ArrowRight, Check, Download, FolderChecked, Loading } from "@element-plus/icons-vue";
import SectionCard from "@/components/SectionCard.vue";
import type { NodeCode, RequirementDetail, RequirementTemplate } from "@/types/requirement";
import { exportAll } from "./requirementDocument";
import { isEditableStatus } from "./useRequirementWorkflow";

const props = defineProps<{
  detail: RequirementDetail;
  templates: RequirementTemplate[];
  code: NodeCode;
  busy: string;
  generating: boolean;
}>();
const emit = defineEmits<{ select: [code: NodeCode]; action: [code: NodeCode]; archive: [] }>();

const stages = computed(() => {
  const { detail, templates, busy, generating } = props;
  const pipeline = detail.pipeline;
  const disabled = !!busy || generating || detail.status === "archived";
  const nodes = templates.map(item => detail.nodes.find(node => node.node_code === item.code));

  return templates.map(({ code, name }, index) => {
    const node = nodes[index];
    const active = code === props.code;
    const done = node?.status === "completed";
    const ready = nodes.slice(0, index).every(previous => previous?.status === "completed");
    const running = (active && busy === "update") || node?.generation?.status === "running"
      || (pipeline?.status === "running" && pipeline.current_node === code && !done);
    return {
      code, name, active, done, running,
      disabled: disabled || !ready || !isEditableStatus(node?.status),
      loading: active && ["update"].includes(busy),
      actionLabel: "更新",
    };
  });
});
</script>

<template>
  <SectionCard class="workflow-heading" :title="`${detail.title}-${detail.number}`">
    <template #actions>
      <ElSpace>
      <ElButton :icon="FolderChecked" :loading="busy === 'archive'"
        :disabled="!!busy || generating || ['completed', 'archived'].includes(detail.status)" @click="emit('archive')">
        归档
      </ElButton>
      <ElButton :icon="Download" title="下载全部阶段的需求文档合集"
        :disabled="!!busy || generating || !detail.nodes.every(node => node.status === 'completed')" @click="exportAll(detail, templates)">
        下载文档
      </ElButton>
      </ElSpace>
    </template>
    <nav class="stage-navigation" aria-label="需求文档流程">
      <div
        v-for="(stage, index) in stages" :key="stage.code" class="stage-card"
        :class="{ active: stage.active, done: stage.done }" @click="!busy && emit('select', stage.code)"
      >
        <ElButton text class="stage-selector" :disabled="!!busy" :aria-current="stage.active ? 'step' : undefined">
          <span class="stage-number">
            <ElIcon v-if="stage.done"><Check /></ElIcon>
            <template v-else>{{ index + 1 }}</template>
          </span>
          <strong>{{ stage.name }}</strong>
        </ElButton>
        <ElIcon v-if="stage.running" class="is-loading" color="var(--el-color-primary)" role="status" aria-label="节点正在执行">
          <Loading />
        </ElIcon>
        <ElButton size="small" :disabled="stage.disabled" :loading="stage.loading" @click.stop="emit('action', stage.code)">
          {{ stage.actionLabel }}
        </ElButton>
        <ElIcon v-if="index < stages.length - 1" class="stage-arrow"><ArrowRight /></ElIcon>
      </div>
    </nav>
  </SectionCard>
</template>

<style scoped>
.workflow-heading :deep(.el-card__header), .workflow-heading :deep(.el-card__body) { padding: 12px; }
.stage-navigation { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.stage-card {
  display: flex;
  align-items: center;
  gap: 8px;
  position: relative;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  text-align: left;
  min-width: 0;
  transition: background-color var(--el-transition-duration), border-color var(--el-transition-duration), box-shadow var(--el-transition-duration);
}
.stage-card:hover { border-color: var(--el-color-primary-light-5); }
.stage-card.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  box-shadow: 0 0 0 1px var(--el-color-primary-light-7);
}
.stage-card.active strong { color: var(--el-color-primary); }
.stage-number, .stage-selector strong { transition: background-color var(--el-transition-duration), color var(--el-transition-duration); }
.stage-selector {
  --el-fill-color-light: transparent;
  --el-fill-color: transparent;
  flex: 1;
  min-width: 0;
  height: auto;
  padding: 0;
  justify-content: flex-start;
  white-space: normal;
}
.stage-selector :deep(> span) { display: flex; align-items: center; gap: 8px; min-width: 0; }
.stage-selector strong { min-width: 0; font-size: 14px; }
.stage-number {
  flex: none;
  display: grid;
  place-items: center;
  box-sizing: border-box;
  width: 30px;
  height: 30px;
  border: 1px solid var(--el-color-primary);
  border-radius: 50%;
  background: var(--el-color-white);
  color: var(--el-color-primary);
  font-size: 13px;
}
.stage-card.done .stage-number {
  background: var(--el-color-primary-light-8);
  border-color: var(--el-color-primary-light-7);
  color: var(--el-color-primary-dark-2);
}
.stage-arrow { position: absolute; right: -14px; z-index: 1; color: var(--el-text-color-placeholder); background: var(--el-bg-color-page); }

@media (max-width: 1400px) {
  .stage-navigation { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stage-card:nth-child(even) .stage-arrow { display: none; }
}
.workbench--compact .stage-navigation { gap: 6px; }
.workbench--compact .stage-card { padding: 8px; align-items: flex-start; flex-direction: column; gap: 4px; }
.workbench--compact .stage-selector strong { font-size: 12px; }
.workbench--compact .stage-number { width: 22px; height: 22px; }
.workbench--compact .stage-arrow { right: -10px; top: 50%; }
</style>
