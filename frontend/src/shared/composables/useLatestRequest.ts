/**
 * 【文件说明】管理单个查询的请求生命周期。
 * 【上游调用】页面资源、需求列表、任务查询
 * 【模块依赖】Vue、AbortController
 * 【应用场景】查询条件改变或页面卸载时取消旧读取，同批并行查询共享信号。
 */
import { onScopeDispose } from "vue";

export function useLatestRequest() {
  let current: AbortController | undefined;
  let disposed = false;
  function cancel() {
    current?.abort();
    current = undefined;
  }
  function start() {
    cancel();
    const controller = new AbortController();
    if (disposed) controller.abort();
    else current = controller;
    return controller.signal;
  }
  onScopeDispose(() => {
    disposed = true;
    cancel();
  });
  return { start, cancel };
}
