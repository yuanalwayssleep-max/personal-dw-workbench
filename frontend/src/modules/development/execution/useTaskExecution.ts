/**
 * 【文件说明】协调节点选择、执行条件、重跑与终止。
 * 【上游调用】开发工作台执行面板
 * 【模块依赖】Vue、useExecutionMonitor、useAnalysisStage、开发任务接口
 * 【应用场景】任务节点执行与配置。
 */
import { useAuthStore } from "@/app/stores/auth";
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { useExecutionMonitor } from './useExecutionMonitor';
import { developmentApi, type DevelopmentTask, type DevelopmentStageCode, type DevelopmentAnalysisCode, type DevelopmentStatus,
  type DevelopmentPromptNode } from '@/modules/development/api/development';
import { errorText, flowName } from './developmentDisplay';
import { isAxiosError } from 'axios';
import { useAnalysisStage } from './useAnalysisStage';

export function useTaskExecution(props: {
  taskId: string;
  reexecute: (code: DevelopmentAnalysisCode, instruction: string) => Promise<boolean | void>;
}, emit: (event: 'changed', task: DevelopmentTask) => void, configure: () => void, refreshFlows: () => void) {
  const { detail, detailError, detailLoading, running, active, loadDetail, invalidate, acceptTask } =
    useExecutionMonitor(props.taskId, task => emit('changed', task));
  const auth = useAuthStore();
  const stageCode = ref<DevelopmentStageCode>('analysis');
  const acting = ref(false);
  const instruction = ref('');
  const runNumber = ref<number>();
  const promptNames: Record<DevelopmentPromptNode, string> = {
    product: '产品设计', technical: '技术方案设计', acceptance: '验收标准设计',
    development: '代码开发', testing: '测试验证', release: '上线发布',
  };
  let disposed = false;
  const stageNames = { analysis: '需求分析', development: '代码开发', testing: '测试验证', release: '上线发布' };
  const { analysisCode, eventNames, analysisSteps, completedCount, analysisIndex,
    selectedStage, attempt, drafts, draftKey, analysisInstruction, analysisLog } = useAnalysisStage(detail, stageCode, runNumber);
  watch(detail, (task, previous) => {
    if (!task || previous) return;
    stageCode.value = active.value?.stage.code ?? task.current_stage;
    analysisCode.value = active.value?.step?.code ?? task.current_analysis_step ?? 'product';
  }, { flush: 'sync' });
  const currentNodeText = computed(() => {
    const task = detail.value;
    if (!task) return '';
    if (active.value) {
      const { stage, step } = active.value;
      return step ? `${stageNames[stage.code]} / ${step.name}` : stageNames[stage.code];
    }
    if (task.current_stage === 'analysis') {
      return `需求分析 / ${analysisSteps.value.find(s => s.code === task.current_analysis_step)?.name ?? '产品设计'}`;
    }
    if (task.current_stage === 'development') {
      const flows = task.stages.find(s => s.code === 'development')?.dev_flows;
      const current = flows?.find(flow => flow.status !== 'SUCCESS');
      if (current) return `代码开发 / ${flowName(current.taskType, current.name)}`;
    }
    return stageNames[task.current_stage];
  });
  const activeStageIndex = computed(() => detail.value?.stages.findIndex(s => s.code === detail.value?.current_stage) ?? 0);
  const replayable = computed(() => selectedStage.value && !['pending', 'running'].includes(selectedStage.value.status));
  const canRun = computed(() => {
    if (stageCode.value === "release" && !auth.can("workbench.deploy")) return false;
    if (!detail.value || stageCode.value === 'development' || replayable.value || running.value || acting.value || detailLoading.value) return false;
    const index = detail.value.stages.findIndex(s => s.code === stageCode.value);
    return detail.value.stages.slice(0, index).every(s => s.status === 'completed')
      && (stageCode.value !== 'analysis' || analysisSteps.value.slice(0, analysisIndex.value).every(s => s.status === 'completed'));
  });
  function stepStatus(status: DevelopmentStatus) {
    return status === 'completed' ? 'success' : status === 'running' ? 'process' : status === 'failed' ? 'error' : 'wait';
  }
  function chooseStage(code: DevelopmentStageCode) {
    stageCode.value = code;
    runNumber.value = undefined;
    instruction.value = '';
  }
  function chooseAnalysis(code: DevelopmentAnalysisCode) {
    if (code === analysisCode.value) return;
    analysisCode.value = code;
    runNumber.value = undefined;
    instruction.value = '';
  }
  async function rerunAnalysis() {
    if (stageCode.value !== 'analysis' || !replayable.value || running.value || acting.value || detailLoading.value) return;
    const task = detail.value;
    const code = analysisCode.value;
    const key = draftKey.value;
    const note = analysisInstruction.value;
    const name = promptNames[code];
    const notice = code === 'technical' && detail.value?.stages.some(stage => stage.dev_flows?.length)
      ? '新方案生成后，代码开发、测试验证和上线发布将回到待执行状态。'
      : '本次只重新执行当前节点。';
    const confirmed = await ElMessageBox.confirm(`确认重新执行「${name}」？${note ? '将使用输入框中的补充说明。' : '本轮无补充说明。'}${notice}`,
      '重新执行节点', { confirmButtonText: '确认重新执行', cancelButtonText: '取消' }).then(() => true, () => false);
    if (!confirmed || disposed || acting.value || running.value || detailLoading.value ||
        task !== detail.value || stageCode.value !== 'analysis' || draftKey.value !== key || analysisInstruction.value !== note) return;
    acting.value = true;
    try {
      if (await props.reexecute(code, note) && !disposed) {
        delete drafts[key];
        ElMessage.success(`已发起重新执行「${name}」`);
        await loadDetail(true);
      }
    } finally { acting.value = false; }
  }
  async function execute() {
    if (!canRun.value || !detail.value) return;
    const task = detail.value;
    const code = stageCode.value;
    if (code === 'release') {
      if (!task.deployment_target || !task.deployment_instructions) { configure(); return; }
      if (!await ElMessageBox.confirm(`确认将已测试代码发布到“${task.deployment_target}”？将按任务中的部署方式执行，并检查发布结果。`,
        '上线发布确认', { type: 'warning', confirmButtonText: '确认发布', cancelButtonText: '取消' }).then(() => true, () => false)) return;
    }
    if (disposed || task !== detail.value || code !== stageCode.value || !canRun.value) return;
    acting.value = true; detailError.value = '';
    try {
      const key = draftKey.value;
      const result = await developmentApi.run(task.id, { stage: code,
        instruction: code === 'analysis' ? analysisInstruction.value : instruction.value,
        analysis_step: code === 'analysis' ? analysisCode.value : undefined,
        confirm_release: code === 'release', expected_revision: task.revision });
      if (disposed) return;
      if (code === 'analysis') delete drafts[key];
      acceptTask(result);
      runNumber.value = undefined;
      ElMessage.success('节点已开始执行');
    } catch (error) {
      if (disposed) return;
      if (isAxiosError(error) && error.response?.status === 409) await loadDetail();
      detailError.value = errorText(error);
    }
    finally { acting.value = false; }
  }
  async function cancel() {
    if (!detail.value) return;
    const task = detail.value;
    if (!await ElMessageBox.confirm('停止当前节点？已有记录会保留，发布取消不代表已经回滚。', '停止执行',
      { type: 'warning', confirmButtonText: '停止', cancelButtonText: '返回' }).then(() => true, () => false)) return;
    if (disposed || acting.value || task !== detail.value || !running.value) return;
    acting.value = true;
    invalidate();
    try {
      const result = await developmentApi.cancel(task.id);
      if (disposed) return;
      acceptTask(result);
      refreshFlows();
    } catch (error) {
      if (disposed) return;
      await loadDetail();
      detailError.value = errorText(error);
    }
    finally { acting.value = false; }
  }
  onMounted(loadDetail);
  onScopeDispose(() => { disposed = true; });
  return { detailError, detail, acceptTask,
    stageCode, analysisCode, acting, detailLoading, instruction, runNumber,
    eventNames, analysisSteps, completedCount,
    selectedStage, attempt, analysisInstruction, analysisLog, currentNodeText,
    running, activeStageIndex, replayable, canRun, stepStatus, loadDetail,
    chooseStage, chooseAnalysis, rerunAnalysis, execute,
    cancel };
}
