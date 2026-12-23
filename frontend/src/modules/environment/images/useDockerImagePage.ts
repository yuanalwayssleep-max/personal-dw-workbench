/**
 * 【页面名称】Docker 镜像管理
 * 【页面路径】环境管理->Docker 镜像管理
 * 【页面业务场景描述】分别维护镜像列表和层明细的查询页码、请求状态及失败重试位置。
 */
import { onMounted, onUnmounted, ref, shallowRef } from "vue";
import { missingImage, type ImagePage } from "@/modules/environment/api/dockerImages";

export function useDockerImagePage<T>(query: (page: number, signal: AbortSignal) => Promise<ImagePage<T>>) {
  const rows = shallowRef<T[]>([]);
  const page = ref(1);
  const total = ref(0);
  const loading = ref(false);
  const error = ref("");
  let request: AbortController | undefined;

  function cancel() {
    request?.abort();
  }

  async function loadPage(target: number) {
    // 拉取完成可能与列表的上一次查询重叠，只接收最新请求的结果。
    cancel();
    request = new AbortController();
    const { signal } = request;
    loading.value = true;
    error.value = "";
    page.value = target;
    try {
      const result = await query(target, signal);
      if (signal.aborted) return;
      rows.value = result.list;
      total.value = result.total;
      page.value = result.pageNo;
    } catch (cause) {
      if (signal.aborted) return;
      rows.value = [];
      error.value = cause instanceof Error && cause.message === missingImage ? missingImage : "加载失败";
    } finally {
      if (!signal.aborted) loading.value = false;
    }
  }

  function refresh() {
    if (!loading.value) void loadPage(page.value);
  }

  onMounted(refresh);
  onUnmounted(cancel);
  return { rows, total, page, loading, error, loadPage, refresh, cancel };
}
