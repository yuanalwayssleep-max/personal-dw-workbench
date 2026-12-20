<script setup lang="ts">
/**
 * 【页面名称】问题卡片、回溯时间线
 * 【页面路径】问题溯源->问题卡片、问题溯源->回溯时间线
 * 【页面业务场景描述】新建问题卡片时，记录问题现象、影响范围和处理优先级。
 */

import { ElMessage } from "element-plus";
import { ref } from "vue";
import { incidents } from "@/api/incidents";
import type { Incident } from "@/types/api";

const props = defineProps<{
  defaultEnvironmentId: number | null;
}>();

// 创建后由父页面刷新清单，时间线页还会选中新建的问题。
const emit = defineEmits<{ created: [incident: Incident] }>();
function initialForm() {
  return {
    title: "",
    incident_type: "data_anomaly",
    severity: "medium",
    symptom_desc: "",
    impact_scope: "",
  };
}
const incidentForm = ref(initialForm());
const incidentMessage = ref<string | null>(null);
const submittingIncident = ref(false);

async function handleCreateIncident() {
  // 新问题归属当前范围内的第一个可用环境，缺少环境时无法提交。
  if (!props.defaultEnvironmentId) {
    incidentMessage.value = "当前没有可用环境，无法创建问题卡片。";
    return;
  }
  if (!incidentForm.value.title.trim()) {
    incidentMessage.value = "请填写问题标题。";
    return;
  }

  submittingIncident.value = true;
  incidentMessage.value = null;
  try {
    const created = await incidents.create({
      environment_id: props.defaultEnvironmentId,
      title: incidentForm.value.title,
      incident_type: incidentForm.value.incident_type,
      severity: incidentForm.value.severity,
      status: "open",
      symptom_desc: incidentForm.value.symptom_desc || null,
      impact_scope: incidentForm.value.impact_scope || null,
    });
    incidentForm.value = initialForm();
    ElMessage.success("问题卡片已创建。");
    emit("created", created);
  } catch (error) {
    incidentMessage.value = error instanceof Error ? error.message : "问题卡片创建失败。";
  } finally {
    submittingIncident.value = false;
  }
}
</script>
<template>
  <ElForm label-position="top" class="form-grid" :disabled="submittingIncident" @submit.prevent="handleCreateIncident">
    <ElFormItem label="问题标题" class="full-width">
      <ElInput v-model="incidentForm.title" placeholder="例如：订单汇总表数据异常" />
    </ElFormItem>
    <ElFormItem label="问题类型">
      <ElSelect v-model="incidentForm.incident_type">
        <ElOption label="数据异常" value="data_anomaly" />
        <ElOption label="任务失败" value="task_failure" />
        <ElOption label="指标问题" value="metric_issue" />
        <ElOption label="模型问题" value="model_issue" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="优先级">
      <ElSelect v-model="incidentForm.severity">
        <ElOption label="中" value="medium" />
        <ElOption label="高" value="high" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="问题现象" class="full-width">
      <ElInput v-model="incidentForm.symptom_desc" placeholder="记录你观察到的问题现象" type="textarea" :rows="3" />
    </ElFormItem>
    <ElFormItem label="影响范围" class="full-width">
      <ElInput
        v-model="incidentForm.impact_scope"
        placeholder="说明影响了哪些表、任务或看板"
        type="textarea"
        :rows="3"
      />
    </ElFormItem>
    <div class="full-width stack">
      <ElAlert v-if="incidentMessage" type="error" :title="incidentMessage" :closable="false" show-icon />
      <div><ElButton type="primary" native-type="submit" :loading="submittingIncident">新建问题卡片</ElButton></div>
    </div>
  </ElForm>
</template>
