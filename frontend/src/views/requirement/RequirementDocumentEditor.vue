<script setup lang="ts">
/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】查看设计进度，按章节编辑需求文档，下载当前设计节点已保存的完整文档。
 */
import { ref } from "vue";
import { ChatLineSquare, Download } from "@element-plus/icons-vue";
import type { RequirementDetail, RequirementNode, RequirementTemplate } from "@/types/requirement";

const props = defineProps<{
  template: RequirementTemplate;
  node: RequirementNode;
  pipeline?: RequirementDetail["pipeline"];
  editable: boolean;
  busy: boolean;
  generating: boolean;
}>();
const emit = defineEmits<{ download: [content: string]; advice: [] }>();
const sections = defineModel<Record<string, string>>({ required: true });
const activeChapter = ref(props.template.sections[0]?.key ?? "");

function edit(key: string, text: string) {
  sections.value = { ...sections.value, [key]: text };
}
</script>

<template>
  <section class="node-workspace list-detail-panel">
    <ElAlert
      v-if="pipeline?.status === 'running' || pipeline?.status === 'failed'"
      :title="pipeline.message" :type="pipeline.status === 'failed' ? 'warning' : 'info'" :closable="false" show-icon
    />
    <ElAlert
      v-if="!editable && !generating && node.status === 'idle'" class="node-notice" type="info" :closable="false"
      title="更新前置节点后，本节点将自动执行。"
    />
    <ElAlert
      v-if="generating" class="node-notice" type="info" :closable="false" show-icon
      title="Agent正在按本节点章节生成文档，并保存会话记忆…"
    />
    <ElAlert
      v-else-if="node.generation?.status === 'failed' && editable" class="node-notice" type="warning" :closable="false" show-icon
      :title="node.generation.message || '上次生成失败，原有文本已保留，请更新前置节点重试。'"
    />
    <div class="output-panel">
      <ElTabs v-model="activeChapter" class="chapter-tabs" aria-label="文档章节">
        <ElTabPane v-for="part in template.sections" :key="part.key" :name="part.key" :label="part.title">
          <ElSpace v-if="part.key === activeChapter" direction="vertical" alignment="stretch" fill class="chapter-content">
            <ElText type="info">{{ part.hint }}</ElText>
            <ElInput
              :model-value="sections[part.key]" type="textarea" :rows="18" :disabled="!editable || busy"
              :placeholder="part.hint" :aria-label="part.title" maxlength="100000" show-word-limit
              class="document-editor" @update:model-value="edit(part.key, $event)"
            />
          </ElSpace>
        </ElTabPane>
      </ElTabs>
      <ElSpace class="chapter-download">
        <ElButton :icon="ChatLineSquare" :disabled="!editable || busy || generating"
          @click="emit('advice')">人工建议</ElButton>
        <ElButton
          v-if="node.node_code !== 'requirement_proposal'" :icon="Download"
          :disabled="busy || node.status !== 'completed' || !node.current_version?.content"
          :title="`下载已保存的${template.output_name}（全部章节）`"
          @click="node.current_version && emit('download', node.current_version.content)"
        >
          下载文档
        </ElButton>
      </ElSpace>
    </div>
  </section>
</template>

<style scoped>
.node-workspace { container-type: inline-size; overflow: hidden; }
.node-notice { border-radius: 0; }
.output-panel {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  row-gap: 15px;
  padding: 14px 24px 24px;
}
/* ElTabs 没有标题栏操作插槽。标签和按钮共享首行，正文占满下一行。 */
.chapter-tabs { display: contents; }
.chapter-tabs :deep(.el-tabs__header) { grid-area: 1 / 1; min-width: 0; margin: 0; }
.chapter-tabs :deep(.el-tabs__nav-wrap) { margin-bottom: 0; }
.chapter-tabs :deep(.el-tabs__content) { grid-area: 2 / 1 / 3 / -1; }
.chapter-download { grid-area: 1 / 2; align-self: center; margin-left: 12px; }
.output-panel::after { content: ""; grid-area: 1 / 2; align-self: end; height: 2px; background: var(--el-border-color-light); }
.chapter-content { width: 100%; }
.document-editor :deep(textarea) {
  line-height: 1.9;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 13px;
  padding: 16px;
}
.workbench--compact .output-panel { padding: 16px; }
@container (max-width: 420px) {
  .output-panel { grid-template-columns: minmax(0, 1fr); row-gap: 10px; }
  .output-panel::after { display: none; }
  .chapter-download { grid-area: 2 / 1; justify-self: end; margin-left: 0; }
  .chapter-download .el-button { padding-inline: 8px; }
  .chapter-tabs :deep(.el-tabs__content) { grid-area: 3 / 1; }
}
</style>
