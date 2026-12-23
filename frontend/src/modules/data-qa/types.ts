/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】区分本地附件草稿与消息中的附件，定义会话和回复结构。
 */
export interface QaAttachment {
  attachmentId: string;
  fileName: string;
  fileSize: number;
  fileType: "image" | "file";
  previewUrl?: string | null;
  downloadUrl?: string | null;
  extractStatus?: "success" | "empty" | "failed";
}

export interface QaUpload {
  localId: number;
  file: File;
  fileType: QaAttachment["fileType"];
  status: "uploading" | "success" | "failed";
  progress: number;
  error: string;
  uploaded?: QaAttachment;
}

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
  attachments?: QaAttachment[];
  attachmentIds?: string[];
  attachmentTip?: string;
  reply_to_id: number | null;
  agent_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface Turn {
  conversation: Conversation;
  question: Message;
  reply: Message;
  attachmentTip?: string;
}

export interface MessagePage {
  conversation: Conversation | null;
  messages: Message[];
  has_more: boolean;
  pending_id: number | null;
}
