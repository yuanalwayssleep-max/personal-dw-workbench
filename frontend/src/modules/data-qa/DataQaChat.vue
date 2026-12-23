<script setup lang="ts">
/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】展示问答及附件，选择文件提问并在上传或回复失败时重试。
 */
import { computed, nextTick, ref, watch } from "vue";
import type { ScrollbarInstance, UploadFile, UploadInstance } from "element-plus";
import { ChatDotRound, Loading, Paperclip, Promotion, RefreshRight, User } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import DataQaAttachment from "./DataQaAttachment.vue";
import type { Message, QaUpload } from "./types";
import { formatTime } from "./useDataQa";
import { attachmentAccept, attachmentLimit, maxAttachmentMB } from "./useQaAttachments";

const props = defineProps<{
  more: boolean;
  paging: boolean;
  pendingId: number | null;
  messages: Message[];
  loading: boolean;
  error: boolean;
  posting: boolean;
  blocked: boolean;
  uploads: QaUpload[];
  canSend: boolean;
  length: number;
}>();
const question = defineModel<string>({ required: true });
const emit = defineEmits<{
  send: [retry?: Message]; reload: []; older: [];
  attach: [file: File]; removeUpload: [id: number]; retryUpload: [id: number];
}>();
const history = ref<ScrollbarInstance>();
const picker = ref<UploadInstance>();
const uploading = computed(() => props.uploads.some(item => item.status === "uploading"));
const uploadHint = `支持 ${attachmentAccept.replaceAll(".", "").replaceAll(",", "、")}，最多 ${attachmentLimit} 个，每个不超过 ${maxAttachmentMB}MB`;

function selectFile(file: UploadFile) {
  if (file.raw) emit("attach", file.raw);
  picker.value?.clearFiles();
}

function attachmentTip(message: Message) {
  if (message.attachmentTip) return message.attachmentTip;
  if (message.attachments?.some(item => item.extractStatus === "empty" || item.extractStatus === "failed")) {
    return "该附件未能识别文字，回答可能不包含其内容";
  }
}

function handleEnter(event: Event) {
  if (!(event instanceof KeyboardEvent) || event.isComposing || event.keyCode === 229 || event.shiftKey) return;
  event.preventDefault();
  if (props.canSend && !event.repeat) emit("send");
}

function timestamp(message: Message) {
  return message.role === "assistant" && message.status === "completed" ? message.updated_at : message.created_at;
}

const pendingOutside = computed(() => props.pendingId && !props.messages.some(m => m.id === props.pendingId));

function onScroll({ scrollTop }: { scrollTop: number }) {
  if (scrollTop <= 24 && props.more && !props.paging) emit("older");
}

// 前插历史时保留阅读位置。增删附件改变输入区高度时，仅在原本接近底部时跟随。
watch([() => props.messages.slice(), () => props.uploads.length], async ([rows, count], [previous, oldCount]) => {
  if (!rows.length) return;
  const wrap = history.value?.wrapRef;
  const prepended = previous.length && rows[0].id < previous[0].id;
  const offset = wrap ? wrap.scrollHeight - wrap.scrollTop : 0;
  const follow = !previous.length || rows.at(-1)?.id !== previous.at(-1)?.id ||
    ((count !== oldCount || rows.at(-1) !== previous.at(-1)) && wrap && offset < wrap.clientHeight + 120);
  await nextTick();
  const current = history.value?.wrapRef;
  if (current && (prepended || follow)) history.value?.setScrollTop(current.scrollHeight - (prepended ? offset : 0));
});
</script>

<template>
  <SectionCard title="智能问答" class="chat list-detail-panel workspace-fill" shadow="never">
    <div v-loading="loading" class="message-area">
      <div v-if="error" class="placeholder">
        <ElButton text type="primary" :icon="RefreshRight" @click="emit('reload')">消息加载失败，点击重试</ElButton>
      </div>
      <div v-else-if="!loading && !messages.length" class="placeholder">
        <ElAvatar :size="60" :icon="ChatDotRound" class="assistant-icon" />
        <strong>智能问答</strong>
        <ElText type="info">在下方输入问题，开始对话</ElText>
      </div>
      <ElScrollbar v-else ref="history" class="messages" @scroll="onScroll">
        <div v-if="more" class="older">
          <ElButton link type="primary" :loading="paging" @click="emit('older')">加载更早消息</ElButton>
        </div>
        <div role="log" aria-label="对话记录" aria-live="polite" class="thread">
          <article v-for="message in messages" :key="message.id" class="message" :class="message.role">
            <ElAvatar
              :size="32" :icon="message.role === 'user' ? User : ChatDotRound"
              :class="{ 'assistant-icon': message.role === 'assistant' }"
            />
            <div class="message-body">
              <div class="metadata">
                <span>{{ message.role === 'user' ? '我' : '智能问答' }}</span>
                <time :datetime="timestamp(message)">{{ formatTime(timestamp(message)) }}</time>
              </div>
              <div v-if="message.status === 'pending'" class="bubble feedback">
                <ElIcon class="is-loading"><Loading /></ElIcon>正在思考…
              </div>
              <div v-else-if="message.status === 'failed'" class="bubble feedback">
                <ElText type="danger">回复失败，请重试</ElText>
                <ElButton link type="primary" :icon="RefreshRight" :disabled="blocked" @click="emit('send', message)">
                  重试
                </ElButton>
              </div>
              <div v-else-if="message.content" class="bubble multiline">{{ message.content }}</div>
              <div v-if="message.attachments?.length" class="attachments" aria-label="消息附件">
                <DataQaAttachment v-for="item in message.attachments" :key="item.attachmentId" :item="item"
                  :reply="message.role === 'assistant'" />
              </div>
              <ElText v-if="attachmentTip(message)" type="warning" size="small">{{ attachmentTip(message) }}</ElText>
            </div>
          </article>
        </div>
      </ElScrollbar>
    </div>

    <div class="composer">
      <ElText v-if="pendingOutside" type="info">正在重试较早的回复…</ElText>
      <ElScrollbar v-if="uploads.length" class="drafts" max-height="clamp(66px, 22cqh, 188px)">
        <div class="attachments" aria-label="待发送附件">
          <DataQaAttachment v-for="item in uploads" :key="item.localId" :item="item" :disabled="blocked"
            @remove="emit('removeUpload', $event)" @retry="emit('retryUpload', $event)" />
        </div>
      </ElScrollbar>
      <ElInput
        v-model="question" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }" resize="none"
        placeholder="请输入你的问题" aria-label="请输入你的问题" :disabled="blocked"
        @keydown.enter="handleEnter"
      />
      <ElRow align="middle" justify="space-between" class="composer-actions">
        <ElUpload ref="picker" multiple :accept="attachmentAccept" :auto-upload="false" :show-file-list="false"
          :disabled="blocked" @change="selectFile">
          <ElTooltip :content="uploadHint" placement="top-start">
            <ElButton text :icon="Paperclip" :disabled="blocked" :aria-description="uploadHint">
              上传附件<span v-if="uploads.length" class="counter">&nbsp;{{ uploads.length }}/{{ attachmentLimit }}</span>
            </ElButton>
          </ElTooltip>
        </ElUpload>
        <ElText v-if="length > 1000" type="danger" size="small" role="alert">内容不能超过 1000 字</ElText>
        <ElText v-else-if="uploading" type="info" size="small" role="status">附件处理中，请稍候</ElText>
        <ElText v-else-if="posting || pendingId" type="info" size="small" role="status">正在处理…</ElText>
        <ElText v-else-if="!blocked" class="shortcuts" type="info" size="small">Enter 发送，Shift + Enter 换行</ElText>
        <ElRow align="middle" class="send-actions">
          <ElText class="counter" type="info" size="small">{{ length }} / 1000</ElText>
          <ElButton type="primary" :icon="Promotion" :loading="posting" :disabled="!canSend" @click="emit('send')">
            发送
          </ElButton>
        </ElRow>
      </ElRow>
    </div>
  </SectionCard>
</template>

<style scoped>
.older { text-align: center; padding-top: 12px; }
.chat {
  width: 70%;
  margin-inline: auto;
  box-sizing: border-box;
  container-type: size;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 460px;
}
.workbench--compact .chat { width: 100%; min-height: 430px; }
.chat :deep(.el-card__header) { padding: 8px 20px; }
.chat :deep(.el-card__header .toolbar) { min-height: 24px; }
.chat :deep(.el-card__body) { flex: 1; min-height: 0; grid-template-rows: minmax(0, 1fr) auto; padding: 0 0 20px; }
.chat :deep(.el-card__header strong) { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.message-area { min-height: 0; }
.placeholder {
  height: 100%;
  padding-inline: 16px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
}
.placeholder strong { font-size: var(--el-font-size-extra-large); color: var(--el-color-primary-dark-2); }
.assistant-icon { --el-avatar-bg-color: var(--el-color-primary-light-9); --el-avatar-text-color: var(--el-color-primary); }
.placeholder .assistant-icon { --el-avatar-icon-size: 30px; }
.thread { display: grid; gap: 24px; padding: 22px 24px 6px; }
.message { display: flex; gap: 10px; min-width: 0; }
.message-body { width: 80%; min-width: 0; display: grid; grid-template-columns: minmax(0, 1fr); justify-items: start; gap: 6px; }
.metadata { display: flex; align-items: center; gap: 10px; font-size: var(--el-font-size-extra-small); }
.metadata time { color: var(--el-text-color-secondary); }
.bubble {
  max-width: 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: 11px 15px;
  line-height: 1.75;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 2px 14px 14px;
}
.feedback { display: flex; align-items: center; gap: 8px; color: var(--el-text-color-secondary); }
.user, .user .metadata { flex-direction: row-reverse; }
.user .message-body { justify-items: end; }
.attachments { display: flex; flex-wrap: wrap; gap: 8px; min-width: 0; width: 100%; }
.user .attachments { justify-content: flex-end; }
.drafts { height: auto; margin-bottom: 10px; }
.user .bubble { background: var(--el-color-primary-light-9); border-color: var(--el-color-primary-light-8); border-radius: 14px 2px 14px 14px; }
.composer {
  margin: 0 20px;
  border-radius: var(--el-card-border-radius);
  background: var(--el-bg-color);
  border: var(--el-border);
  padding: 14px 16px 12px;
}
.composer:focus-within { border-color: var(--el-color-primary-light-5); box-shadow: 0 0 0 2px var(--el-color-primary-light-9); }
.composer :deep(.el-textarea__inner) { padding: 0; line-height: 1.65; box-shadow: none; background: transparent; }
.composer-actions { margin-top: 10px; gap: 8px; }
.send-actions { margin-left: auto; gap: 12px; }
.workbench--compact .shortcuts, .workbench--compact .counter { display: none; }
.workbench--compact .composer-actions > .el-text { order: 1; width: 100%; }
.workbench--compact .composer-actions :deep(.el-upload .el-button) { padding-inline: 2px; }
.workbench--compact .composer { margin: 0 12px; padding: 12px; }
.workbench--compact .thread { padding-inline: 12px; }
.workbench--compact .metadata { flex-wrap: wrap; gap: 4px; }
</style>
