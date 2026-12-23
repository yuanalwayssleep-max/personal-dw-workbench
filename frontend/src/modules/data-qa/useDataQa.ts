/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】提交本轮文字和附件，跟踪回复并在提交结果不明时核对对话记录。
 */
import { usePolling } from "@/shared/composables/usePolling";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { isRequestCanceled, requestErrorMessage } from "@/shared/http/client";
import { computed, onScopeDispose, ref } from "vue";
import { isAxiosError } from "axios";
import { ElMessage } from "element-plus";
import { dataQa } from "@/modules/data-qa/api/dataQa";
import { useQaAttachments } from "./useQaAttachments";
import type { Message, QaAttachment } from "./types";

const localMinute = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
});
export const formatTime = (value: string) => localMinute.format(new Date(value));

function statusOf(error: unknown) {
  return isAxiosError(error) ? error.response?.status : undefined;
}

function withAttachments(message: Message, attachments: QaAttachment[], tip?: string): Message {
  return {
    ...message,
    attachments: message.attachments?.length ? message.attachments : attachments,
    attachmentTip: tip || message.attachmentTip,
  };
}

// 仅附件提问可能有相同的默认文本，不能只凭文本判断是否已提交。
function matchesQuestion(message: Message, lastId: number, content: string, attachments: QaAttachment[]) {
  const ids = message.attachmentIds ?? message.attachments?.map(item => item.attachmentId) ?? [];
  return message.role === "user" && message.id > lastId && message.content === content &&
    ids.length === attachments.length && attachments.every((item, i) => item.attachmentId === ids[i]);
}

export function useDataQa() {
  const messages = ref<Message[]>([]);
  const question = ref("");
  const loading = ref(false);
  const detailError = ref(false);
  const posting = ref(false);
  const more = ref(false);
  const paging = ref(false);
  const pendingId = ref<number | null>(null);
  const blocked = computed(() => posting.value || !!pendingId.value || loading.value || detailError.value);
  const { uploads, uploaded, attach, removeUpload, retryUpload, resetUploads } = useQaAttachments(blocked);
  const length = computed(() => Array.from(question.value.trim()).length);
  const canSend = computed(() => !blocked.value && length.value <= 1000 &&
    (length.value > 0 || uploads.length > 0) && uploaded.value.length === uploads.length);
  const polling = usePolling(poll, 1000);
  const detailRequest = useLatestRequest();
  const olderRequest = useLatestRequest();
  const replyRequest = useLatestRequest();
  let view = 0;

  function invalidate() {
    polling.stop();
    detailRequest.cancel();
    olderRequest.cancel();
    replyRequest.cancel();
    return ++view;
  }

  function track(id: number | null) {
    pendingId.value = id;
    if (id) polling.schedule();
  }

  async function load() {
    const run = invalidate();
    loading.value = true;
    paging.value = detailError.value = false;
    try {
      const page = await dataQa.detail(undefined, detailRequest.start());
      if (view !== run) return;
      messages.value = page.messages;
      more.value = page.has_more;
      track(page.pending_id);
    } catch {
      if (view === run) detailError.value = true;
    } finally {
      if (view === run) loading.value = false;
    }
  }

  async function loadOlder() {
    const before = messages.value[0]?.id;
    if (!before || !more.value || paging.value || loading.value) return;
    const run = view;
    paging.value = true;
    try {
      const page = await dataQa.detail(before, olderRequest.start());
      if (run !== view) return;
      if (page.conversation?.id !== messages.value[0]?.conversation_id) return load();
      messages.value = [...page.messages, ...messages.value];
      more.value = page.has_more;
    } catch {
      if (run === view) ElMessage.warning("历史消息加载失败，请重试");
    } finally {
      if (run === view) paging.value = false;
    }
  }

  function merge(message: Message) {
    const index = messages.value.findIndex(item => item.id === message.id);
    if (index >= 0) messages.value[index] = message;
    else messages.value.push(message);
  }

  async function poll() {
    const mid = pendingId.value;
    if (!mid) return;
    const run = view;
    const signal = replyRequest.start();
    try {
      const { message, attachmentTip } = await dataQa.message(mid, signal);
      if (signal.aborted || run !== view || mid !== pendingId.value) return;
      if (message.status === "pending") return polling.schedule();
      const parent = messages.value.find(item => item.id === message.reply_to_id);
      if (attachmentTip && parent) parent.attachmentTip = attachmentTip;
      else if (attachmentTip) message.attachmentTip = attachmentTip;
      if (messages.value.some(m => m.id === mid)) merge(message);
      track(null);
    } catch (error) {
      if (signal.aborted || run !== view || isRequestCanceled(error)) return;
      if ((statusOf(error) ?? 500) < 500) return load();
      polling.schedule(true);
    }
  }

  function resetDraft() {
    question.value = "";
    resetUploads();
  }

  async function send(retry?: Message) {
    if (blocked.value || (retry ? retry.status !== "failed" : !canSend.value)) return;
    const content = question.value.trim() || "请阅读附件内容";
    const attachments = retry ? [] : uploaded.value;
    const run = view;
    const lastId = messages.value.at(-1)?.id ?? 0;
    posting.value = true;
    try {
      const turn = retry ? await dataQa.retry(retry.id) :
        await dataQa.send(content, attachments.map(item => item.attachmentId));
      if (run !== view) return;
      if (!retry) resetDraft();
      if (messages.value.length && messages.value[0].conversation_id !== turn.conversation.id) return load();
      const original = retry && messages.value.find(item => item.id === turn.question.id);
      merge(withAttachments(turn.question, original?.attachments ?? attachments, turn.attachmentTip || original?.attachmentTip));
      merge(turn.reply);
      track(turn.reply.status === "pending" ? turn.reply.id : null);
    } catch (error) {
      if (run !== view || isRequestCanceled(error)) return;
      const status = statusOf(error);
      if (status === 409 || (retry && status === 404)) {
        ElMessage.warning("发送失败，请重试。对话状态已变化，正在刷新消息");
        return load();
      }
      if ((!status || status >= 500) && status !== 503) {
        // 响应丢失时只读核实。核实请求也失败时保持输入区可编辑，不自动重发。
        const signal = detailRequest.start();
        const page = await dataQa.detail(undefined, signal).catch(() => null);
        if (signal.aborted || run !== view) return;
        const accepted = page?.messages.find(item => retry ?
          item.id === retry.id && item.status !== "failed" : matchesQuestion(item, lastId, content, attachments));
        if (page && accepted) {
          if (!retry) resetDraft();
          for (const item of page.messages) merge(item === accepted && !retry ? withAttachments(item, attachments) : item);
          track(page.pending_id);
          return;
        }
      }
      const reason = status === 503 ? "智能问答尚未就绪，请稍后再试" : requestErrorMessage(error, "");
      ElMessage.error(reason ? "发送失败，请重试。" + reason : "发送失败，请重试");
    } finally {
      posting.value = false;
    }
  }

  void load();
  onScopeDispose(invalidate);
  return { messages, loading, detailError, posting, blocked, question, more, paging,
    uploads, attach, removeUpload, retryUpload, canSend, length,
    pendingId, load, loadOlder, send };
}
