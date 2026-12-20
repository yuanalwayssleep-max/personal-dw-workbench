/**
 * 【文件说明】定义智能问答的会话、消息和单轮问答结构。
 * 【上游调用】api/dataQa.ts、智能问答页面及其子组件
 * 【模块依赖】无
 * 【应用场景】按会话及消息 ID 同步历史、待回复和重试结果。
 */
export interface Conversation {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: number;
  conversation_id: number;
  role: "user" | "assistant";
  status: "pending" | "completed" | "failed";
  content: string | null;
  reply_to_id: number | null;
  agent_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface Turn {
  conversation: Conversation;
  question: Message;
  reply: Message;
}
