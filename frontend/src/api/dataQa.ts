/**
 * 【文件说明】访问智能问答会话和消息接口。
 * 【上游调用】views/data-qa/useDataQa.ts
 * 【模块依赖】client.ts、types/dataQa.ts
 * 【应用场景】沿用登录态管理个人会话，发送问题、查询回复或重试失败消息。
 */
import type { Conversation, Message, Turn } from "@/types/dataQa";
import { apiDelete, apiGet, apiPost, apiPut, getItems } from "./client";

const base = "/data-qa/conversations";
const messagePath = (id: number, mid: number) => `${base}/${id}/messages/${mid}`;

export const dataQa = {
  list(keyword: string) {
    const query = keyword ? "?" + new URLSearchParams({ keyword }) : "";
    return getItems<Conversation>(base + query);
  },
  detail: (id: number) => apiGet<{ conversation: Conversation; messages: Message[] }>(`${base}/${id}`),
  send(content: string, id?: number) {
    const body = id === undefined ? { content } : { content, conversation_id: id };
    return apiPost<Turn, typeof body>("/data-qa/messages", body, 30000);
  },
  message: (id: number, mid: number) =>
    apiGet<{ conversation: Conversation; message: Message }>(messagePath(id, mid)),
  retry: (id: number, mid: number) => apiPost<Turn, undefined>(`${messagePath(id, mid)}/retry`, undefined, 30000),
  rename: (id: number, title: string) => apiPut<Conversation, { title: string }>(`${base}/${id}/title`, { title }),
  remove: (id: number) => apiDelete(`${base}/${id}`),
};
