/**
 * 【页面名称】代码仓库知识库
 * 【页面路径】知识库->代码仓库知识库
 * 【页面业务场景描述】按仓库地址分页查询登记记录，跟踪手动同步进度并确认删除。
 */
import { onMounted, onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { isAxiosError } from "axios";
import { codeRepoApi, codeRepoError, type CodeRepo } from "@/api/codeRepo";
import { confirmDelete } from "@/utils/confirmDelete";

export function useCodeRepos() {
  const pageSize = 20;
  const keyword = ref("");
  const appliedKeyword = ref("");
  const page = ref(1);
  const total = ref(0);
  const rows = ref<CodeRepo[]>([]);
  const loading = ref(false);
  const errorMessage = ref("");
  const pending = ref<number>();
  let timer: number | undefined;
  let sequence = 0;
  let disposed = false;

  function schedulePoll() {
    window.clearTimeout(timer);
    if (rows.value.some(row => row.syncStatus === "SYNCING")) {
      timer = window.setTimeout(() => loadPage(page.value, true), 3000);
    }
  }

  async function loadPage(number: number, background = false): Promise<void> {
    if (disposed) return;
    window.clearTimeout(timer);
    const request = ++sequence;
    loading.value = !background;
    if (!background) errorMessage.value = "";
    try {
      const result = await codeRepoApi.list(appliedKeyword.value, number, pageSize);
      if (request !== sequence) return;
      const lastPage = Math.max(1, Math.ceil(result.total / pageSize));
      if (number > lastPage) return loadPage(lastPage);
      page.value = number;
      total.value = result.total;
      rows.value = result.list;
      errorMessage.value = "";
    } catch (error) {
      if (request !== sequence) return;
      // 轮询失败时保留当前列表，下次轮询继续获取进度。
      if (!background) {
        rows.value = [];
        total.value = 0;
        page.value = number;
      }
      errorMessage.value = codeRepoError(error, "仓库列表加载失败，请重试");
    } finally {
      if (request === sequence) {
        loading.value = false;
        schedulePoll();
      }
    }
  }

  function search() {
    appliedKeyword.value = keyword.value.trim();
    void loadPage(1);
  }

  function reset() {
    keyword.value = "";
    search();
  }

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
      sequence++;
      rows.value = [snapshot, ...rows.value.filter(item => item.id !== row.id)];
      if (page.value !== 1) await loadPage(1);
      else schedulePoll();
    } catch (error) {
      if (!disposed) handleFailure(error, "同步请求失败，请重试");
    } finally {
      pending.value = undefined;
    }
  }

  async function remove(row: CodeRepo) {
    if (locked(row)) return;
    if (!await confirmDelete(`确认删除仓库“${row.repoUrl}”吗？该仓库的知识库条目也将一并清除。`)) return;
    if (disposed || locked(row)) return;
    pending.value = row.id;
    try {
      await codeRepoApi.remove(row.id);
      if (disposed) return;
      ElMessage.success("仓库已删除");
      await loadPage(page.value);
    } catch (error) {
      if (!disposed) handleFailure(error, "删除失败，请重试");
    } finally {
      pending.value = undefined;
    }
  }

  onMounted(search);
  onUnmounted(() => {
    disposed = true;
    sequence++;
    window.clearTimeout(timer);
  });

  return {
    keyword, appliedKeyword, page, pageSize, total, rows, loading, errorMessage, pending,
    loadPage, search, reset, locked, sync, remove,
  };
}
