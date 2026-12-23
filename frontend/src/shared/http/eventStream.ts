/**
 * 【文件说明】解析 JSON 数据帧，处理网络分片、心跳和连接清理。
 * 【上游调用】开发工作台日志订阅
 * 【模块依赖】HTTP 客户端、浏览器流式读取
 * 【应用场景】服务端使用 SSE 标准空行分帧，传输中断交由业务层恢复。
 */
import { apiEventStream } from "./client";

export async function* readEventStream<T>(path: string, signal: AbortSignal): AsyncGenerator<T> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal.aborted) return;
  signal.addEventListener("abort", abort, { once: true });
  let timeout = setTimeout(abort, 15000);
  const decoder = new TextDecoder();
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  try {
    const stream = await apiEventStream(path, controller.signal);
    reader = stream.getReader();
    let buffer = "";
    while (!signal.aborted) {
      const chunk = await reader.read();
      if (chunk.done) break;
      clearTimeout(timeout);
      timeout = setTimeout(abort, 30000);
      buffer += decoder.decode(chunk.value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop()!;
      if (buffer.length > 8_000_000) throw new Error("事件帧超出上限");
      for (const frame of frames) {
        const data = frame.split(/\r?\n/).filter(line => line.startsWith("data:"))
          .map(line => line.slice(5)).join("\n");
        if (data) yield JSON.parse(data) as T;
      }
    }
  } finally {
    clearTimeout(timeout);
    signal.removeEventListener("abort", abort);
    abort();
    await reader?.cancel().catch(() => {});
  }
}
