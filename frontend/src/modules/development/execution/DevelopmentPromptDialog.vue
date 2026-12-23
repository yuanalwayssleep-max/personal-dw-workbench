<script setup lang="ts">
/**
 * 【文件说明】编辑节点提示词。
 * 【上游调用】开发工作台执行面板
 * 【模块依赖】Vue、开发任务接口
 * 【应用场景】任务节点执行与配置。
 */
import { onUnmounted, reactive, ref, toRef } from 'vue';
import { ElMessage } from 'element-plus';
import { developmentApi, type DevelopmentTask, type DevelopmentStageCode, type DevelopmentAnalysisCode,
  type DevelopmentPromptNode, type DevelopmentPrompts } from '@/modules/development/api/development';
import { errorText } from './developmentDisplay';
const props = defineProps<{ task?: DevelopmentTask }>();
const emit = defineEmits<{ changed: [task: DevelopmentTask] }>();
const detail = toRef(props, 'task');
let disposed = false;
onUnmounted(() => { disposed = true; });
const promptsOpen = ref(false);
const promptNode = ref<DevelopmentPromptNode>('product');
const promptNames: Record<DevelopmentPromptNode, string> = {
  product: '产品设计', technical: '技术方案设计', acceptance: '验收标准设计',
  development: '代码开发', testing: '测试验证', release: '上线发布',
};
const promptNodes = (Object.keys(promptNames) as DevelopmentPromptNode[]).filter(code => code !== 'development');
const promptDraft = reactive<DevelopmentPrompts>({ product: '', technical: '', acceptance: '', development: '', testing: '', release: '' });
const promptDefaults = ref<DevelopmentPrompts>();
const promptContext = ref<{ id: string; revision: number }>();
const promptError = ref('');
const promptSaving = ref(false);
function open(stageCode: DevelopmentStageCode, analysisCode: DevelopmentAnalysisCode) {
  if (!detail.value || stageCode === 'development') return;
  promptNode.value = stageCode === 'analysis' ? analysisCode : stageCode;
  Object.assign(promptDraft, detail.value.prompt_templates);
  promptDefaults.value = { ...detail.value.default_prompts };
  promptContext.value = { id: detail.value.id, revision: detail.value.revision };
  promptError.value = '';
  promptsOpen.value = true;
}
function resetPrompt() {
  if (promptDefaults.value) promptDraft[promptNode.value] = promptDefaults.value[promptNode.value];
}
async function savePrompts() {
  if (!promptContext.value) return;
  if (promptNodes.some(code => !promptDraft[code].trim())) { promptError.value = '节点提示词不能为空'; return; }
  promptSaving.value = true;
  try {
    const task = await developmentApi.prompts(promptContext.value.id, {
      prompts: { ...promptDraft }, expected_revision: promptContext.value.revision,
    });
    if (disposed) return;
    emit('changed', task);
    promptsOpen.value = false;
    ElMessage.success('提示词配置已保存');
  } catch (error) { promptError.value = errorText(error); }
  finally { promptSaving.value = false; }
}
defineExpose({ open });
</script>

<template>
  <ElDialog v-model="promptsOpen" append-to-body title="节点提示词配置" width="min(880px, 94vw)" :close-on-click-modal="false"
    :show-close="!promptSaving" :close-on-press-escape="!promptSaving">
    <div class="stack">
      <ElAlert type="info" :closable="false" title="配置仅作用于当前开发任务。需求、上一阶段文档及本轮补充会自动注入；输出格式与执行权限由系统统一控制。" />
      <ElTabs v-model="promptNode">
        <ElTabPane v-for="code in promptNodes" :key="code" :name="code" :label="promptNames[code]" />
      </ElTabs>
      <ElRow class="toolbar" justify="space-between" align="middle">
        <ElTag :type="promptDraft[promptNode] === promptDefaults?.[promptNode] ? 'info' : 'primary'">
          {{ promptDraft[promptNode] === promptDefaults?.[promptNode] ? '默认提示词' : '自定义提示词' }}
        </ElTag>
        <ElButton :disabled="promptSaving" @click="resetPrompt">恢复本节点默认</ElButton>
      </ElRow>
      <ElInput v-model="promptDraft[promptNode]" :aria-label="promptNames[promptNode] + '提示词'" type="textarea"
        :rows="12" maxlength="20000" show-word-limit :disabled="promptSaving" placeholder="填写节点角色、工作要求、文档内容要求和质量标准" />
      <ElText type="warning">保存修改会将变更节点及后续节点置为待执行；历史产物与实际提示词快照仍保留。</ElText>
      <ElAlert v-if="promptError" :title="promptError" type="error" :closable="false" />
    </div>
    <template #footer><ElButton :disabled="promptSaving" @click="promptsOpen = false">取消</ElButton><ElButton type="primary" :loading="promptSaving" @click="savePrompts">保存提示词</ElButton></template>
  </ElDialog>
</template>
