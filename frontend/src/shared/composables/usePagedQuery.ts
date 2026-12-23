/**
 * 【文件说明】统一服务端分页、条件快照、末页回退和后台刷新。
 * 【上游调用】代码仓库、服务器和提示词管理
 * 【模块依赖】Vue、useLatestRequest、usePolling
 * 【应用场景】翻页和刷新使用已提交的条件，搜索及重置回到首页。
 */
import { onMounted, ref, shallowRef, type Ref } from "vue";
import { useLatestRequest } from "./useLatestRequest";
import { usePolling } from "./usePolling";

type QueryOptions<Row, Filter> = {
  initial: () => Filter;
  normalize: (draft: Filter) => Filter;
  query: (filter: Filter, page: number, size: number, signal: AbortSignal) =>
    Promise<{ list: Row[]; total: number }>;
  message: (cause: unknown) => string;
  pageSize?: number;
  poll?: { interval: number; active: (rows: Row[]) => boolean; paused?: () => boolean };
};

export function usePagedQuery<Row, Filter>(options: QueryOptions<Row, Filter>) {
  const pageSize = options.pageSize ?? 20;
  const draft = ref(options.initial()) as Ref<Filter>;
  const filter = shallowRef(options.normalize(draft.value));
  const rows = shallowRef<Row[]>([]);
  const total = ref(0);
  const page = ref(1);
  const loading = ref(false);
  const error = ref("");
  const request = useLatestRequest();
  const polling = options.poll && usePolling(async () => {
    if (options.poll?.paused?.()) schedule();
    else await loadPage(page.value, true);
  }, options.poll.interval);

  function schedule() {
    if (options.poll?.active(rows.value)) polling?.schedule(!!error.value);
    else polling?.stop();
  }

  async function loadPage(target: number, background = false) {
    const signal = request.start();
    if (signal.aborted) return;
    polling?.stop();
    loading.value = !background;
    if (!background) error.value = "";
    try {
      // 并发删除可能导致末页再次收缩，目标页只允许向前修正。
      while (!signal.aborted) {
        const result = await options.query(filter.value, target, pageSize, signal);
        if (signal.aborted) return;
        const last = Math.max(1, Math.ceil(result.total / pageSize));
        if (target > last && result.total > 0) {
          target = last;
          continue;
        }
        page.value = Math.min(target, last);
        total.value = result.total;
        rows.value = result.list;
        error.value = "";
        break;
      }
    } catch (cause) {
      if (signal.aborted) return;
      if (!background) {
        page.value = target;
        total.value = 0;
        rows.value = [];
      }
      error.value = options.message(cause);
    } finally {
      if (!signal.aborted) {
        loading.value = false;
        schedule();
      }
    }
  }

  function search() {
    filter.value = options.normalize(draft.value);
    return loadPage(1);
  }
  function reset() {
    draft.value = options.initial();
    return search();
  }
  function replaceRows(next: Row[]) {
    request.cancel();
    loading.value = false;
    rows.value = next;
    schedule();
  }
  onMounted(search);
  return { draft, filter, pageSize, rows, page, total, error, loading, loadPage, search, reset, replaceRows };
}
