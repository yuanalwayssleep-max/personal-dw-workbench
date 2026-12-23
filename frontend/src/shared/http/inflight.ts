/**
 * 【文件说明】合并同一会话内尚未完成的 JSON 查询。
 * 【上游调用】shared/http/client.ts
 * 【模块依赖】AbortController、structuredClone
 * 【应用场景】多个页面同时读取相同数据，允许各自独立取消。
 */
type Read = {
  controller: AbortController;
  result: Promise<unknown>;
  readers: number;
};

const pending = new Map<string, Read>();
// 写入后旧查询仍可完成，但不能再被刷新复用。切换账号时也要取消这些旧查询。
const active = new Set<AbortController>();

export function invalidateReads() {
  pending.clear();
}

export function endReadSession() {
  invalidateReads();
  for (const controller of active) controller.abort();
  active.clear();
}

function startRead(key: string, send: (signal: AbortSignal) => Promise<unknown>) {
  const controller = new AbortController();
  active.add(controller);
  const read: Read = {
    controller, readers: 0,
    result: send(controller.signal).finally(() => {
      active.delete(controller);
      if (pending.get(key) === read) pending.delete(key);
    }),
  };
  pending.set(key, read);
  return read;
}

export async function shareRead<T>(key: string, signal: AbortSignal | undefined,
  send: (signal: AbortSignal) => Promise<T>): Promise<T> {
  const canceled = () => new DOMException("请求已取消", "AbortError");
  if (signal?.aborted) throw canceled();
  const read = pending.get(key) ?? startRead(key, send);
  const transport = read.controller.signal;
  read.readers++;
  return new Promise<T>((resolve, reject) => {
    function release() {
      signal?.removeEventListener("abort", abort);
      transport.removeEventListener("abort", abort);
      read.readers--;
    }
    function abort() {
      release();
      reject(canceled());
      if (!read.readers) {
        if (pending.get(key) === read) pending.delete(key);
        read.controller.abort();
      }
    }
    signal?.addEventListener("abort", abort);
    transport.addEventListener("abort", abort);
    read.result.then(value => {
      if (signal?.aborted || transport.aborted) return;
      release();
      // 最后一位读取者独占原始对象，单次请求无需复制。
      resolve((read.readers ? structuredClone(value) : value) as T);
    }, error => {
      if (signal?.aborted || transport.aborted) return;
      release();
      reject(error);
    }).catch(reject);
  });
}
