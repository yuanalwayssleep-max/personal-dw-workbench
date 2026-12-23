/**
 * 【文件说明】按节点和轮次隔离补充说明及日志。
 * 【上游调用】开发工作台执行面板
 * 【模块依赖】Vue、开发任务接口
 * 【应用场景】任务节点执行与配置。
 */
import { computed, reactive, ref, type Ref } from 'vue';
import type { DevelopmentTask, DevelopmentAnalysisCode, DevelopmentStageCode } from '@/modules/development/api/development';
import { date } from './developmentDisplay';

export function useAnalysisStage(detail: Ref<DevelopmentTask | undefined>, stageCode: Ref<DevelopmentStageCode>, runNumber: Ref<number | undefined>) {
  const analysisCode = ref<DevelopmentAnalysisCode>('product');
  const eventNames: Record<string, string> = { system: '执行进度', session: '会话', command: '命令执行', file: '文件修改', message: '执行反馈', clone: '准备仓库', log: '执行日志', error: '执行异常' };
  const analysisStage = computed(() => detail.value?.stages.find(s => s.code === 'analysis'));
  const analysisSteps = computed(() => analysisStage.value?.steps ?? []);
  const completedCount = computed(() => analysisSteps.value.filter(step => step.status === 'completed').length);
  const analysisIndex = computed(() => analysisSteps.value.findIndex(s => s.code === analysisCode.value));
  const parentStage = computed(() => detail.value?.stages.find(s => s.code === stageCode.value));
  const selectedStage = computed(() => stageCode.value === 'analysis'
    ? analysisSteps.value.find(s => s.code === analysisCode.value) : parentStage.value);
  const attempt = computed(() => {
    const stage = selectedStage.value;
    if (!stage) return;
    // 上游变更后子节点会回到待执行，不能把历史说明和文档当作本轮内容。
    if (stageCode.value === 'analysis') return stage.status === 'pending' ? undefined : stage.attempts.at(-1);
    return stage.attempts.find(a => a.number === runNumber.value) ?? stage.attempts.at(-1);
  });
  // 按节点和执行轮次隔离草稿，清空输入也应保留，不能回填上一轮的说明。
  const drafts = reactive<Record<string, string>>({});
  const draftKey = computed(() => `${analysisCode.value}:${attempt.value?.number ?? 'pending'}`);
  const analysisInstruction = computed({
    get: () => drafts[draftKey.value] ?? attempt.value?.instruction ?? '',
    set: (text: string) => { drafts[draftKey.value] = text; },
  });
  const analysisLog = computed(() => (attempt.value?.events ?? [])
    .map(event => `[${date(event.time)}] ${eventNames[event.kind] || '执行记录'}\n${event.text}`)
    .join('\n\n'));
  return { analysisCode, eventNames, analysisSteps, completedCount, analysisIndex,
    selectedStage, attempt, drafts, draftKey, analysisInstruction, analysisLog };
}
