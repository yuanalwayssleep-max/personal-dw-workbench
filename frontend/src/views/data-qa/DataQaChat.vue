<script setup lang="ts">
/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】查看历史问答、输入问题并在失败的回复位置发起重试。
 */
import { computed, nextTick, ref, watch } from "vue";
import type { InputInstance, ScrollbarInstance } from "element-plus";
import { ChatDotRound, Loading, Promotion, RefreshRight, User } from "@element-plus/icons-vue";
import SectionCard from "@/components/SectionCard.vue";
import type { Message } from "@/types/dataQa";
import { formatTime } from "./useDataQa";

const props = defineProps<{
  title: string;
  messages: Message[];
  loading: boolean;
  error: boolean;
  posting: boolean;
  blocked: boolean;
}>();
const question = defineModel<string>({ required: true });
const emit = defineEmits<{ send: [retry?: Message]; reload: [] }>();
const input = ref<InputInstance>();
const history = ref<ScrollbarInstance>();
const length = computed(() => Array.from(question.value.trim()).length);
const canSend = computed(() => !props.blocked && length.value > 0 && length.value <= 1000);

function handleEnter(event: Event) {
  if (!(event instanceof KeyboardEvent) || event.isComposing || event.keyCode === 229 || event.shiftKey) return;
  event.preventDefault();
  if (canSend.value && !event.repeat) emit("send");
}

function timestamp(message: Message) {
  return message.role === "assistant" && message.status === "completed" ? message.updated_at : message.created_at;
}

watch(() => props.messages.slice(), async () => {
  await nextTick();
  const wrap = history.value?.wrapRef;
  if (wrap) history.value?.setScrollTop(wrap.scrollHeight);
});

defineExpose({ focus: () => input.value?.focus() });
</script>

<template>
  <SectionCard :title="title" class="chat list-detail-panel" shadow="never">
    <div v-loading="loading" class="message-area">
      <div v-if="error" class="placeholder">
        <ElButton text type="primary" :icon="RefreshRight" @click="emit('reload')">消息加载失败，点击重试</ElButton>
      </div>
      <div v-else-if="!loading && !messages.length" class="placeholder">
        <ElAvatar :size="60" :icon="ChatDotRound" class="assistant-icon" />
        <strong>智能问答</strong>
        <ElText type="info">请选择左侧会话，或点击『新建对话』开始提问</ElText>
      </div>
      <ElScrollbar v-else ref="history" class="messages">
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
              <div v-else class="bubble multiline">{{ message.content }}</div>
            </div>
          </article>
        </div>
      </ElScrollbar>
    </div>

    <div class="composer">
      <ElInput
        ref="input" v-model="question" type="textarea" :autosize="{ minRows: 2, maxRows: 6 }" resize="none"
        placeholder="请输入你的问题" aria-label="请输入你的问题" :disabled="blocked"
        @keydown.enter="handleEnter"
      />
      <ElRow align="middle" justify="space-between" class="composer-actions">
        <ElText v-if="length > 1000" type="danger" role="alert">内容不能超过 1000 字</ElText>
        <ElText v-else type="info" size="small">Enter 发送，Shift + Enter 换行</ElText>
        <ElSpace :size="14">
          <ElText type="info" size="small">{{ length }} / 1000</ElText>
          <ElButton type="primary" :icon="Promotion" :loading="posting" :disabled="!canSend" @click="emit('send')">
            发送
          </ElButton>
        </ElSpace>
      </ElRow>
    </div>
  </SectionCard>
</template>

<style scoped>
.chat { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.chat :deep(.el-card__header) { padding: 14px 20px; }
.chat :deep(.el-card__header .toolbar) { min-height: 32px; }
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
.message-body { max-width: 80%; min-width: 0; display: grid; justify-items: start; gap: 6px; }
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
.workbench--compact .composer { margin: 0 12px; padding: 12px; }
.workbench--compact .thread { padding-inline: 12px; }
.workbench--compact .metadata { flex-wrap: wrap; gap: 4px; }
</style>
