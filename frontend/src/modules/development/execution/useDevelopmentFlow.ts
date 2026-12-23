/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】刷新任务流程并管理可重跑节点，代码开发子流程从执行管理单独触发。
 */
import { useAuthStore } from "@/app/stores/auth";
import { usePolling } from '@/shared/composables/usePolling';
import { useLatestRequest } from '@/shared/composables/useLatestRequest';
import { canRetryRead } from '@/shared/http/client';
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { workspaceApi, type FlowNode, type WorkspaceId, type WorkspaceMessage } from '@/modules/development/api/developmentWorkspace';

const busyMessage = '节点正在执行中，请等待执行完成';
const unavailable = '该节点当前状态不支持重新执行';
const failed = '重新执行发起失败，请重试';

export function useDevelopmentFlow(taskId: string, onRecord: (message: WorkspaceMessage) => void, onFinish: () => void) {
  const nodes = ref<FlowNode[]>([]);
  const loading = ref(true);
  const error = ref(false);
  const submitting = ref(false);
  const picker = ref(false);
  const all = computed(() => nodes.value.flatMap(node => [node, ...node.children]));
  const reexecuting = computed(() => all.value.some(node => !!node.reexecuteFlag));
  const auth = useAuthStore();
  const eligible = computed(() => all.value.filter(node =>
    (node.nodeId !== "release" || auth.can("workbench.deploy")) &&
    node.reexecutable !== false && node.nodeId !== 'development' &&
    (node.status === 'SUCCESS' || node.status === 'FAILED'))
    .sort((a, b) => Date.parse(b.endTime || b.startTime || '1970-01-01') - Date.parse(a.endTime || a.startTime || '1970-01-01')));
  const polling = usePolling(() => load(true), 10000);
  const request = useLatestRequest();
  let disposed = false;

  function stopPolling() {
    polling.stop();
    request.cancel();
  }

  async function load(background = false, notify = true) {
    if (disposed || submitting.value) return;
    polling.stop();
    const signal = request.start();
    loading.value = !background && !nodes.value.length;
    if (!background) error.value = false;
    try {
      const result = await workspaceApi.flow(taskId, signal);
      if (signal.aborted) return;
      const before = all.value.filter(node => node.status === 'RUNNING');
      nodes.value = result.list.map(node => ({ ...node, children: node.children ?? [] }));
      error.value = false;
      if (result.runningCount > 0) polling.schedule();
      if (notify && before.some(old => !all.value.some(node => node.nodeId === old.nodeId && node.status === 'RUNNING'))) onFinish();
    } catch (cause) {
      if (signal.aborted) return;
      error.value = true;
      if (canRetryRead(cause)) polling.schedule(true);
    } finally {
      if (!signal.aborted) loading.value = false;
    }
  }

  function openPicker() {
    if (reexecuting.value) ElMessage.warning(busyMessage);
    else if (eligible.value.length) picker.value = true;
  }

  async function reexecute(id: WorkspaceId, confirmRelease = false, instruction?: string) {
    if (submitting.value || disposed) return;
    const node = eligible.value.find(item => item.nodeId === id);
    if (!node) return void ElMessage.warning(unavailable);
    if (reexecuting.value) return void ElMessage.warning(busyMessage);
    submitting.value = true;
    // 防止重跑前发出的轮询响应覆盖刚提交的状态。
    stopPolling();
    try {
      const result = await workspaceApi.reexecute(taskId, id, confirmRelease, instruction);
      if (disposed) return;
      if (result.status !== 'RUNNING' || String(result.nodeId) !== String(id) || !result.message) throw new Error(failed);
      Object.assign(node, { status: 'RUNNING', reexecuteFlag: true, startTime: result.reexecuteTime, endTime: null });
      picker.value = false;
      error.value = false;
      onRecord(result.message);
      polling.schedule();
      return true;
    } catch (cause) {
      if (disposed) return;
      const message = cause instanceof Error ? cause.message : '';
      ElMessage.error([busyMessage, unavailable].includes(message) ? message : failed);
      if (all.value.some(item => item.status === 'RUNNING') || error.value) polling.schedule(!!error.value);
    } finally {
      submitting.value = false;
    }
  }

  onMounted(() => void load());
  onBeforeUnmount(() => { disposed = true; stopPolling(); });
  return { nodes, loading, error, eligible, reexecuting, picker, submitting, load, openPicker, reexecute };
}
