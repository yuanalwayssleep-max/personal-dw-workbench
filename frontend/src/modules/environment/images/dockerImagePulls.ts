/**
 * 【文件说明】跟踪服务端拉取任务，提交批次并通知当前用户执行结果。
 * 【上游调用】DockerImageManagementPage.vue、DockerImagePullDialog.vue、DockerImagePullResult.vue
 * 【模块依赖】Pinia、useAuthStore、dockerImages、usePolling、useLatestRequest、Element Plus
 * 【应用场景】离开镜像页面后继续跟踪任务，返回时恢复进度，切换账号时清理状态。
 */
import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { defineStore } from "pinia";
import { isAxiosError } from "axios";
import { ElMessage } from "element-plus";
import { dockerImages, type ImagePullTask } from "@/modules/environment/api/dockerImages";
import { useAuthStore } from "@/app/stores/auth";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { usePolling } from "@/shared/composables/usePolling";
import { canRetryRead } from "@/shared/http/client";

function active(task: ImagePullTask) {
  return task.status === "queued" || task.status === "running";
}

function notify(task: ImagePullTask) {
  const warnings = task.items.filter(item => item.syncWarning).length;
  const message = `${task.serverName} 镜像拉取完成，成功 ${task.successCount} 个，失败 ${task.failCount} 个`;
  ElMessage({
    message: message + (warnings ? `，${warnings} 个明细同步失败` : ""),
    type: task.failCount || warnings ? "warning" : "success",
  });
}

export const useDockerImagePullStore = defineStore("dockerImagePulls", () => {
  const auth = useAuthStore();
  const tasks = shallowRef<ImagePullTask[]>([]);
  const pending = computed(() => tasks.value.filter(active));
  const submitting = ref(false);
  const error = ref("");
  const catalogVersion = ref(0);
  const polling = usePolling(() => refresh(true), 3000);
  const request = useLatestRequest();

  function cancel() {
    polling.stop();
    request.cancel();
  }

  function schedule(failed = false) {
    if (pending.value.length && auth.user) polling.schedule(failed);
  }

  // 最近批次包含离开期间的结果。活动批次可能排在历史记录的第二页以后。
  async function snapshot(signal: AbortSignal) {
    const recent = await dockerImages.pullTasks(1, signal);
    const byId = new Map(recent.list.map(task => [task.taskId, task]));
    if (recent.total > recent.pageSize) {
      for (let page = 1; ; page++) {
        const result = await dockerImages.pullTasks(page, signal, undefined, true);
        for (const task of result.list) byId.set(task.taskId, task);
        if (!result.list.length || page * result.pageSize >= result.total) break;
      }
    }
    // 已从活动列表消失的旧批次要查询最终结果，不能直接判定成功。
    for (const task of pending.value) {
      if (!byId.has(task.taskId)) byId.set(task.taskId, await dockerImages.pullTask(task.taskId, signal));
    }
    return [...byId.values()].sort((a, b) => b.taskId - a.taskId);
  }

  async function refresh(poll = false) {
    if (!auth.user) return;
    polling.stop();
    const signal = request.start();
    if (signal.aborted) return;
    try {
      let next: ImagePullTask[];
      if (poll && pending.value.length === 1) {
        const task = await dockerImages.pullTask(pending.value[0].taskId, signal);
        next = tasks.value.map(old => old.taskId === task.taskId ? task : old);
      } else {
        next = await snapshot(signal);
      }
      if (signal.aborted) return;
      for (const old of pending.value) {
        const task = next.find(item => item.taskId === old.taskId);
        if (!task) continue;
        if (task.successCount > old.successCount) catalogVersion.value++;
        if (!active(task) && task.createdBy === auth.user.id) notify(task);
      }
      tasks.value = next;
      error.value = "";
      schedule();
    } catch (cause) {
      if (signal.aborted) return;
      if (isAxiosError(cause) && [401, 403].includes(cause.response?.status ?? 0)) return;
      error.value = "拉取状态更新失败";
      if (canRetryRead(cause)) schedule(true);
    }
  }

  function isPending(serverId: number | undefined, key: string) {
    return pending.value.some(task => task.serverId === serverId &&
      task.items.some(item => item.key === key && (item.status === "queued" || item.status === "running")));
  }

  async function submit(serverId: number, images: string[]) {
    const user = auth.user;
    if (!user || submitting.value) return false;
    if (images.some(key => isPending(serverId, key))) {
      ElMessage.warning("所选镜像已有拉取任务，请勿重复提交");
      return false;
    }
    submitting.value = true;
    try {
      const task = await dockerImages.pull(serverId, images);
      if (user !== auth.user) return false;
      cancel();
      tasks.value = [task, ...tasks.value.filter(old => old.taskId !== task.taskId)];
      schedule();
      ElMessage.success("拉取任务已提交，可离开页面");
      return true;
    } catch (cause) {
      if (user !== auth.user) return false;
      if (isAxiosError(cause) && !cause.response) {
        ElMessage.warning("未收到提交结果，请先查看拉取记录");
        void refresh();
      } else {
        ElMessage.error(cause instanceof Error ? cause.message : "拉取任务提交失败");
      }
      return false;
    } finally {
      if (user === auth.user) submitting.value = false;
    }
  }

  watch(() => auth.user, () => {
    cancel();
    tasks.value = [];
    catalogVersion.value = 0;
    submitting.value = false;
    error.value = "";
  }, { flush: "sync" });
  onScopeDispose(cancel);

  return { tasks, pending, submitting, error, catalogVersion, refresh, isPending, submit };
});
