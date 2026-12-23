<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】管理设计、代码开发、测试和发布，跟踪本轮设计日志，支持直接重跑节点并刷新文档。
 */
import { useAuthStore } from "@/app/stores/auth";
import { defineAsyncComponent, ref } from 'vue';
import type { ScrollbarInstance } from 'element-plus';
import { useCompactScreen } from '@/shared/composables/useCompactScreen';
import { Refresh, RefreshRight } from '@element-plus/icons-vue';
import SectionCard from '@/shared/components/SectionCard.vue';
import DevelopmentExecutionLog from './DevelopmentExecutionLog.vue';
import DevelopmentPromptSnapshot from './DevelopmentPromptSnapshot.vue';
import DevelopmentSubStages from './DevelopmentSubStages.vue';
import { RequirementDocumentPreview } from "@/shared/components/asyncEditors";
import type { DevelopmentTask, DevelopmentStageCode, DevelopmentAnalysisCode, DevelopmentPromptNode } from '@/modules/development/api/development';
import { statusText, tag, date } from './developmentDisplay';
import { useTaskExecution } from './useTaskExecution';
import DevelopmentPromptDialog from './DevelopmentPromptDialog.vue';
import DevelopmentDeploymentDialog from './DevelopmentDeploymentDialog.vue';
const DevelopmentTaskDialog = defineAsyncComponent(() => import('@/modules/development/tasks/DevelopmentTaskDialog.vue'));

const auth = useAuthStore();
const props = defineProps<{
  taskId: string;
  reexecute: (code: DevelopmentAnalysisCode, instruction: string) => Promise<boolean | void>;
}>();
const emit = defineEmits<{ changed: [task: DevelopmentTask] }>();
const prompts = ref<InstanceType<typeof DevelopmentPromptDialog>>();
const deployment = ref<InstanceType<typeof DevelopmentDeploymentDialog>>();
const configure = () => deployment.value?.open();
const compact = useCompactScreen();
const content = ref<ScrollbarInstance>();
const stageArea = ref<HTMLElement>();
const editingServer = ref(false);
const developmentFlows = ref<InstanceType<typeof DevelopmentSubStages>>();
const refreshFlows = () => { void developmentFlows.value?.refresh(); };
const { detailError, detail, acceptTask,
  stageCode, analysisCode, acting, detailLoading, instruction, runNumber,
  eventNames, analysisSteps, completedCount,
  selectedStage, attempt, analysisInstruction, analysisLog, currentNodeText,
  running, activeStageIndex, replayable, canRun, stepStatus, loadDetail,
  chooseStage, chooseAnalysis: selectAnalysis, rerunAnalysis, execute,
  cancel } = useTaskExecution(props, emit, configure, refreshFlows);
function serverSaved(task: DevelopmentTask) {
  editingServer.value = false;
  acceptTask(task);
  refreshFlows();
}
function refreshTask() {
  void loadDetail();
  refreshFlows();
}
function chooseAnalysis(code: DevelopmentAnalysisCode) {
  if (code === analysisCode.value) return;
  selectAnalysis(code);
  // 阅读长文档时左侧流程保持可见，切换后让新节点的开头回到视区。
  const wrap = content.value?.wrapRef;
  if (wrap && stageArea.value) {
    const offset = stageArea.value.getBoundingClientRect().top - wrap.getBoundingClientRect().top;
    if (offset < 0) content.value?.setScrollTop(wrap.scrollTop + offset);
  }
}
const configurePrompts = () => prompts.value?.open(stageCode.value, analysisCode.value);
</script>

<template>
  <ElScrollbar ref="content" class="development-content">
    <div class="stack">
      <ElAlert v-if="detailError" :title="detailError" type="error" :closable="false" show-icon>
        <ElButton link @click="loadDetail()">刷新任务</ElButton>
      </ElAlert>
      <template v-if="detail">
        <ElAlert v-if="detail.analysis_upgrade_notice" :title="detail.analysis_upgrade_notice" type="info" :closable="false" />
        <SectionCard :title="detail.name" :subtitle="`${detail.repo_url} · ${detail.branch}`">
          <template #actions>
            <ElSpace wrap>
              <ElTag :type="tag(detail.status)">{{ statusText[detail.status] }}</ElTag>
              <ElButton :icon="Refresh" :loading="detailLoading" @click="refreshTask">刷新</ElButton>
              <ElButton v-if="stageCode !== 'development'" :disabled="running || acting || detailLoading" @click="configurePrompts">节点提示词</ElButton>
              <ElButton v-if="running" type="danger" :disabled="acting" @click="cancel">停止执行</ElButton>
            </ElSpace>
          </template>
          <ElDescriptions :column="compact ? 1 : 2" size="small">
            <ElDescriptionsItem label="所属项目">{{ detail.project_name || '未关联项目' }}</ElDescriptionsItem>
            <ElDescriptionsItem label="当前节点">{{ currentNodeText }}</ElDescriptionsItem>
            <ElDescriptionsItem label="开发服务器" :span="2">
              <ElSpace wrap>
                <ElText v-if="detail.dev_server_id == null" type="info">未指定</ElText>
                <ElText v-else-if="detail.dev_server_exists === false" type="warning">服务器已删除（ID {{ detail.dev_server_id }}）</ElText>
                <ElText v-else class="multiline">{{ detail.dev_server_name || `ID ${detail.dev_server_id}` }}</ElText>
                <ElButton link type="primary" :disabled="running || acting || detailLoading"
                  @click="editingServer = true">修改开发服务器</ElButton>
              </ElSpace>
            </ElDescriptionsItem>
            <ElDescriptionsItem label="创建时间">{{ date(detail.created_at) }}</ElDescriptionsItem>
            <ElDescriptionsItem label="更新于">{{ date(detail.updated_at) }}</ElDescriptionsItem>
          </ElDescriptions>
          <ElSteps :direction="compact ? 'vertical' : 'horizontal'" :active="activeStageIndex" finish-status="success">
            <ElStep v-for="stage in detail.stages" :key="stage.code" :title="stage.name"
              :description="statusText[stage.status]" :status="stepStatus(stage.status)" />
          </ElSteps>
          <ElRadioGroup :model-value="stageCode" :size="compact ? 'small' : 'default'" @update:model-value="chooseStage($event as DevelopmentStageCode)">
            <ElRadioButton v-for="stage in detail.stages" :key="stage.code" :value="stage.code">{{ stage.name }}</ElRadioButton>
          </ElRadioGroup>
        </SectionCard>
        <DevelopmentSubStages v-if="stageCode === 'development'" ref="developmentFlows" :key="detail.id" :task="detail"
          :disabled="running || acting || detailLoading" @changed="loadDetail(true)" @next="chooseStage('testing')" />
        <div v-else ref="stageArea" class="stack stage-area" :class="{ 'with-analysis': stageCode === 'analysis' }">
          <SectionCard v-if="stageCode === 'analysis'" class="analysis-flow" title="设计流程">
            <template #actions>
              <ElText class="analysis-count" type="info" size="small">已完成 {{ completedCount }}/{{ analysisSteps.length }}</ElText>
            </template>
            <nav aria-label="需求分析子任务">
              <ElSteps direction="vertical" space="auto" :active="completedCount" finish-status="success">
                <ElStep v-for="step in analysisSteps" :key="step.code" :status="stepStatus(step.status)"
                  class="analysis-step" :class="{ selected: step.code === analysisCode }" @click="chooseAnalysis(step.code)">
                  <template #title>
                    <ElButton class="step-selector" :text="step.code !== analysisCode"
                      :type="step.code === analysisCode ? 'primary' : 'default'"
                      :aria-current="step.code === analysisCode ? 'step' : undefined">
                      <strong>{{ step.name }}</strong>
                      <ElText size="small" :type="tag(step.status)">{{ statusText[step.status] }}</ElText>
                    </ElButton>
                  </template>
                </ElStep>
              </ElSteps>
            </nav>
          </SectionCard>
          <SectionCard v-if="stageCode === 'analysis' && selectedStage" :key="selectedStage.code" :title="selectedStage.name"
            class="analysis-detail" :class="{ 'analysis-running': selectedStage.status === 'running' }">
            <template #actions>
              <ElSpace wrap>
                <ElTag :type="tag(selectedStage.status)">{{ statusText[selectedStage.status] }}</ElTag>
                <ElButton v-if="selectedStage.status === 'pending'" type="primary" :loading="acting"
                  :disabled="!canRun" @click="execute">开始执行</ElButton>
                <ElButton v-else-if="replayable" type="primary" :icon="RefreshRight" :loading="acting"
                  :disabled="running || acting || detailLoading" @click="rerunAnalysis">重新执行节点</ElButton>
              </ElSpace>
            </template>
            <ElForm label-position="top" @submit.prevent>
              <ElFormItem label="本轮补充说明">
                <ElInput v-if="selectedStage.status === 'running'" :model-value="attempt?.instruction" type="textarea" readonly
                  :autosize="{ minRows: 2, maxRows: 6 }" placeholder="本轮未填写补充说明" />
                <ElInput v-else v-model="analysisInstruction" type="textarea" :autosize="{ minRows: replayable ? 2 : 4, maxRows: 8 }"
                  maxlength="20000" show-word-limit :disabled="running || acting" placeholder="本轮补充说明（可选）" />
              </ElFormItem>
            </ElForm>
            <DevelopmentExecutionLog v-if="selectedStage.status === 'running'" :key="attempt?.number"
              :log="analysisLog" :truncated="attempt?.events_truncated" empty-text="正在生成本轮文档…" />
            <RequirementDocumentPreview v-else-if="attempt?.document_markdown?.trim()" :content="attempt.document_markdown" />
            <ElText v-else type="info">暂无本轮输出文档</ElText>
          </SectionCard>
          <SectionCard v-else-if="selectedStage" :title="selectedStage.name">
            <template #actions><ElTag :type="tag(selectedStage.status)">{{ statusText[selectedStage.status] }}</ElTag></template>
            <ElCollapse>
              <ElCollapseItem title="原始需求与发布配置" name="requirement">
                <pre class="development-text">{{ detail.requirement }}</pre>
                <ElDescriptions :column="1" size="small">
                  <ElDescriptionsItem label="发布目标">{{ detail.deployment_target || '尚未配置' }}</ElDescriptionsItem>
                  <ElDescriptionsItem label="部署方式"><pre class="development-text">{{ detail.deployment_instructions || '尚未配置' }}</pre></ElDescriptionsItem>
                  <ElDescriptionsItem label="Codex 会话">{{ detail.session_id || '节点执行后生成' }}</ElDescriptionsItem>
                </ElDescriptions>
              </ElCollapseItem>
            </ElCollapse>
            <ElAlert v-if="stageCode === 'release'" type="warning" :closable="false"
              title="上线发布仅在测试完成后单独确认执行；缺少环境或验证条件时不会标记完成。">
              <ElButton v-if="auth.can('workbench.deploy')" link type="primary" :disabled="running || acting" @click="configure">配置发布目标</ElButton>
            </ElAlert>
            <ElRow v-if="detail.prompt_templates && detail.default_prompts" class="toolbar" justify="space-between" align="middle">
              <ElText type="info">{{ detail.prompt_templates[selectedStage.code as DevelopmentPromptNode] === detail.default_prompts[selectedStage.code as DevelopmentPromptNode] ? '使用默认提示词' : '使用自定义提示词' }}</ElText>
              <ElButton link type="primary" :disabled="running || acting || detailLoading" @click="configurePrompts">编辑本节点提示词</ElButton>
            </ElRow>
            <ElText v-if="replayable" type="info">如需重新执行，请在任务会话中选择“重新执行节点”。</ElText>
            <template v-else>
              <ElInput v-model="instruction" type="textarea" :rows="3" maxlength="20000" show-word-limit
                :disabled="running || acting" :aria-label="'补充' + selectedStage.name" placeholder="本轮补充说明（可选）" />
              <ElRow class="toolbar" justify="space-between" align="middle">
                <ElText type="info">前置节点完成后才可执行。</ElText>
                <ElButton type="primary" :loading="acting" :disabled="!canRun" @click="execute">开始{{ selectedStage.name }}</ElButton>
              </ElRow>
            </template>
            <ElEmpty v-if="!selectedStage.attempts.length" description="该节点尚未执行" :image-size="64" />
            <template v-else>
              <ElSelect v-model="runNumber" placeholder="最新执行记录" aria-label="执行轮次">
                <ElOption v-for="run in [...selectedStage.attempts].reverse()" :key="run.number" :value="run.number"
                  :label="`第 ${run.number} 轮 · ${statusText[run.status]} · ${date(run.started_at)}`" />
              </ElSelect>
              <template v-if="attempt">
                <ElAlert v-if="selectedStage.status === 'pending'" type="warning" :closable="false"
                  title="上游或发布配置已更新。以下保留历史执行结果，不代表当前节点已完成，请重新执行。" />
                <ElDescriptions :column="compact ? 1 : 2" size="small">
                  <ElDescriptionsItem label="开始">{{ date(attempt.started_at) }}</ElDescriptionsItem>
                  <ElDescriptionsItem label="结束">{{ date(attempt.finished_at) }}</ElDescriptionsItem>
                </ElDescriptions>
                <pre v-if="attempt.instruction" class="development-text">本轮补充：{{ attempt.instruction }}</pre>
                <DevelopmentPromptSnapshot v-if="attempt.prompt_snapshot" :snapshot="attempt.prompt_snapshot" />
                <ElAlert v-if="attempt.summary" :title="attempt.summary" :type="attempt.status === 'failed' ? 'error' : 'info'" :closable="false" />
                <ElAlert v-if="attempt.questions?.length" title="待补充问题" type="warning" :closable="false" show-icon>
                  <ol><li v-for="(question, index) in attempt.questions" :key="index">{{ question }}</li></ol>
                </ElAlert>
                <ElText v-for="(item, index) in attempt.evidence" :key="index" class="development-evidence">{{ item }}</ElText>
                <ElCollapse v-if="attempt.diff || attempt.diff_error">
                  <ElCollapseItem title="代码差异（相对任务初始代码）" name="diff">
                    <ElText v-if="attempt.diff_error" type="warning">{{ attempt.diff_error }}</ElText>
                    <ElText v-if="attempt.diff_truncated" type="warning">差异超过预览上限，仅展示前 120KB。</ElText>
                    <pre v-if="attempt.diff" class="development-log">{{ attempt.diff }}</pre>
                  </ElCollapseItem>
                </ElCollapse>
                <ElText v-if="attempt.events_truncated" type="warning">记录较多，中间部分已截断；完整会话可通过本机 Codex 会话查看。</ElText>
                <ElTimeline>
                  <ElTimelineItem v-for="(event, index) in attempt.events" :key="index" :timestamp="date(event.time)" placement="top">
                    <ElText type="info">{{ eventNames[event.kind] || '执行记录' }}</ElText>
                    <pre class="development-log">{{ event.text }}</pre>
                  </ElTimelineItem>
                </ElTimeline>
              </template>
            </template>
          </SectionCard>
        </div>
      </template>
      <ElSkeleton v-else-if="detailLoading" :rows="8" animated />
    </div>
  </ElScrollbar>
  <DevelopmentTaskDialog v-if="editingServer && detail" :task="detail" @close="editingServer = false" @saved="serverSaved" />
  <DevelopmentPromptDialog ref="prompts" :task="detail" @changed="serverSaved" />
  <DevelopmentDeploymentDialog ref="deployment" :task="detail" @changed="serverSaved" />
</template>

<style scoped>
.development-content { height: 100%; min-width: 0; min-height: 0; container: development / size; }
.stage-area { align-items: start; }
.analysis-flow :deep(.el-card__body) { padding: 16px; }
.analysis-detail :deep(.el-card__body) { gap: 0; }
.analysis-count { line-height: var(--el-component-size-small); }
.analysis-step { cursor: pointer; }
.analysis-step.selected :deep(.el-step__head.is-wait) { color: var(--el-color-primary); }
.analysis-step :deep(.el-step__description:empty) { display: none; }
.step-selector { width: 100%; height: auto; padding: 10px; border-radius: var(--el-border-radius-base); }
.step-selector.is-text { border: 1px solid transparent; }
.step-selector :deep(> span) { width: 100%; flex-direction: column; align-items: flex-start; gap: 6px; }
.step-selector .el-text { align-self: flex-start; }
@container development (width >= 620px) {
  .stage-area.with-analysis {
    grid-template-columns: 196px minmax(0, 1fr);
    grid-template-rows: 100cqh;
    align-items: stretch;
  }
  .with-analysis > .el-card { min-height: 0; }
  .with-analysis :deep(.el-card__header .toolbar) { min-height: var(--el-component-size); }
  .analysis-flow :deep(.el-card__body) { align-content: stretch; }
  .analysis-running :deep(.el-card__body) { grid-template-rows: auto minmax(140px, 1fr); }
  .analysis-flow .el-steps { display: grid; grid-auto-rows: minmax(64px, 1fr); }
  .analysis-step :deep(.el-step__head) { display: flex; align-items: center; }
  .analysis-step :deep(.el-step__line) { top: 50%; bottom: -50%; }
  .analysis-step :deep(.el-step__title) { box-sizing: border-box; height: 100%; padding-block: 4px; }
  .step-selector { height: 100%; }
  .step-selector.is-text:not(:hover) { background: var(--el-fill-color-lighter); }
  .step-selector :deep(> span), .step-selector .el-text { align-self: center; align-items: center; }
}
@container development (width < 620px) {
  .analysis-running .execution-log { height: clamp(180px, 50cqh, 420px); }
  .analysis-step :deep(.el-step__head) { top: 6px; }
  .analysis-step:last-child :deep(.el-step__title) { padding-bottom: 0; }
  .step-selector :deep(> span) { flex-direction: row; justify-content: space-between; align-items: center; }
}
.development-text, .development-log, :deep(.development-log) { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font-size: var(--el-font-size-small); line-height: 1.7; }
.development-log, :deep(.development-log) { max-height: 320px; overflow: auto; padding: 12px; border-radius: var(--el-border-radius-base); background: var(--el-fill-color-light); }
.development-evidence { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
