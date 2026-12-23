/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】使用当前登录态上传和预览附件，发送提问并查询个人会话。
 */
import type { Message, MessagePage, QaAttachment, Turn } from "../types";
import { apiGet, apiGetBlob, apiPost } from "@/shared/http/client";

const base = "/data-qa";
const attachmentBase = "/qa/attachment";

// 仅在回复显式提供该附件的站内下载路径时显示下载操作，不能把登录凭证发往外部地址。
export function attachmentDownloadPath(item: QaAttachment) {
  if (!/^[\w-]+$/.test(item.attachmentId)) return;
  const path = `${attachmentBase}/${item.attachmentId}/download`;
  if (item.downloadUrl === path) return path;
}

export const dataQa = {
  detail: (before?: number, signal?: AbortSignal) =>
    apiGet<MessagePage>(base + "/conversation" + (before ? "?before_id=" + before : ""), undefined, signal),
  upload(file: File, signal: AbortSignal, progress: (percent: number) => void) {
    const body = new FormData();
    body.append("file", file);
    return apiPost<QaAttachment, FormData>(attachmentBase + "/upload", body, 60000, {
      signal,
      onUploadProgress: ({ loaded, total }) => {
        if (total) progress(Math.min(100, Math.floor(loaded / total * 100)));
      },
    });
  },
  // 图片需携带登录凭证，只按标识访问站内预览接口。
  preview: (id: string, signal: AbortSignal) =>
    apiGetBlob(`${attachmentBase}/${encodeURIComponent(id)}/preview`, signal),
  download: (path: string, signal: AbortSignal) => apiGetBlob(path, signal),
  send(content: string, attachmentIds: string[] = []) {
    const body = attachmentIds.length ? { content, attachmentIds } : { content };
    return apiPost<Turn, typeof body>(base + "/messages", body, 30000);
  },
  message: (mid: number, signal: AbortSignal) =>
    apiGet<{ message: Message; attachmentTip?: string }>(base + "/messages/" + mid, undefined, signal),
  retry: (mid: number) => apiPost<Turn, undefined>(base + "/messages/" + mid + "/retry", undefined, 30000),
};
