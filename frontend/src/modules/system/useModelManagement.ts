/**
 * 【页面名称】模型管理
 * 【页面路径】系统设置->模型管理 /settings/llm-models
 * 【页面业务场景描述】管理分页、筛选和删除，按模型隔离测试请求，在连接配置变更后丢弃旧结果。
 */
import { computed, onScopeDispose, ref, shallowReactive } from "vue";
import { isAxiosError } from "axios";
import { ElMessage } from "element-plus";
import { useAuthStore } from "@/app/stores/auth";
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { confirmDelete } from "@/shared/utils/confirmDelete";
import { modelApi, modelError, type ModelFilter, type ModelRecord } from "./api/model";

export function useModelManagement() {
  const auth = useAuthStore();
  const canManage = computed(() => auth.can("llm_model.read") && auth.can("llm_model.manage"));
  const tests = shallowReactive(new Map<number, AbortController>());
  const deleting = ref<number>();
  let disposed = false;
  let pendingPage: number | undefined;
  const list = usePagedQuery<ModelRecord, ModelFilter>({
    initial: () => ({ model_name: "", provider: "", status: "" }),
    normalize: draft => ({
      model_name: draft.model_name.trim(), provider: draft.provider.trim(), status: draft.status,
    }),
    async query(filter, page, size, signal) {
      pendingPage = page;
      try {
        return await modelApi.list(filter, page, size, signal);
      } finally {
        if (!signal.aborted) pendingPage = undefined;
      }
    },
    message: cause => modelError(cause, "模型列表加载失败，请重试"),
  });

  function cancelTest(id: number) {
    tests.get(id)?.abort();
    tests.delete(id);
  }

  onScopeDispose(() => {
    disposed = true;
    for (const controller of tests.values()) controller.abort();
    tests.clear();
  });

  function saved(row: ModelRecord | undefined, connectionChanged: boolean) {
    if (row && connectionChanged) cancelTest(row.id);
    ElMessage.success("模型配置已保存");
    void list.loadPage(row ? list.page.value : 1);
  }

  async function remove(row: ModelRecord) {
    if (!canManage.value || deleting.value !== undefined || list.loading.value) return;
    deleting.value = row.id;
    try {
      const confirmed = await confirmDelete(`确认删除模型“${row.model_name}”（${row.base_url}）吗？删除后无法恢复。`);
      if (!confirmed || disposed || !canManage.value) return;
      const current = list.rows.value.find(item => item.id === row.id);
      if (!current || current.model_name !== row.model_name || current.base_url !== row.base_url) {
        ElMessage.warning("模型配置已变化，请刷新后重新确认");
        return;
      }
      await modelApi.remove(row.id);
      if (disposed) return;
      cancelTest(row.id);
      ElMessage.success("模型已删除");
      await list.loadPage(list.page.value);
    } catch (cause) {
      if (!disposed) ElMessage.error(modelError(cause, "删除失败，请重试"));
    } finally {
      if (!disposed) deleting.value = undefined;
    }
  }

  async function test(row: ModelRecord) {
    const { id } = row;
    if (!canManage.value || tests.has(id) || deleting.value === id || disposed) return;
    const controller = new AbortController();
    tests.set(id, controller);
    try {
      const result = await modelApi.test(id, controller.signal);
      if (controller.signal.aborted || !canManage.value) return;
      const current = list.rows.value.find(item => item.id === id);
      const status = list.filter.value.status;
      // 查询中、记录已刷新或不再匹配筛选时，以服务端当前页为准，避免回写旧行或打断翻页。
      if (pendingPage !== undefined || current?.updated_at !== row.updated_at || (status && status !== result.status)) {
        await list.loadPage(pendingPage ?? list.page.value, true);
      } else {
        list.replaceRows(list.rows.value.map(item => item.id === id ? {
          ...item, status: result.status, last_test_at: result.last_test_at,
          last_test_error: result.last_test_error, updated_at: result.updated_at,
        } : item));
      }
      if (controller.signal.aborted || !canManage.value) return;
      if (result.status === "available") {
        ElMessage.success(`${row.model_name} 测试通过，耗时 ${result.duration_ms} 毫秒`);
      } else {
        ElMessage.error(`${row.model_name} 测试失败，${result.last_test_error}`);
      }
    } catch (cause) {
      if (controller.signal.aborted || !canManage.value) return;
      if (isAxiosError(cause) && [404, 409].includes(cause.response?.status ?? 0)) {
        ElMessage.warning("配置已更新或删除，已忽略本次测试结果");
        await list.loadPage(pendingPage ?? list.page.value, true);
      } else {
        ElMessage.error("未能获取测试结果，请刷新后重试");
      }
    } finally {
      if (tests.get(id) === controller) tests.delete(id);
    }
  }

  return { ...list, canManage, deleting, saved, remove, test, isTesting: (id: number) => tests.has(id) };
}
