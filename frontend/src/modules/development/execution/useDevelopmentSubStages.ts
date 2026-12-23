/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】手动触发沙箱准备、代码开发和开发联调，轮询最新任务并隔离各轮日志与差异。
 */
import { useLatestRequest } from '@/shared/composables/useLatestRequest';
import { usePolling } from '@/shared/composables/usePolling';
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { DevelopmentTask } from '@/modules/development/api/development';
import {
  developmentSubStages as api, flowTypes, type FlowType, type FlowSummary,
  type FlowOverview, type FlowResult, type FlowDiff, type FlowTaskId,
} from '@/modules/development/api/developmentSubStages';
import { errorText, flowNames, outputText } from './developmentDisplay';

const active = (task?: FlowSummary) => task?.taskId != null && ['PENDING', 'RUNNING'].includes(task.status);
const missingContext = '需先关联技术方案与项目仓库';
const logLimit = 65536;

export function useDevelopmentSubStages(
  props: { task: DevelopmentTask; disabled: boolean },
  onChange: () => void,
) {
  const reqId = props.task.id;
  const overview = ref<FlowOverview>();
  const selected = ref<FlowType>('DEV_PREPARE');
  const result = ref<FlowResult>();
  const diff = ref<FlowDiff>();
  const log = ref('');
  const logTruncated = ref(false);
  const loading = ref(true);
  const starting = ref<FlowType>();
  const problem = ref('');
  const logError = ref(false);
  const diffError = ref(false);
  const running = computed(() => flowTypes.some(type => active(overview.value?.[type])));
  const linked = computed(() => {
    const prepare = overview.value?.DEV_PREPARE;
    if (prepare?.canTrigger != null) return prepare.disabledReason !== missingContext;
    const task = props.task;
    const plan = task.stages.find(s => s.code === 'analysis')?.steps?.find(s => s.code === 'technical');
    const doc = plan?.attempts.at(-1);
    return !!(task.project_id && task.repo_id && task.repo_url && task.branch?.trim() && plan?.status === 'completed' &&
      doc?.status === 'completed' && doc.document_markdown?.trim());
  });
  const finished = computed(() => linked.value && flowTypes.every(type => overview.value?.[type].status === 'SUCCESS'));
  let offset = 0;
  let logComplete = false;
  const polling = usePolling(() => sync(true), 2000);
  const request = useLatestRequest();
  let disposed = false;

  function dependency(type: FlowType) {
    if (!linked.value) return missingContext;
    const item = overview.value?.[type];
    if (item?.canTrigger === false && !running.value) {
      if (item.disabledReason === '请先完成开发准备') return '请先完成' + flowNames.DEV_PREPARE;
      if (item.disabledReason === '请先完成编码实现') return '请先完成' + flowNames.CODING;
      return outputText(item.disabledReason || '暂不可执行');
    }
    if (type === 'SELF_CHECK' && overview.value?.CODING.status !== 'SUCCESS') return '请先完成' + flowNames.CODING;
    if (type !== 'DEV_PREPARE' && overview.value?.DEV_PREPARE.status !== 'SUCCESS') return '请先完成' + flowNames.DEV_PREPARE;
    return '';
  }
  function disabled(type: FlowType) {
    return !overview.value || !!problem.value || !!starting.value || props.disabled || running.value || !!dependency(type);
  }

  function stop() {
    polling.stop();
    request.cancel();
  }
  function resetResult() {
    result.value = diff.value = undefined;
    logError.value = diffError.value = false;
    offset = 0;
    logComplete = false;
    log.value = '';
    logTruncated.value = false;
  }

  async function readLog(id: FlowTaskId, signal: AbortSignal) {
    try {
      // 按服务端字节偏移继续读取，界面仅保留最近的文本。
      while (!signal.aborted) {
        const page = await api.log(id, offset, signal);
        if (signal.aborted) return;
        logError.value = false;
        logComplete = page.eof;
        if (page.nextOffset <= offset) break;
        const text = log.value + page.logText;
        if (text.length > logLimit) logTruncated.value = true;
        log.value = text.slice(-logLimit);
        offset = page.nextOffset;
        // 运行中也可能暂时读完。旧服务没有 hasMore 时仍按偏移探测。
        if (page.eof || page.hasMore === false) break;
      }
    } catch {
      if (!signal.aborted) logError.value = true;
    }
  }
  async function readDiff(id: FlowTaskId, signal: AbortSignal) {
    try {
      const data = await api.diff(id, signal);
      if (signal.aborted) return;
      diff.value = data;
      diffError.value = false;
    } catch {
      if (!signal.aborted) diffError.value = true;
    }
  }

  function refresh() {
    return sync(false);
  }

  async function sync(automatic: boolean) {
    if (disposed || starting.value) return;
    polling.stop();
    const signal = request.start();
    const wasRunning = running.value;
    try {
      const current = await api.status(reqId, signal);
      if (signal.aborted) return;
      if (!flowTypes.every(type => current[type]?.status)) throw new Error('子流程状态不完整');
      if (!overview.value) {
        selected.value = flowTypes.find(type => active(current[type]))
          ?? flowTypes.filter(type => current[type].taskId != null).at(-1) ?? 'DEV_PREPARE';
      }
      overview.value = current;
      problem.value = '';
      const type = selected.value;
      const id = current[type].taskId;
      if (result.value?.taskId !== id) resetResult();
      if (id == null) return;
      // 其他步骤运行时，仅复用已读完且轮次、状态均未变化的终态结果。
      if (automatic && logComplete && !logError.value && !diffError.value &&
          !active(current[type]) && result.value?.taskId === id && result.value.status === current[type].status) return;
      const latest = await api.latest(reqId, type, signal);
      if (signal.aborted) return;
      if (!latest?.taskId) throw new Error('未获取到执行结果');
      // 两次查询间可能已结束或被重跑，重新获取三个按钮的可用状态。
      if (latest.taskId !== id || latest.status !== current[type].status) {
        const updated = await api.status(reqId, signal);
        if (signal.aborted) return;
        overview.value = updated;
        if (latest.taskId !== id) resetResult();
        if (latest.taskId !== updated[type].taskId) return;
      }
      result.value = latest;
      loading.value = false;
      const reads = [readLog(latest.taskId, signal)];
      if (type === 'CODING' && !active(latest) && !latest.noChanges && !diff.value) {
        reads.push(readDiff(latest.taskId, signal));
      }
      await Promise.all(reads);
    } catch {
      if (!signal.aborted) problem.value = '子流程加载失败，请重试';
    } finally {
      if (!signal.aborted) {
        loading.value = false;
        if (wasRunning && !running.value) onChange();
        if (running.value) polling.schedule(!!problem.value || logError.value || diffError.value);
      }
    }
  }

  function select(type: FlowType) {
    if (starting.value || selected.value === type) return;
    selected.value = type;
    resetResult();
    loading.value = true;
    void refresh();
  }
  async function trigger(type: FlowType) {
    if (disabled(type)) return;
    stop();
    starting.value = type;
    try {
      const task = await api.trigger(reqId, type);
      if (disposed) return;
      selected.value = type;
      resetResult();
      loading.value = true;
      Object.assign(overview.value![type], task);
      onChange();
    } catch (error) {
      if (!disposed) ElMessage.error(outputText(errorText(error)));
    } finally {
      starting.value = undefined;
      if (!disposed) void refresh();
    }
  }

  onMounted(refresh);
  onBeforeUnmount(() => { disposed = true; stop(); });
  return {
    selected, overview, linked, result, diff, log, logTruncated, logError, diffError, loading, starting, problem, finished,
    select, trigger, disabled, dependency, refresh,
  };
}
