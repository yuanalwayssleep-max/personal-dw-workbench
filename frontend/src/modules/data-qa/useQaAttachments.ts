/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】校验本轮选中的文件，独立跟踪上传、失败重试及删除时的取消。
 */
import { computed, onScopeDispose, reactive, type Ref } from "vue";
import { ElMessage } from "element-plus";
import { isRequestCanceled, requestErrorMessage } from "@/shared/http/client";
import { dataQa } from "./api/dataQa";
import type { QaUpload } from "./types";

const images = ["jpg", "jpeg", "png"];
const extensions = [...images, "pdf", "docx", "txt", "md", "xlsx"];
export const attachmentAccept = extensions.map(ext => "." + ext).join(",");
export const attachmentLimit = 3;
export const maxAttachmentMB = 10;

export function validateAttachment(file: Pick<File, "name" | "size">, count: number) {
  if (count >= attachmentLimit) return `单次提问最多上传 ${attachmentLimit} 个附件`;
  const extension = file.name.match(/\.([^.]+)$/)?.[1].toLowerCase();
  if (!extension || !extensions.includes(extension)) return "暂不支持该文件类型，请上传 jpg/png/pdf/docx/txt/md/xlsx";
  if (file.size > maxAttachmentMB * 1024 * 1024) return `附件大小不能超过 ${maxAttachmentMB}MB`;
  return images.includes(extension) ? "image" : "file";
}

export function useQaAttachments(blocked: Readonly<Ref<boolean>>) {
  const uploads = reactive<QaUpload[]>([]);
  const requests = new Map<number, AbortController>();
  let sequence = 0;
  const uploaded = computed(() => uploads.flatMap(row => row.uploaded ? [row.uploaded] : []));

  async function upload(row: QaUpload) {
    const controller = new AbortController();
    const { signal } = controller;
    requests.set(row.localId, controller);
    row.status = "uploading";
    row.progress = 0;
    row.error = "";
    try {
      const result = await dataQa.upload(row.file, signal, percent => {
        if (!signal.aborted && row.status === "uploading") row.progress = percent;
      });
      if (signal.aborted) return;
      if (!result?.attachmentId?.trim()) throw new Error("未返回附件标识");
      row.uploaded = result;
      row.status = "success";
    } catch (error) {
      if (signal.aborted || isRequestCanceled(error)) return;
      row.status = "failed";
      row.error = requestErrorMessage(error, "未取得有效的附件信息");
      ElMessage.error(row.error);
    } finally {
      if (!signal.aborted) requests.delete(row.localId);
    }
  }

  function attach(file: File) {
    if (blocked.value) return;
    const fileType = validateAttachment(file, uploads.length);
    if (fileType !== "image" && fileType !== "file") {
      ElMessage.warning({ message: fileType, grouping: true });
      return;
    }
    const row = reactive<QaUpload>({
      localId: ++sequence, file, fileType, status: "uploading", progress: 0, error: "",
    });
    uploads.push(row);
    void upload(row);
  }

  function retryUpload(id: number) {
    const row = uploads.find(item => item.localId === id);
    if (!blocked.value && row?.status === "failed") void upload(row);
  }

  function removeUpload(id: number) {
    const index = uploads.findIndex(item => item.localId === id);
    if (blocked.value || index < 0) return;
    requests.get(id)?.abort();
    requests.delete(id);
    uploads.splice(index, 1);
  }

  function resetUploads() {
    for (const request of requests.values()) request.abort();
    requests.clear();
    uploads.splice(0);
  }

  onScopeDispose(resetUploads);
  return { uploads, uploaded, attach, retryUpload, removeUpload, resetUploads };
}
