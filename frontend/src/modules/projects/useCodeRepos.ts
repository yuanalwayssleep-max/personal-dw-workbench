/**
 * 【页面名称】代码仓库
 * 【页面路径】项目管理->代码仓库
 * 【页面业务场景描述】按仓库地址分页查询登记记录，跟踪手动同步进度并确认删除。
 */
import { useProjectInvalidation } from "@/app/composables/useWorkspaceOptions";
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { isAxiosError } from "axios";
import { codeRepoApi, codeRepoError, type CodeRepo } from "./api/codeRepo";
import { confirmDelete } from "@/shared/utils/confirmDelete";

export function useCodeRepos() {
  const invalidateProjects = useProjectInvalidation();
  const pending = ref<number>();
  let disposed = false;
  const {
    draft: keyword, filter: appliedKeyword, page, pageSize, total, rows, loading,
    error: errorMessage, loadPage, search, reset, replaceRows,
  } = usePagedQuery<CodeRepo, string>({
    initial: () => "",
    normalize: value => value.trim(),
    query: (filter, page, size, signal) => codeRepoApi.list(filter, page, size, signal),
    message: cause => codeRepoError(cause, "仓库列表加载失败，请重试"),
    poll: {
      interval: 3000,
      active: items => items.some(row => row.syncStatus === "SYNCING"),
      paused: () => !!pending.value,
    },
  });

  function handleFailure(error: unknown, fallback: string) {
    ElMessage.error(codeRepoError(error, fallback));
    if (isAxiosError(error) && [404, 409].includes(error.response?.status ?? 0)) {
      void loadPage(page.value);
    }
  }

  function locked(row: CodeRepo) {
    return loading.value || !!pending.value || row.syncStatus === "SYNCING";
  }

  async function sync(row: CodeRepo) {
    if (locked(row)) return;
    pending.value = row.id;
    try {
      const snapshot = await codeRepoApi.sync(row.id);
      if (disposed) return;
      // 使同步前发出的轮询失效。服务端按更新时间倒序，新任务会移到第一页。
      replaceRows([snapshot, ...rows.value.filter(item => item.id !== row.id)]);
      if (page.value !== 1) await loadPage(1);
    } catch (error) {
      if (!disposed) handleFailure(error, "同步请求失败，请重试");
    } finally {
      pending.value = undefined;
    }
  }

  async function remove(row: CodeRepo) {
    if (locked(row)) return;
    if (!await confirmDelete(`确认删除仓库“${row.repoUrl}”吗？关联项目将自动解绑，仓库的知识库条目也将一并清除。`)) return;
    if (disposed || locked(row)) return;
    pending.value = row.id;
    try {
      await codeRepoApi.remove(row.id);
      invalidateProjects();
      if (disposed) return;
      ElMessage.success("仓库已删除");
      await loadPage(page.value);
    } catch (error) {
      if (!disposed) handleFailure(error, "删除失败，请重试");
    } finally {
      pending.value = undefined;
    }
  }

  onUnmounted(() => { disposed = true; });

  return {
    keyword, appliedKeyword, page, pageSize, total, rows, loading, errorMessage, pending,
    loadPage, search, reset, locked, sync, remove,
  };
}
