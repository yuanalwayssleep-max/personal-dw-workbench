<script setup lang="ts">
/**
 * 【页面名称】回溯时间线
 * 【页面路径】问题溯源->回溯时间线
 * 【页面业务场景描述】排查问题时，按时间线核对已有证据，补录排查动作和中间结论。
 */

import { ElMessage } from "element-plus";
import { computed, ref, watch } from "vue";
import IncidentForm from "./components/IncidentForm.vue";
import { incidents } from "@/api/incidents";
import SectionCard from "@/components/SectionCard.vue";
import { useWorkspaceStore } from "@/stores/workspace";
import type { Incident, IncidentLink, TraceStep } from "@/types/api";

const workspace = useWorkspaceStore();

const selectedIncidentId = ref<number | null>(workspace.scopedIncidents[0]?.id ?? null);
const traceSteps = ref<TraceStep[]>([]);
const links = ref<IncidentLink[]>([]);
const traceForm = ref({
  action_type: "check_sql",
  action_desc: "",
  evidence_ref: "",
  intermediate_conclusion: "",
});

const traceMessage = ref<string | null>(null);

const submittingTrace = ref(false);

// 切换公司或项目后，原问题可能已不可见，此时展示新范围内的第一条问题。
const selectedIncident = computed(() => {
  return (
    workspace.scopedIncidents.find((item) => item.id === selectedIncidentId.value) ??
    workspace.scopedIncidents[0] ??
    null
  );
});

async function loadIncidentContext(incidentId: number) {
  const [traceData, linkData] = await Promise.all([incidents.steps(incidentId), incidents.links(incidentId)]);
  traceSteps.value = traceData;
  links.value = linkData;
}

watch(
  () => selectedIncident.value?.id,
  (incidentId) => {
    if (incidentId) {
      void loadIncidentContext(incidentId);
    }
  },
  { immediate: true },
);

function selectCreatedIncident(incident: Incident) {
  // 先记下新问题的 ID，清单刷新后再由选中项变化触发时间线加载。
  selectedIncidentId.value = incident.id;
  workspace.loadAll();
}

async function handleCreateTraceStep() {
  if (!selectedIncident.value?.id) {
    traceMessage.value = "请先选择问题卡片。";
    return;
  }
  if (!traceForm.value.action_desc.trim()) {
    traceMessage.value = "请填写本次排查动作。";
    return;
  }

  submittingTrace.value = true;
  traceMessage.value = null;
  try {
    await incidents.addStep(selectedIncident.value.id, {
      action_type: traceForm.value.action_type,
      action_desc: traceForm.value.action_desc,
      evidence_ref: traceForm.value.evidence_ref || null,
      intermediate_conclusion: traceForm.value.intermediate_conclusion || null,
    });
    traceForm.value = {
      action_type: "check_sql",
      action_desc: "",
      evidence_ref: "",
      intermediate_conclusion: "",
    };
    ElMessage.success("回溯步骤已新增。");
    await loadIncidentContext(selectedIncident.value.id);
  } catch (error) {
    traceMessage.value = error instanceof Error ? error.message : "回溯步骤创建失败。";
  } finally {
    submittingTrace.value = false;
  }
}
</script>

<template>
  <ElSkeleton v-if="workspace.loading && !workspace.scopedIncidents.length" animated />
  <div v-else class="stack">
    <ElEmpty v-if="!selectedIncident" description="当前还没有问题卡片。" />
    <template v-else>
      <SectionCard :title="selectedIncident.title">
        <template #actions>
          <ElSelect
            aria-label="分析事项"
            filterable
            placeholder="选择问题"
            :model-value="selectedIncident.id"
            @update:model-value="selectedIncidentId = $event"
            class="incident-select"
          >
            <ElOption
              v-for="item in workspace.scopedIncidents"
              :key="item.id"
              :value="item.id"
              :label="item.title + ' · ' + item.status + ' · ' + (item.severity === 'high' ? '高' : '中')"
            />
          </ElSelect>
        </template>
        <ElSpace wrap>
          <ElTag>{{ selectedIncident.status }}</ElTag>
          <ElTag type="info">{{ selectedIncident.incident_type }}</ElTag>
          <ElTag :type="selectedIncident.severity === 'high' ? 'danger' : 'warning'">
            优先级 {{ selectedIncident.severity === "high" ? "高" : "中" }}
          </ElTag>
          <ElText>环境 {{ selectedIncident.environment_id }}</ElText>
        </ElSpace>
        <ElDescriptions :column="1" border>
          <ElDescriptionsItem label="问题现象">{{ selectedIncident.symptom_desc || "-" }}</ElDescriptionsItem>
          <ElDescriptionsItem label="影响范围">{{ selectedIncident.impact_scope || "-" }}</ElDescriptionsItem>
          <ElDescriptionsItem label="根因判断">{{ selectedIncident.root_cause || "-" }}</ElDescriptionsItem>
          <ElDescriptionsItem label="修复动作">{{ selectedIncident.fix_action || "-" }}</ElDescriptionsItem>
          <ElDescriptionsItem label="复盘结论">{{ selectedIncident.review_note || "-" }}</ElDescriptionsItem>
        </ElDescriptions>
      </SectionCard>
      <ElRow :gutter="16" class="panels">
        <ElCol :lg="14">
          <SectionCard title="分析时间线">
            <ElEmpty v-if="!traceSteps.length" description="暂无回溯步骤" />
            <ElTimeline v-else>
              <ElTimelineItem v-for="step in traceSteps" :key="step.id" type="primary">
                <strong>步骤 {{ step.step_no }} · {{ step.action_type }}</strong>
                <p class="multiline">{{ step.action_desc }}</p>
                <ElText type="info">证据：{{ step.evidence_ref ?? "暂无" }}</ElText>
                <p class="multiline">{{ step.intermediate_conclusion ?? "暂未形成结论。" }}</p>
              </ElTimelineItem>
            </ElTimeline>
          </SectionCard>
        </ElCol>
        <ElCol :lg="10">
          <SectionCard title="分析补录">
            <ElForm label-position="top" :disabled="submittingTrace" @submit.prevent="handleCreateTraceStep">
              <ElFormItem label="动作类型">
                <ElSelect v-model="traceForm.action_type">
                  <ElOption label="查 SQL" value="check_sql" />
                  <ElOption label="查表" value="check_table" />
                  <ElOption label="查任务" value="check_task" />
                  <ElOption label="查日志" value="check_log" />
                  <ElOption label="对比结果" value="compare_result" />
                </ElSelect>
              </ElFormItem>
              <ElFormItem label="排查动作">
                <ElInput v-model="traceForm.action_desc" placeholder="描述你这一步做了什么" type="textarea" :rows="3" />
              </ElFormItem>
              <ElFormItem label="证据引用">
                <ElInput v-model="traceForm.evidence_ref" placeholder="例如日志链接、SQL 标识或页面地址" />
              </ElFormItem>
              <ElFormItem label="中间结论">
                <ElInput
                  v-model="traceForm.intermediate_conclusion"
                  placeholder="这一轮排查得出了什么"
                  type="textarea"
                  :rows="3"
                />
              </ElFormItem>
              <ElButton native-type="submit" :loading="submittingTrace" type="primary">新增回溯步骤</ElButton>
            </ElForm>
            <ElAlert v-if="traceMessage" type="error" :title="traceMessage" :closable="false" show-icon />
          </SectionCard>
        </ElCol>
      </ElRow>
      <SectionCard title="分析证据">
        <ElTable :data="links">
          <ElTableColumn prop="target_type" label="类型" min-width="115" show-overflow-tooltip />
          <ElTableColumn prop="link_role" label="关联角色" min-width="115" show-overflow-tooltip />
          <ElTableColumn prop="target_id" label="目标ID" min-width="115" show-overflow-tooltip />
          <ElTableColumn prop="target_ref" label="引用" min-width="200" show-overflow-tooltip />
        </ElTable>
      </SectionCard>
    </template>
    <SectionCard title="分析录入">
      <IncidentForm :default-environment-id="workspace.defaultEnvironmentId" @created="selectCreatedIncident" />
    </SectionCard>
  </div>
</template>

<style scoped>
.incident-select {
  width: min(100%, 320px);
}
</style>
