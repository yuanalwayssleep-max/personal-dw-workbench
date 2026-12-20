/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】管理个人会话，发送提问并跟踪本会话的待回复消息，支持原位重试。
 */
import { computed, onBeforeUnmount, ref } from "vue";
import { isAxiosError } from "axios";
import { ElMessage } from "element-plus";
import { dataQa } from "@/api/dataQa";
import type { Conversation, Message } from "@/types/dataQa";

const localMinute = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
});
export const formatTime = (value: string) => localMinute.format(new Date(value));

function statusOf(error: unknown) {
  return isAxiosError(error) ? error.response?.status : undefined;
}

export function useDataQa() {
  const conversations = ref<Conversation[]>([]);
  const searchText = ref("");
  const keyword = ref("");
  const listLoading = ref(false);
  const listError = ref(false);
  const active = ref<Conversation | null>(null);
  const messages = ref<Message[]>([]);
  const loading = ref(false);
  const detailError = ref(false);
  const question = ref("");
  const posting = ref(false);
  const pending = computed(() => messages.value.find(m => m.role === "assistant" && m.status === "pending"));
  const blocked = computed(() => posting.value || !!pending.value || loading.value || detailError.value);
  let listRun = 0;
  let view = 0;
  let disposed = false;
  let timer: ReturnType<typeof setTimeout>;

  function reset(conversation: Conversation | null = null) {
    ++view;
    clearTimeout(timer);
    active.value = conversation;
    messages.value = [];
    question.value = "";
    posting.value = loading.value = detailError.value = false;
  }

  function loginRequired() {
    ++listRun;
    reset();
    conversations.value = [];
    listLoading.value = false;
    listError.value = true;
    ElMessage.warning("请先登录");
  }

  async function loadList() {
    const run = ++listRun;
    listLoading.value = true;
    listError.value = false;
    try {
      const result = await dataQa.list(keyword.value);
      if (run === listRun) conversations.value = result;
    } catch (error) {
      if (run !== listRun) return;
      if (statusOf(error) === 401) loginRequired();
      else listError.value = true;
    } finally {
      if (run === listRun) listLoading.value = false;
    }
  }

  function search(value: string) {
    searchText.value = keyword.value = value.trim();
    return loadList();
  }

  function syncConversation(row: Conversation) {
    // 轮询可能晚于重命名返回，不用旧标题覆盖较新的会话。
    const known = active.value?.id === row.id ? active.value : conversations.value.find(c => c.id === row.id);
    if (known && Date.parse(known.updated_at) > Date.parse(row.updated_at)) return;
    if (active.value?.id === row.id) active.value = row;
    const rest = conversations.value.filter(c => c.id !== row.id);
    if (row.title.toLowerCase().includes(keyword.value.toLowerCase())) rest.push(row);
    conversations.value = rest.sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at) || b.id - a.id).slice(0, 50);
    if (listLoading.value || listError.value) void loadList();
  }

  function removeFromList(id: number) {
    if (active.value?.id === id) reset();
    conversations.value = conversations.value.filter(row => row.id !== id);
    void loadList();
  }

  function merge(message: Message) {
    const index = messages.value.findIndex(item => item.id === message.id);
    if (index === -1) messages.value.push(message);
    else messages.value[index] = message;
  }

  function poll() {
    const id = active.value?.id;
    const mid = pending.value?.id;
    const run = view;
    if (!id || !mid) return;
    const current = () => run === view && id === active.value?.id && mid === pending.value?.id;

    // 收到本轮响应后再计时，切换会话时让未返回的请求失效。
    timer = setTimeout(async () => {
      try {
        const { conversation, message } = await dataQa.message(id, mid);
        if (!current()) return;
        if (conversation.id === id && message.conversation_id === id && message.id === mid && message.status !== "pending") {
          merge(message);
          syncConversation(conversation);
          return;
        }
      } catch (error) {
        if (!current()) return;
        const status = statusOf(error);
        if (status === 401) return loginRequired();
        if (status === 404) return removeFromList(id);
        if (status === 409 && active.value) {
          await select(active.value, true);
          return;
        }
        if (status && status < 500) {
          detailError.value = true;
          return;
        }
      }
      poll();
    }, 1000);
  }

  async function select(row: Conversation, preserveInput = false) {
    const draft = question.value;
    reset(row);
    if (preserveInput) question.value = draft;
    const run = view;
    loading.value = true;
    try {
      const result = await dataQa.detail(row.id);
      if (run !== view || result.conversation.id !== row.id) return;
      syncConversation(result.conversation);
      messages.value = result.messages;
      poll();
      return result.messages;
    } catch (error) {
      if (run !== view) return;
      const status = statusOf(error);
      if (status === 401) return loginRequired();
      if (status === 404) return removeFromList(row.id);
      detailError.value = true;
    } finally {
      if (run === view) loading.value = false;
    }
  }

  // POST 响应丢失时只查记录。首问还没有会话 ID，不能按可能重复的标题认领会话。
  async function checkSubmission(row: Conversation | null, content: string, retry?: Message) {
    if (row) {
      const count = messages.value.length;
      const restored = await select(row, true);
      if (!restored) return;
      if (retry && restored.some(m => m.id === retry.id && m.status !== "failed")) return;
      if (!retry && restored.slice(count).some(m => m.role === "user" && m.content === content)) {
        question.value = "";
        return;
      }
    } else {
      const run = view;
      await search("");
      if (run !== view) return;
    }
    ElMessage.warning("发送结果尚未确认，请先核对会话记录");
  }

  async function send(retry?: Message) {
    const row = active.value;
    const content = question.value.trim();
    if (blocked.value) return;
    if (retry) {
      if (retry.role !== "assistant" || retry.status !== "failed" || retry.conversation_id !== row?.id) return;
    } else if (!content || Array.from(content).length > 1000) return;

    const run = view;
    posting.value = true;
    try {
      const turn = retry ? await dataQa.retry(retry.conversation_id, retry.id) : await dataQa.send(content, row?.id);
      if (disposed) return;
      if (run !== view) {
        void loadList();
        return;
      }
      if (row && row.id !== turn.conversation.id) return;
      const clearFilter = !row && !!keyword.value;
      if (!row) active.value = turn.conversation;
      syncConversation(turn.conversation);
      if (clearFilter) void search("");
      merge(turn.question);
      merge(turn.reply);
      if (!retry) question.value = "";
      poll();
    } catch (error) {
      if (run !== view) return;
      const status = statusOf(error);
      if (status === 401) return loginRequired();
      if (status === 404 && row) return removeFromList(row.id);
      if (status === 409 && row) {
        ElMessage.warning("会话状态已变化，正在刷新消息");
        return select(row, true);
      }
      if (status === 503) {
        ElMessage.warning("智能问答尚未就绪，请稍后再试");
      } else if (!status || status >= 500) {
        await checkSubmission(row, content, retry);
      } else {
        ElMessage.error(error instanceof Error ? error.message : "发送失败，请重试");
      }
    } finally {
      if (run === view) posting.value = false;
    }
  }

  async function rename(id: number, title: string) {
    try {
      const renamed = await dataQa.rename(id, title);
      if (disposed) return false;
      syncConversation(renamed);
      if (keyword.value) void loadList();
      return true;
    } catch (error) {
      if (disposed) return false;
      if (statusOf(error) === 401) loginRequired();
      if (statusOf(error) === 404) removeFromList(id);
      return false;
    }
  }

  async function remove(id: number) {
    try {
      await dataQa.remove(id);
      if (!disposed) removeFromList(id);
    } catch (error) {
      if (disposed) return;
      if (statusOf(error) === 401) return loginRequired();
      if (statusOf(error) === 404) removeFromList(id);
      ElMessage.error("删除失败，请重试");
    }
  }

  void loadList();
  onBeforeUnmount(() => {
    disposed = true;
    ++listRun;
    ++view;
    clearTimeout(timer);
  });

  return {
    conversations, searchText, keyword, listLoading, listError, search, loadList, rename, remove,
    active, messages, loading, detailError, posting, blocked, question, reset, select, send,
  };
}
