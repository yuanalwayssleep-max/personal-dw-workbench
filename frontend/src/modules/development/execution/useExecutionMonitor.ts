/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】按任务同步执行详情和轮次日志，管理推送、增量查询、暂停及恢复。
 */
import { computed, onScopeDispose, ref } from 'vue';
import { isAxiosError } from 'axios';
import { useLatestRequest } from '@/shared/composables/useLatestRequest';
import { usePolling } from '@/shared/composables/usePolling';
import { developmentApi, type DevelopmentTask, type DevelopmentAttempt, type ExecutionPage } from '../api/development';
import { errorText } from './developmentDisplay';

// 执行面板以 taskId 为 key，每个面板独占一个监听周期。
export function useExecutionMonitor(taskId: string, changed: (task: DevelopmentTask) => void) {
  const detail = ref<DevelopmentTask>();
  const detailError = ref('');
  const detailLoading = ref(false);
  const running = computed(() => detail.value?.status === 'running');
  // 独立重跑不会移动主流程。三步开发有自己的日志，没有运行轮次时只轮询状态。
  const active = computed(() => {
    if (!running.value || !detail.value) return;
    for (const stage of detail.value.stages) {
      for (const step of stage.steps ?? []) {
        const round = step.attempts.at(-1);
        if (round?.status === 'running') return { stage, step, node: step.code, round };
      }
      const round = stage.attempts.at(-1);
      if (round?.status === 'running') return { stage, step: undefined, node: stage.code, round };
    }
  });
  const request = useLatestRequest();
  let disposed = false;
  let legacy = false;
  const polling = usePolling(sync, 1800);
  let syncing: AbortSignal | undefined;
  let stream: AbortController | undefined;
  let retryStreamAt = 0;

  // SSE 和增量轮询共用轮次游标，重连时忽略已显示的事件。
  function append(round: DevelopmentAttempt, page: ExecutionPage) {
    let cursor = round.last_event_id ?? 0;
    if (!cursor) round.events = [];
    for (const event of page.items) {
      if (event.id <= cursor) continue;
      round.events.push(event);
      cursor = event.id;
    }
    if (round.events.length > 1000) {
      round.events.splice(100, round.events.length - 1000);
      round.events_truncated = true;
    }
    round.last_event_id = cursor;
  }

  function schedule() {
    const task = detail.value;
    if (!task || disposed || !running.value || stream) return;
    const current = active.value;
    if (!current || document.hidden || legacy || Date.now() < retryStreamAt) {
      polling.schedule();
      return;
    }
    polling.stop();
    const controller = stream = new AbortController();
    void subscribe(task, current.node, current.round, controller.signal);
  }

  async function subscribe(task: DevelopmentTask, node: string, round: DevelopmentAttempt, signal: AbortSignal) {
    try {
      const frames = developmentApi.stream(task.id, node, round.number, task.revision, round.last_event_id ?? 0, signal);
      for await (const frame of frames) {
        if (signal.aborted || task !== detail.value) return;
        if (frame.type === 'refresh') return void loadDetail();
        if (frame.type === 'renew') {
          stream = undefined;
          schedule();
          return;
        }
        if (frame.type !== 'events') break;
        append(round, frame);
        detailError.value = '';
      }
    } catch (error) {
      if (signal.aborted) return;
      if (isAxiosError(error) && [401, 403].includes(error.response?.status ?? 0)) {
        stream = undefined;
        return;
      }
    }
    if (signal.aborted || disposed || task !== detail.value) return;
    stream = undefined;
    retryStreamAt = Date.now() + 30000;
    void sync();
  }

  function pauseStream() {
    if (!document.hidden || (!stream && !syncing)) return;
    stream?.abort();
    syncing = undefined;
    request.cancel();
    stream = undefined;
    polling.schedule();
  }
  document.addEventListener('visibilitychange', pauseStream);

  function invalidate() {
    syncing = undefined;
    request.cancel();
    stream?.abort();
    stream = undefined;
    polling.stop();
    detailLoading.value = false;
  }
  async function sync() {
    const task = detail.value;
    if (!task || !running.value || disposed) return;
    if (legacy) return loadDetail();
    const signal = syncing = request.start();
    try {
      const state = await developmentApi.status(task.id, signal);
      if (signal.aborted) return;
      if (state.status !== task.status || state.revision !== task.revision ||
          state.current_stage !== task.current_stage || state.current_analysis_step !== (task.current_analysis_step ?? null)) {
        return loadDetail();
      }
      const current = active.value;
      const round = current?.round;
      if (state.node !== (current?.node ?? null) || state.attempt !== (round?.number ?? null)) return loadDetail();
      if (round && state.node) {
        let cursor = round.last_event_id ?? 0;
        while (cursor < state.lastEventId) {
          const page = await developmentApi.events(task.id, state.node, round.number, cursor, signal);
          if (signal.aborted) return;
          if (page.nextAfterId <= cursor) return loadDetail();
          append(round, page);
          if (!round.last_event_id || round.last_event_id <= cursor) return loadDetail();
          cursor = round.last_event_id;
          if (!page.hasMore || document.hidden) break;
        }
      }
      detailError.value = '';
      schedule();
    } catch (error) {
      if (signal.aborted) return;
      if (isAxiosError(error) && [401, 403].includes(error.response?.status ?? 0)) return;
      if (isAxiosError(error) && [404, 405].includes(error.response?.status ?? 0)) {
        legacy = true;
        return loadDetail();
      }
      detailError.value = errorText(error);
      polling.schedule(true);
    } finally {
      if (syncing === signal) syncing = undefined;
    }
  }
  async function loadDetail(notify = false) {
    invalidate();
    const signal = request.start();
    if (signal.aborted) return;
    detailError.value = '';
    detailLoading.value = true;
    try {
      const value = await developmentApi.get(taskId, signal);
      if (signal.aborted) return;
      const finished = running.value && value.status !== 'running';
      detail.value = value;
      if (notify || finished) changed(value);
      schedule();
    } catch (error) {
      if (!signal.aborted) { detailError.value = errorText(error); polling.stop(); }
    } finally { if (!signal.aborted) detailLoading.value = false; }
  }

  function acceptTask(task: DevelopmentTask) {
    if (disposed || task.id !== taskId) return;
    invalidate();
    detailError.value = '';
    detail.value = task;
    changed(task);
    schedule();
  }

  onScopeDispose(() => {
    disposed = true;
    document.removeEventListener('visibilitychange', pauseStream);
    invalidate();
  });
  return { detail, detailError, detailLoading, running, active, loadDetail, invalidate, acceptTask };
}
