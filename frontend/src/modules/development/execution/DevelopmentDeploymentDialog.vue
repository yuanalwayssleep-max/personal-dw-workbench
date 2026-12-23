<script setup lang="ts">
/**
 * 【文件说明】编辑发布目标和部署方式。
 * 【上游调用】开发工作台执行面板
 * 【模块依赖】Vue、开发任务接口
 * 【应用场景】任务节点执行与配置。
 */
import { onUnmounted, reactive, ref, toRef } from 'vue';
import { developmentApi, type DevelopmentTask } from '@/modules/development/api/development';
import { errorText } from './developmentDisplay';
const props = defineProps<{ task?: DevelopmentTask }>();
const emit = defineEmits<{ changed: [task: DevelopmentTask] }>();
const detail = toRef(props, 'task');
let disposed = false;
onUnmounted(() => { disposed = true; });
const deploymentOpen = ref(false);
const deployment = reactive({ deployment_target: '', deployment_instructions: '' });
const saving = ref(false);
const formError = ref('');
function open() {
  if (!detail.value) return;
  deployment.deployment_target = detail.value.deployment_target;
  deployment.deployment_instructions = detail.value.deployment_instructions;
  formError.value = ''; deploymentOpen.value = true;
}
async function saveDeployment() {
  if (!detail.value) return;
  if (!deployment.deployment_target.trim() || !deployment.deployment_instructions.trim()) {
    formError.value = '请填写目标环境和部署方式'; return;
  }
  saving.value = true;
  try {
    const task = await developmentApi.deployment(detail.value.id, { ...deployment, expected_revision: detail.value.revision });
    if (!disposed) emit('changed', task);
    deploymentOpen.value = false;
  } catch (error) { formError.value = errorText(error); }
  finally { saving.value = false; }
}
defineExpose({ open });
</script>

<template>
  <ElDialog v-model="deploymentOpen" append-to-body title="配置上线发布" width="min(640px, 94vw)" :close-on-click-modal="false" :show-close="!saving">
    <ElForm label-position="top" :disabled="saving">
      <ElFormItem label="目标环境" required><ElInput v-model="deployment.deployment_target" maxlength="512" /></ElFormItem>
      <ElFormItem label="部署方式与健康检查" required><ElInput v-model="deployment.deployment_instructions" type="textarea" :rows="6" maxlength="10000" /></ElFormItem>
      <ElAlert v-if="formError" :title="formError" type="error" :closable="false" />
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="deploymentOpen = false">取消</ElButton><ElButton type="primary" :loading="saving" @click="saveDeployment">保存配置</ElButton></template>
  </ElDialog>
</template>
