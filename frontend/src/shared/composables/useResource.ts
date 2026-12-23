/**
 * 【文件说明】按页面生命周期加载单项资源，合并并发读取并丢弃失效响应。
 * 【上游调用】管理列表、首页和工作区选项
 * 【模块依赖】Vue、Element Plus
 * 【应用场景】页面首次访问、服务端写入后的定向刷新和失败重试。
 */
import { onScopeDispose, shallowRef } from "vue";
import { useLatestRequest } from "./useLatestRequest";
import { isAccessFailure, isRequestCanceled } from "@/shared/http/client";
import { ElMessage } from "element-plus";

export function useResource<T>(fetch: (signal: AbortSignal) => Promise<T>, initial: T, auto = true) {
  const data = shallowRef<T>(initial);
  const loading = shallowRef(false);
  const error = shallowRef("");
  let request: Promise<void> | undefined;
  const latest = useLatestRequest();
  let disposed = false;

  function load(force = false) {
    if (disposed) return Promise.resolve();
    if (request && !force) return request;
    const signal = latest.start();
    loading.value = true;
    error.value = "";
    request = fetch(signal).then(value => {
      if (!signal.aborted) data.value = value;
    }).catch(cause => {
      if (signal.aborted || isRequestCanceled(cause)) return;
      error.value = cause instanceof Error ? cause.message : "数据加载失败，请重试";
      if (auto && !isAccessFailure(cause)) ElMessage.error({ message: error.value, grouping: true });
    }).finally(() => {
      if (!signal.aborted) {
        loading.value = false;
        request = undefined;
      }
    });
    return request;
  }
  onScopeDispose(() => { disposed = true; });
  if (auto) void load();
  return { data, loading, error, load, refresh: () => load(true) };
}
