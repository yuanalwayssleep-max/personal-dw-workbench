/**
 * 【页面名称】服务器管理
 * 【页面路径】环境管理->服务器管理
 * 【页面业务场景描述】分页查询执行服务器并处理删除操作。
 */
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { computed, onUnmounted, reactive } from "vue";
import { ElMessage } from "element-plus";
import { resourceError, servers, type ResourceFilter, type ExecutionServer } from "@/modules/environment/api/servers";
import { confirmDelete } from "@/shared/utils/confirmDelete";

export function useServerResources() {
  const { draft, filter, rows, total, page, pageSize, error, loading, loadPage, search, reset } =
    usePagedQuery<ExecutionServer, ResourceFilter>({
      initial: () => ({ keyword: "" }),
      normalize: value => ({ ...value, keyword: value.keyword.trim() }),
      query: async (filter, page, size, signal) => {
        const { items, total } = await servers.list(filter, page, size, signal);
        return { list: items, total };
      },
      message: cause => resourceError(cause, "服务器列表加载失败，请重试").message,
    });
  const state = reactive({
    draft, filter, rows, total, page, pageSize, error, loading, changing: false,
    editor: undefined as { row?: ExecutionServer } | undefined,
  });
  const busy = computed(() => state.loading || state.changing);
  const emptyText = computed(() => {
    const { keyword, status } = state.filter;
    return keyword || status != null ? "未找到匹配的服务器" : "暂无服务器，请先新增";
  });
  let disposed = false;

  function refresh() {
    void loadPage(state.page);
  }
  function saved() {
    const editing = !!state.editor?.row;
    state.editor = undefined;
    if (editing) refresh();
    else reset();
  }

  async function remove(row: ExecutionServer) {
    if (busy.value) return;
    state.changing = true;
    try {
      if (!await confirmDelete(`确认删除服务器“${row.name}”吗？`) || disposed) return;
      await servers.remove(row.id);
      if (!disposed) ElMessage.success("删除成功");
    } catch (error) {
      if (!disposed) ElMessage.error(resourceError(error, "操作失败，请重试").message);
    } finally {
      state.changing = false;
    }
    if (!disposed) refresh();
  }

  onUnmounted(() => { disposed = true; });
  return { state, busy, emptyText, loadPage, search, reset, refresh, saved, remove };
}
