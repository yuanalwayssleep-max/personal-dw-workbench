/**
 * 【文件说明】调度串行轮询，隐藏时暂停，恢复时立即同步。
 * 【上游调用】开发工作台、智能问答、镜像拉取和分页查询
 * 【模块依赖】Vue 作用域
 * 【应用场景】请求结束后由业务决定是否继续，失败时限制重试频率。
 */
import { onScopeDispose } from 'vue';

export function usePolling(run: () => Promise<void>, interval: number) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let pending = false;
  let disposed = false;
  let delay = interval;
  function stop() {
    clearTimeout(timer);
    pending = false;
    document.removeEventListener('visibilitychange', visibility);
  }
  function tick() {
    if (!pending || document.hidden) return;
    stop();
    void run();
  }
  function schedule(failed = false) {
    if (disposed) return;
    stop();
    pending = true;
    delay = failed ? Math.min(delay * 2, 30000) : interval;
    document.addEventListener('visibilitychange', visibility);
    if (!document.hidden) timer = setTimeout(tick, delay);
  }
  function visibility() {
    clearTimeout(timer);
    if (!document.hidden) tick();
  }
  onScopeDispose(() => {
    disposed = true;
    stop();
  });
  return { schedule, stop };
}
